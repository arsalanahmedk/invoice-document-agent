"""Document store with a full audit trail per document.

Default: in-memory (dict + list), seeded with the 15 samples.
If a persistence backend is supplied (Postgres via DATABASE_URL, see
app/persistence.py), every document — fields, status/decisions and
audit trail — is written through to it and reloaded on startup.
Write failures are logged (error type only) and never break the
pipeline; the in-memory copy keeps serving.
"""
import logging
import time
import uuid
from collections import Counter
from datetime import datetime, timezone

from .extraction import extract
from .sample_data import SAMPLES, render_text
from .validation import validate

log = logging.getLogger("ledgerline.store")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, backend=None, database_warning=None):
        self.docs = {}          # id -> document dict (insertion ordered)
        self._ground_truth = {}  # sample id -> ground truth (metrics only)
        self._backend = backend  # None = in-memory only
        self._seq = 0            # insertion order, persisted in payload
        self.database_warning = database_warning

    @property
    def database_mode(self) -> str:
        return "postgres" if self._backend is not None else "memory"

    # -- persistence (no-op without a backend) ---------------------------
    def _persist(self, doc: dict) -> None:
        if self._backend is None:
            return
        try:
            self._backend.upsert(doc)
        except Exception as exc:  # noqa: BLE001 - keep serving from memory
            log.warning("Could not persist document %s (%s); it is kept "
                        "in memory only.", doc["id"], type(exc).__name__)

    def load_persisted(self) -> bool:
        """Load documents from the backend. True if any were loaded."""
        if self._backend is None:
            return False
        try:
            docs = self._backend.load_all()
        except Exception as exc:  # noqa: BLE001 - fall back to seeding
            log.warning("Could not load persisted documents (%s); "
                        "starting from the seeded samples.",
                        type(exc).__name__)
            return False
        if not docs:
            return False
        self.docs = {d["id"]: d for d in docs}
        self._seq = max((d.get("_seq", 0) for d in docs), default=0)
        # Ground truth is code, not data: rebuild it for seeded samples
        # so the accuracy metric still works after a restart.
        self._ground_truth = {sid: gt for sid, gt, _e, _s in SAMPLES
                              if sid in self.docs}
        return True

    # -- pipeline ------------------------------------------------------
    def process(self, source_text: str, filename: str, sample_id=None,
                api_key=None) -> dict:
        started = time.perf_counter()
        doc_id = sample_id or f"doc-{uuid.uuid4().hex[:8]}"
        fields = extract(source_text, api_key=api_key)
        confidence = fields.pop("_confidence", {})
        method = fields.pop("_method", "local-rules")
        existing = [dict(d["fields"], _doc_id=d["id"]) for d in self.docs.values()]
        issues = validate(fields, existing, self_id=doc_id)
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)

        status = "auto_approved" if not issues else "exception"
        self._seq += 1
        doc = {
            "id": doc_id, "_seq": self._seq,
            "filename": filename, "source_text": source_text,
            "fields": fields, "confidence": confidence, "method": method,
            "issues": issues, "status": status,
            "processing_ms": elapsed_ms, "created_at": _now(),
            "audit": [
                {"ts": _now(), "actor": "agent", "event": "received",
                 "detail": f"Document received ({filename})"},
                {"ts": _now(), "actor": "agent", "event": "extracted",
                 "detail": f"Fields extracted via {method}"},
                {"ts": _now(), "actor": "agent", "event": "validated",
                 "detail": ("All checks passed" if not issues else
                            f"{len(issues)} issue(s): " +
                            ", ".join(i["code"] for i in issues))},
                {"ts": _now(), "actor": "agent",
                 "event": "auto_approved" if status == "auto_approved" else "routed_to_exception",
                 "detail": ("Straight-through approval, no human touch"
                            if status == "auto_approved" else
                            "Sent to human exception queue")},
            ],
        }
        self.docs[doc_id] = doc
        self._persist(doc)
        return doc

    def seed_samples(self):
        """(Re)seed the 15 fictional samples. Always local-rules
        extraction — seeding must never spend Gemini calls. With a
        backend this also clears the persisted documents first."""
        self.docs.clear()
        self._ground_truth.clear()
        self._seq = 0
        if self._backend is not None:
            try:
                self._backend.clear()
            except Exception as exc:  # noqa: BLE001
                log.warning("Could not clear persisted documents (%s).",
                            type(exc).__name__)
        for sample_id, gt, _expected, style in SAMPLES:
            self._ground_truth[sample_id] = gt
            self.process(render_text(gt, style), f"{sample_id}.txt", sample_id=sample_id)

    # -- reviewer actions ----------------------------------------------
    def correct(self, doc_id: str, corrections: dict, reviewer="reviewer") -> dict:
        doc = self.docs[doc_id]
        changed = []
        for key, value in corrections.items():
            if key in doc["fields"] and doc["fields"][key] != value:
                changed.append(f"{key}: {doc['fields'][key]} → {value}")
                doc["fields"][key] = value
                doc["confidence"][key] = 1.0
        existing = [dict(d["fields"], _doc_id=d["id"]) for d in self.docs.values()]
        doc["issues"] = validate(doc["fields"], existing, self_id=doc_id)
        doc["audit"].append({
            "ts": _now(), "actor": reviewer, "event": "fields_corrected",
            "detail": "; ".join(changed) or "No changes",
        })
        doc["audit"].append({
            "ts": _now(), "actor": "agent", "event": "revalidated",
            "detail": ("All checks pass after correction" if not doc["issues"] else
                       f"Still {len(doc['issues'])} issue(s): " +
                       ", ".join(i["code"] for i in doc["issues"])),
        })
        if doc["status"] == "exception" and not doc["issues"]:
            doc["status"] = "approved"
            doc["audit"].append({"ts": _now(), "actor": reviewer, "event": "approved",
                                  "detail": "Approved after correction"})
        self._persist(doc)
        return doc

    def decide(self, doc_id: str, decision: str, reviewer="reviewer", note="") -> dict:
        doc = self.docs[doc_id]
        if decision not in ("approved", "rejected"):
            raise ValueError("decision must be approved or rejected")
        doc["status"] = decision
        doc["audit"].append({
            "ts": _now(), "actor": reviewer, "event": decision,
            "detail": note or f"Reviewer {decision} the document"
            + (f" with {len(doc['issues'])} open issue(s)" if doc["issues"] else ""),
        })
        self._persist(doc)
        return doc

    # -- metrics ---------------------------------------------------------
    def metrics(self) -> dict:
        docs = list(self.docs.values())
        total = len(docs)
        auto = sum(1 for d in docs if d["status"] == "auto_approved")
        reasons = Counter(i["code"] for d in docs for i in d["issues"])
        avg_ms = round(sum(d["processing_ms"] for d in docs) / total, 2) if total else 0
        # Sample field accuracy: extracted vs ground truth on seeded samples.
        checked = correct = 0
        for doc_id, gt in self._ground_truth.items():
            doc = self.docs.get(doc_id)
            if not doc:
                continue
            for key, want in gt.items():
                if key == "line_items":
                    continue
                checked += 1
                got = doc["fields"].get(key)
                if isinstance(want, float) and isinstance(got, (int, float)):
                    correct += abs(want - got) <= 0.02
                else:
                    correct += got == want
        return {
            "total_documents": total,
            "auto_approved": auto,
            "exceptions": sum(1 for d in docs if d["status"] == "exception"),
            "approved": sum(1 for d in docs if d["status"] == "approved"),
            "rejected": sum(1 for d in docs if d["status"] == "rejected"),
            "straight_through_rate": round(auto / total, 4) if total else 0,
            "avg_processing_ms": avg_ms,
            "exceptions_by_reason": dict(reasons.most_common()),
            "sample_field_accuracy": round(correct / checked, 4) if checked else None,
            "approved_value": round(sum(
                d["fields"].get("total") or 0 for d in docs
                if d["status"] in ("auto_approved", "approved")), 2),
        }
