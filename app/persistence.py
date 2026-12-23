"""Optional Postgres persistence (Neon-friendly), off by default.

Behaviour:
- DATABASE_URL unset  -> no backend; the store is purely in-memory,
  exactly as before, seeded samples included.
- DATABASE_URL set    -> documents (extracted fields, status/decisions
  and the full audit trail, as one JSONB payload per document) are
  written through to Postgres and reloaded on startup. The table is
  created automatically. `postgres://` URLs are normalised to
  `postgresql://`.
- DATABASE_URL set but the connection fails -> a clear warning is
  logged (never the URL or credentials — only the error type) and the
  app falls back to in-memory so the demo still runs. The settings API
  reports database="memory" plus a warning in that case.

The connection string is only ever read from the environment; nothing
is hardcoded. NOTE: this path is unit-tested with a fake backend and
for the unset/failure fallbacks, but has not been tested against a
live Neon database.
"""
import json
import logging
import os

log = logging.getLogger("ledgerline.persistence")

TABLE = "ledgerline_documents"

CREATE_TABLE_SQL = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
    id         TEXT PRIMARY KEY,
    payload    JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""

UPSERT_SQL = f"""
INSERT INTO {TABLE} (id, payload, updated_at)
VALUES (%s, %s::jsonb, now())
ON CONFLICT (id) DO UPDATE
SET payload = EXCLUDED.payload, updated_at = now()
"""

# _seq inside the payload preserves insertion order across restarts.
SELECT_SQL = f"SELECT payload FROM {TABLE} ORDER BY (payload->>'_seq')::bigint NULLS LAST, id"
DELETE_ALL_SQL = f"DELETE FROM {TABLE}"


def normalize_database_url(url: str) -> str:
    """Neon/Heroku-style postgres:// -> postgresql:// (psycopg accepts
    both, but normalising keeps one canonical form)."""
    url = url.strip()
    if url.startswith("postgres://"):
        return "postgresql://" + url[len("postgres://"):]
    return url


def serialize_doc(doc: dict) -> str:
    """Document dict -> JSON text for the JSONB payload column."""
    return json.dumps(doc, default=str)


def deserialize_doc(payload) -> dict:
    """JSONB payload (dict from psycopg, or JSON text) -> document dict."""
    if isinstance(payload, str):
        return json.loads(payload)
    return dict(payload)


class PostgresBackend:
    """Write-through JSONB document store. Short-lived connections per
    operation suit Neon's serverless pooling and keep this simple."""

    mode = "postgres"

    def __init__(self, database_url: str):
        self._url = normalize_database_url(database_url)

    def _connect(self):
        import psycopg  # lazy: only needed when DATABASE_URL is set
        return psycopg.connect(self._url, connect_timeout=10)

    def init(self) -> None:
        """Create the table if needed. Raises on connection failure."""
        with self._connect() as conn:
            conn.execute(CREATE_TABLE_SQL)
            conn.commit()

    def load_all(self) -> list:
        with self._connect() as conn:
            rows = conn.execute(SELECT_SQL).fetchall()
        return [deserialize_doc(row[0]) for row in rows]

    def upsert(self, doc: dict) -> None:
        with self._connect() as conn:
            conn.execute(UPSERT_SQL, (doc["id"], serialize_doc(doc)))
            conn.commit()

    def clear(self) -> None:
        with self._connect() as conn:
            conn.execute(DELETE_ALL_SQL)
            conn.commit()


def make_backend(database_url=None):
    """Return (backend_or_None, warning_or_None).

    database_url=None means "read DATABASE_URL from the environment".
    Unset/empty -> (None, None): plain in-memory mode.
    Set but unreachable -> (None, warning): in-memory fallback. The
    warning never contains the URL or credentials.
    """
    if database_url is None:
        database_url = os.environ.get("DATABASE_URL")
    if not database_url or not database_url.strip():
        return None, None
    backend = PostgresBackend(database_url)
    try:
        backend.init()
    except Exception as exc:  # noqa: BLE001 - deliberate fallback
        # Log only the error type: exception text from a DB driver can
        # embed host/user details from the connection string.
        log.warning("DATABASE_URL is set but Postgres is unreachable (%s); "
                    "falling back to in-memory storage. Data will not "
                    "survive a restart.", type(exc).__name__)
        return None, ("DATABASE_URL is set but the database could not be "
                      "reached, so the app fell back to in-memory storage. "
                      "Data will not survive a restart.")
    log.info("Postgres persistence enabled (table %s).", TABLE)
    return backend, None
