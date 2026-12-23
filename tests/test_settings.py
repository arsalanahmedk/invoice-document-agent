"""Settings + persistence tests. No real API key, no live database:
Gemini HTTP is mocked, Postgres is exercised via a fake backend plus
the unset/unreachable fallbacks. The live Neon path is untested.
"""
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import extraction, settings
from app.main import app
from app.persistence import (deserialize_doc, make_backend,
                             normalize_database_url, serialize_doc)
from app.sample_data import SAMPLES, render_text
from app.store import Store

client = TestClient(app)
FAKE_KEY = "AIzaFakeKeyForTestsOnly1234"


@pytest.fixture(autouse=True)
def clean_settings(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings.clear_key()
    yield
    settings.clear_key()


# -- masking / mode -------------------------------------------------------

def test_mask_key():
    assert settings.mask_key(FAKE_KEY) == "••••1234"
    assert settings.mask_key("abc") == "••••"
    assert settings.mask_key(None) is None
    assert settings.mask_key("") is None


def test_settings_default_is_local_and_memory():
    body = client.get("/api/settings").json()
    assert body["mode"] == "local"
    assert body["key_masked"] is None
    assert body["key_source"] is None
    assert body["database"] == "memory"  # no DATABASE_URL in test env
    assert body["database_warning"] is None


def test_save_and_clear_key_switches_mode_and_masks():
    resp = client.post("/api/settings/gemini-key", json={"api_key": FAKE_KEY})
    assert resp.status_code == 200
    body = resp.json()
    assert body["mode"] == "gemini"
    assert body["key_masked"] == "••••1234"
    assert body["key_source"] == "settings"
    assert FAKE_KEY not in resp.text  # full key never returned

    body = client.get("/api/settings").json()
    assert body["mode"] == "gemini" and body["key_masked"] == "••••1234"
    health = client.get("/api/health").json()
    assert health["extraction"] == "gemini" and health["database"] == "memory"

    body = client.delete("/api/settings/gemini-key").json()
    assert body["mode"] == "local" and body["key_masked"] is None
    assert client.get("/api/health").json()["extraction"] == "local-rules"


def test_save_rejects_too_short_key():
    resp = client.post("/api/settings/gemini-key", json={"api_key": "short"})
    assert resp.status_code == 422
    assert client.get("/api/settings").json()["mode"] == "local"


def test_env_key_counts_and_survives_clear(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    body = client.get("/api/settings").json()
    assert body["mode"] == "gemini"
    assert body["key_source"] == "env"
    assert body["key_masked"] == "••••1234"
    # Clearing the settings key must not pretend the env key is gone.
    body = client.delete("/api/settings/gemini-key").json()
    assert body["mode"] == "gemini" and body["key_source"] == "env"


# -- test-key (mocked HTTP) ------------------------------------------------

class _FakeResponse:
    def __init__(self, status_code):
        self.status_code = status_code


def test_test_key_ok_mocked(monkeypatch):
    seen = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        seen["header_key"] = headers["x-goog-api-key"]
        return _FakeResponse(200)

    monkeypatch.setattr(settings.httpx, "post", fake_post)
    resp = client.post("/api/settings/test-key", json={"api_key": FAKE_KEY})
    assert resp.json()["ok"] is True
    assert seen["header_key"] == FAKE_KEY  # sent as header, not in URL
    assert FAKE_KEY not in resp.text
    # Testing a pasted key does not save it.
    assert client.get("/api/settings").json()["mode"] == "local"


def test_test_key_rejected_mocked(monkeypatch):
    monkeypatch.setattr(settings.httpx, "post",
                        lambda *a, **k: _FakeResponse(400))
    body = client.post("/api/settings/test-key",
                       json={"api_key": FAKE_KEY}).json()
    assert body["ok"] is False
    assert "400" in body["detail"]
    assert FAKE_KEY not in body["detail"]


def test_test_key_network_error_mocked(monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectError("no route")

    monkeypatch.setattr(settings.httpx, "post", boom)
    body = client.post("/api/settings/test-key",
                       json={"api_key": FAKE_KEY}).json()
    assert body["ok"] is False
    assert "not verified" in body["detail"]


def test_test_key_without_any_key():
    body = client.post("/api/settings/test-key", json={}).json()
    assert body["ok"] is False
    assert "No Gemini key" in body["detail"]


# -- extraction method labelling / fallback --------------------------------

def test_extract_without_key_is_local():
    fields = extraction.extract(render_text(SAMPLES[0][1], "standard"))
    assert fields["_method"] == "local-rules"


def test_extract_gemini_failure_falls_back_labelled(monkeypatch):
    def boom(text, api_key):
        raise RuntimeError("gemini down")

    monkeypatch.setattr(extraction, "extract_gemini", boom)
    fields = extraction.extract(render_text(SAMPLES[0][1], "standard"),
                                api_key=FAKE_KEY)
    assert fields["_method"] == "local-rules (gemini fallback)"
    assert fields["total"] == 990.00


def test_extract_gemini_success_labelled(monkeypatch):
    def fake_gemini(text, api_key):
        out = extraction.extract_local(text)
        out["_method"] = "gemini"
        return out

    monkeypatch.setattr(extraction, "extract_gemini", fake_gemini)
    fields = extraction.extract(render_text(SAMPLES[0][1], "standard"),
                                api_key=FAKE_KEY)
    assert fields["_method"] == "gemini"


# -- DATABASE_URL fallback + serialisation ---------------------------------

def test_database_url_unset_means_memory(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    backend, warning = make_backend()
    assert backend is None and warning is None
    backend, warning = make_backend("")
    assert backend is None and warning is None
    # In-memory store still seeds and works exactly as before.
    store = Store(backend=backend, database_warning=warning)
    assert store.database_mode == "memory"
    store.seed_samples()
    assert len(store.docs) == 15


def test_database_url_unreachable_falls_back_without_leaking():
    url = "postgresql://someuser:s3cretpass@127.0.0.1:1/somedb"
    backend, warning = make_backend(url)
    assert backend is None
    assert warning and "in-memory" in warning
    assert "s3cretpass" not in warning and "someuser" not in warning
    store = Store(backend=backend, database_warning=warning)
    store.seed_samples()
    assert len(store.docs) == 15  # demo still runs


def test_normalize_postgres_scheme():
    assert normalize_database_url("postgres://u:p@host/db") == \
        "postgresql://u:p@host/db"
    assert normalize_database_url("postgresql://u:p@host/db") == \
        "postgresql://u:p@host/db"


def test_doc_serialisation_round_trip():
    store = Store()
    store.seed_samples()
    doc = store.docs["sample-07"]
    restored = deserialize_doc(serialize_doc(doc))
    assert restored == doc
    # psycopg returns JSONB already parsed as a dict:
    assert deserialize_doc(restored) == doc


class FakeBackend:
    """In-memory stand-in with the PostgresBackend interface."""
    mode = "postgres"

    def __init__(self):
        self.rows = {}

    def load_all(self):
        return [deserialize_doc(serialize_doc(d))
                for d in sorted(self.rows.values(), key=lambda d: d["_seq"])]

    def upsert(self, doc):
        self.rows[doc["id"]] = deserialize_doc(serialize_doc(doc))

    def clear(self):
        self.rows.clear()


def test_persistence_write_through_and_reload():
    backend = FakeBackend()
    store = Store(backend=backend)
    assert store.database_mode == "postgres"
    store.seed_samples()
    assert len(backend.rows) == 15

    # Reviewer actions persist too (decision + audit trail).
    store.correct("sample-07", {"total": 1320.00})
    store.decide("sample-11", "rejected", note="Unknown vendor")
    text = render_text(SAMPLES[2][1], "standard").replace(
        "INV-2026-003", "INV-2026-103")
    new_doc = store.process(text, "upload.txt")
    assert len(backend.rows) == 16

    # Simulated restart: fresh store over the same backend.
    restarted = Store(backend=backend)
    assert restarted.load_persisted() is True
    assert len(restarted.docs) == 16
    assert restarted.docs["sample-07"]["status"] == "approved"
    assert any(a["event"] == "fields_corrected"
               for a in restarted.docs["sample-07"]["audit"])
    assert restarted.docs["sample-11"]["status"] == "rejected"
    assert restarted.docs[new_doc["id"]]["fields"]["invoice_no"] == "INV-2026-103"
    # Order + sample accuracy metric survive the restart.
    assert list(restarted.docs)[:2] == ["sample-01", "sample-02"]
    assert restarted.metrics()["sample_field_accuracy"] is not None

    # Reset clears persisted state and reseeds.
    restarted.seed_samples()
    assert len(backend.rows) == 15
    assert new_doc["id"] not in backend.rows
