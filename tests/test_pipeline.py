import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from app.extraction import extract_local
from app.main import app
from app.sample_data import SAMPLES, render_text
from app.store import Store
from app.validation import validate

client = TestClient(app)


def test_extraction_standard_layout():
    gt = SAMPLES[0][1]
    fields = extract_local(render_text(gt, "standard"))
    assert fields["vendor"] == "Acme Cloud Services"
    assert fields["invoice_no"] == "INV-2026-001"
    assert fields["po_reference"] == "PO-1001"
    assert fields["subtotal"] == 900.00
    assert fields["tax"] == 90.00
    assert fields["tax_rate"] == 10.0
    assert fields["total"] == 990.00
    assert fields["line_items"][0]["amount"] == 900.00


def test_extraction_compact_and_euro_layouts():
    compact = extract_local(render_text(SAMPLES[1][1], "compact"))
    assert compact["vendor"] == "Northwind Office Supply"
    assert compact["total"] == 363.00
    assert len(compact["line_items"]) == 2
    euro = extract_local(render_text(SAMPLES[14][1], "euro"))
    assert euro["currency"] == "EUR"
    assert euro["tax"] == 54.00
    assert euro["total"] == 594.00


def test_missing_tax_extracts_as_none():
    fields = extract_local(render_text(SAMPLES[9][1], "no_tax"))
    assert fields["tax"] is None


def test_clean_invoice_has_no_issues():
    fields = extract_local(render_text(SAMPLES[0][1], "standard"))
    assert validate(fields, []) == []


def test_each_planted_error_is_caught():
    store = Store()
    store.seed_samples()
    for sample_id, _gt, expected, _style in SAMPLES:
        codes = [i["code"] for i in store.docs[sample_id]["issues"]]
        assert codes == expected, sample_id


def test_duplicate_detection():
    store = Store()
    text = render_text(SAMPLES[0][1], "standard")
    first = store.process(text, "a.txt")
    second = store.process(text, "b.txt")
    assert first["status"] == "auto_approved"
    assert "DUPLICATE_INVOICE" in [i["code"] for i in second["issues"]]


def test_correction_then_auto_approve():
    store = Store()
    store.seed_samples()
    doc = store.docs["sample-07"]  # wrong total
    assert doc["status"] == "exception"
    fixed = store.correct("sample-07", {"total": 1320.00})
    assert fixed["issues"] == []
    assert fixed["status"] == "approved"
    assert any(a["event"] == "fields_corrected" for a in fixed["audit"])


def test_reject_flow_and_audit():
    store = Store()
    store.seed_samples()
    doc = store.decide("sample-11", "rejected", note="Unknown vendor")
    assert doc["status"] == "rejected"
    assert doc["audit"][-1]["event"] == "rejected"


def test_api_metrics_and_documents():
    client.post("/api/reset")
    metrics = client.get("/api/metrics").json()
    assert metrics["total_documents"] == 15
    assert metrics["auto_approved"] == 7
    assert metrics["exceptions"] == 8
    docs = client.get("/api/documents", params={"status": "exception"}).json()
    assert len(docs["documents"]) == 8


def test_api_upload_text_and_decision():
    client.post("/api/reset")
    text = render_text(SAMPLES[2][1], "standard").replace(
        "INV-2026-003", "INV-2026-103")
    resp = client.post("/api/documents/text",
                       json={"text": text, "filename": "upload.txt"})
    assert resp.status_code == 200
    doc = resp.json()
    assert doc["status"] == "auto_approved"
    assert doc["audit"]


def test_api_rejects_image_upload_honestly():
    resp = client.post("/api/documents/upload",
                       files={"file": ("scan.png", b"notanimage", "image/png")})
    assert resp.status_code == 415
