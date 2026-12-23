"""Invoice / Document Exception Agent — FastAPI app.

Pipeline: upload -> extract (strict schema) -> validate -> auto-approve
clean documents, route problems to a human exception queue with reason
codes, reviewer corrects/approves/rejects, everything audit-trailed.

Optional upgrades, both off by default:
- DATABASE_URL set -> persist to Postgres (Neon); unset or unreachable
  -> in-memory with seeded samples (see app/persistence.py).
- Gemini key via the Settings panel (server memory only, never disk /
  DB / logs) or GEMINI_API_KEY env var -> Gemini extraction with
  automatic local fallback (see app/settings.py).
"""
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import settings
from .extraction import pdf_to_text
from .persistence import make_backend
from .store import Store

ROOT = Path(__file__).resolve().parent.parent
app = FastAPI(title="Invoice Exception Agent", version="1.1.0")
_backend, _db_warning = make_backend()
store = Store(backend=_backend, database_warning=_db_warning)
if not store.load_persisted():
    store.seed_samples()


class Correction(BaseModel):
    corrections: dict
    reviewer: str = "reviewer"


class Decision(BaseModel):
    decision: str
    reviewer: str = "reviewer"
    note: str = ""


class TextInvoice(BaseModel):
    text: str
    filename: str = "pasted-invoice.txt"


class GeminiKeyIn(BaseModel):
    api_key: str


class TestKeyIn(BaseModel):
    api_key: str = ""  # empty = test the currently saved/env key


def _public(doc: dict) -> dict:
    return {k: doc[k] for k in
            ("id", "filename", "fields", "confidence", "method", "issues",
             "status", "processing_ms", "created_at")}


@app.get("/api/health")
def health():
    return {"status": "ok", "documents": len(store.docs),
            "extraction": "gemini" if settings.mode() == "gemini" else "local-rules",
            "database": store.database_mode}


# -- settings ------------------------------------------------------------
# The Gemini key is held in server memory only (app/settings.py): never
# written to disk or the database, never logged, and only ever returned
# masked. No auth (demo scope) — self-host for real use.

def _settings_public():
    return settings.public_settings(store.database_mode,
                                    store.database_warning)


@app.get("/api/settings")
def get_settings():
    return _settings_public()


@app.post("/api/settings/gemini-key")
def save_gemini_key(payload: GeminiKeyIn):
    key = payload.api_key.strip()
    if len(key) < 10:
        raise HTTPException(422, "That does not look like a Gemini API key "
                                 "(too short). Nothing was saved.")
    settings.set_key(key)
    return _settings_public()


@app.delete("/api/settings/gemini-key")
def clear_gemini_key():
    settings.clear_key()
    return _settings_public()


@app.post("/api/settings/test-key")
def test_gemini_key(payload: TestKeyIn = TestKeyIn()):
    # Test the pasted key if given (without saving it), else the saved one.
    key = payload.api_key.strip() or settings.get_key()
    return settings.test_gemini_key(key)


@app.get("/api/metrics")
def metrics():
    return store.metrics()


@app.get("/api/documents")
def documents(status: str = None):
    docs = [_public(d) for d in store.docs.values()]
    if status:
        docs = [d for d in docs if d["status"] == status]
    return {"documents": docs}


@app.get("/api/documents/{doc_id}")
def document(doc_id: str):
    doc = store.docs.get(doc_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    return {**_public(doc), "source_text": doc["source_text"], "audit": doc["audit"]}


@app.post("/api/documents/upload")
async def upload(file: UploadFile = File(...)):
    data = await file.read()
    name = file.filename or "invoice"
    lower = name.lower()
    try:
        if lower.endswith(".pdf"):
            text = pdf_to_text(data)
            if not text.strip():
                raise HTTPException(422, "No extractable text in this PDF "
                                         "(scanned image PDFs need OCR, not in local mode)")
        elif lower.endswith((".txt", ".md")):
            text = data.decode("utf-8", errors="replace")
        else:
            raise HTTPException(415, "Upload a PDF or .txt invoice. Image OCR is "
                                     "not available in local mode.")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, f"Could not read file: {exc}")
    doc = store.process(text, name, api_key=settings.get_key())
    return {**_public(doc), "source_text": doc["source_text"], "audit": doc["audit"]}


@app.post("/api/documents/text")
def from_text(payload: TextInvoice):
    if not payload.text.strip():
        raise HTTPException(422, "Empty invoice text")
    doc = store.process(payload.text, payload.filename,
                        api_key=settings.get_key())
    return {**_public(doc), "source_text": doc["source_text"], "audit": doc["audit"]}


@app.post("/api/documents/{doc_id}/correct")
def correct(doc_id: str, payload: Correction):
    if doc_id not in store.docs:
        raise HTTPException(404, "Document not found")
    doc = store.correct(doc_id, payload.corrections, payload.reviewer)
    return {**_public(doc), "source_text": doc["source_text"], "audit": doc["audit"]}


@app.post("/api/documents/{doc_id}/decision")
def decision(doc_id: str, payload: Decision):
    if doc_id not in store.docs:
        raise HTTPException(404, "Document not found")
    try:
        doc = store.decide(doc_id, payload.decision, payload.reviewer, payload.note)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return {**_public(doc), "source_text": doc["source_text"], "audit": doc["audit"]}


@app.post("/api/reset")
def reset():
    store.seed_samples()
    return {"status": "reseeded", "metrics": store.metrics()}


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")
