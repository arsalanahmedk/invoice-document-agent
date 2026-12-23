# Ledgerline — Invoice / Document Exception Agent

An agentic document-processing pipeline: invoices are extracted to a
strict schema, validated against business rules, **auto-approved when
clean**, and routed to a **human exception queue with reason codes** when
anything is off. Reviewers correct fields inline, re-validate, and
approve or reject — every step lands in a per-document **audit trail**.

Built by Arsalan Ahmed Khan (final-year AI student, PAF-IAST) as a
portfolio project for Document-AI / AI Automation roles.

## Why this shape

Market research (Dec 2026) shows businesses pay for narrow agents with
countable outcomes, and document processing is a core lane. Buyers'
complaints about existing tools are reliability and silent errors — so
this design optimises for *never silently approving a bad document*:
strict schema, explicit reason codes, human-in-the-loop for money,
measured accuracy instead of claims.

## Architecture

```mermaid
flowchart LR
    U[Upload PDF / txt<br/>or paste text] --> X[Extract<br/>strict schema]
    X --> V{Validate}
    V -->|totals · tax · line sums<br/>PO match · duplicate<br/>vendor · dates| Q{Issues?}
    Q -->|none| A[Auto-approved<br/>straight-through]
    Q -->|reason codes| E[Exception queue]
    E --> R[Reviewer corrects<br/>fields inline]
    R --> V
    E --> D[Approve / reject]
    A --> L[(Audit trail)]
    D --> L
    E --> L
```

- **Extraction** (`app/extraction.py`) — local mode: PDF text via `pypdf`
  plus labelled-field rules across several layouts, with per-field
  confidence. Optional: add a Gemini key in the **Settings** panel (or
  set `GEMINI_API_KEY`) and extraction goes to Gemini 2.5 Flash with
  automatic local fallback; the method used is labelled on every
  document. Validation, exception and audit rules are identical either
  way.
- **Validation** (`app/validation.py`) — line-item sums, qty × unit
  price, tax-rate arithmetic, subtotal + tax = total, PO existence /
  vendor / currency / amount match, duplicate invoice detection,
  approved-vendor list, date sanity. Each failure is a stable reason
  code (`TOTAL_MISMATCH`, `DUPLICATE_INVOICE`, …).
- **Store + audit** (`app/store.py`, `app/persistence.py`) — in-memory
  document store by default; every event (received, extracted,
  validated, routed, corrected, decided) is timestamped with actor and
  detail. Set `DATABASE_URL` and state persists to Postgres instead
  (see Settings & persistence below).
- **Dashboard** (`static/`) — fintech-style UI served by FastAPI:
  metrics header, drag-and-drop upload, document list with status
  chips and reason tags, extracted fields beside the source document,
  inline correction, audit timeline. Responsive, no build step.

## Measured results (seeded sample set)

15 fictional invoices (7 clean, 8 with planted errors: wrong total,
duplicate, PO mismatch, missing tax, unknown vendor, line-sum error,
due-before-issue, tax-calc error), run through the full pipeline by
`eval.py`:

| Metric | Result |
|---|---|
| Field-level extraction accuracy | **100%** (165 fields checked) |
| Exception precision | **100%** (no clean doc flagged) |
| Exception recall | **100%** (every planted error caught) |
| Straight-through rate | **46.7%** (7/15 — the rest are planted errors by design) |
| Avg processing time | **~0.4 ms** per document (local rules) |

Honest caveat: the samples are generated, labelled-layout documents, so
100% extraction is expected — it proves the pipeline and validation
logic, not real-world OCR accuracy. Messy real invoices need the
Gemini/OCR path and a larger labelled set; the eval harness is built
to measure exactly that when they arrive.

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/generate_samples.py   # 15 PDF + 15 TXT samples
.venv/bin/uvicorn app.main:app --port 8000     # http://localhost:8000
.venv/bin/python eval.py                       # measured metrics
.venv/bin/python -m pytest tests -q            # 28 tests
```

Both upgrades below are optional and off by default — with no env vars
the app runs exactly as the demo: local-rules extraction, in-memory
store, 15 seeded samples.

## Settings & persistence

The dashboard has a **Settings** section (sidebar → Settings) showing
the current extraction mode (Local rules / Gemini) and database mode
(In-memory / Postgres) as badges, also visible in the header.

### Gemini key (Settings panel)

Paste a Gemini API key, **Save key**, and new uploads extract via
Gemini with automatic local fallback on any error; the method is
labelled per document (`gemini`, `local-rules`, or
`local-rules (gemini fallback)`). **Test key** makes one tiny Gemini
call and reports honestly whether the key works (a pasted key is tested
without saving it). **Clear** returns to local rules.

Security: a key saved in Settings is held in **server memory only** —
never written to disk or the database, never logged, and the API only
ever returns it masked (`••••last4`). It is **lost on server restart**;
for a durable key set the `GEMINI_API_KEY` environment variable
instead. There is no auth on the settings endpoints (demo scope): on a
public deployment anyone could change the settings, so **self-host for
real use** and never paste a key you cannot afford to rotate.

### Postgres persistence via Neon (free)

By default everything is in-memory and resets to the 15 samples on
restart. To persist documents, extracted fields, exception-queue
decisions and the audit trail in Postgres:

1. Go to [neon.tech](https://neon.tech) and sign up (free tier).
2. Create a project (any name/region).
3. Copy the connection string Neon shows you
   (`postgresql://user:password@host/dbname?sslmode=require`).
4. On Render: open the service → **Environment** → add
   `DATABASE_URL` with that connection string as the value.
   (Locally: `DATABASE_URL=... .venv/bin/uvicorn app.main:app`.)
5. Redeploy / restart. The app creates its table
   (`ledgerline_documents`: `id` + JSONB `payload` + `updated_at`)
   automatically, seeds the samples once, and from then on reloads
   your documents on startup. The header badge switches to
   "Database: Postgres". **Reset samples** clears the table and
   reseeds.

Honest behaviour notes:

- `postgres://` connection strings are accepted (normalised to
  `postgresql://`). The connection string is only read from the
  environment — nothing is hardcoded, and it is never logged.
- If `DATABASE_URL` is set but the database cannot be reached, the app
  logs a warning (error type only, no credentials), falls back to
  in-memory so the demo still runs, and the Settings panel says so.
  Data then does not survive a restart.
- The Postgres path is covered by unit tests (serialisation,
  write-through/reload against a fake backend, unset and unreachable
  fallbacks) but is **untested against a live Neon database**.
- Seeding always uses local-rules extraction, so a restart never
  spends Gemini calls on the fictional samples.

### Render environment variables (all optional)

| Variable | Effect when set | When unset |
|---|---|---|
| `DATABASE_URL` | Persist to Postgres (Neon steps above) | In-memory, reseeded on restart |
| `GEMINI_API_KEY` | Gemini extraction with local fallback | Local rules (or paste a key in Settings; memory only) |

## API

| Endpoint | Purpose |
|---|---|
| `GET /api/health` · `GET /api/metrics` | status, STP rate, accuracy, reasons |
| `GET /api/documents?status=` | list, filterable |
| `GET /api/documents/{id}` | fields + source + audit |
| `POST /api/documents/upload` | PDF / .txt upload |
| `POST /api/documents/text` | paste invoice text |
| `POST /api/documents/{id}/correct` | reviewer field correction + re-validate |
| `POST /api/documents/{id}/decision` | approve / reject |
| `POST /api/reset` | reseed the 15 samples (clears Postgres too) |
| `GET /api/settings` | mode (local/gemini), masked key, database mode |
| `POST` / `DELETE /api/settings/gemini-key` | save / clear key (server memory only) |
| `POST /api/settings/test-key` | one tiny Gemini call, honest ok/fail |

## What it demonstrates

- Agentic workflow design with human-in-the-loop where money moves
- Strict-schema extraction with confidence + method labelling
- Business-rule validation with stable, explainable reason codes
- Exception-queue UX: source beside fields, inline correction
- Auditability: who/what/when for every state change
- Evaluation discipline: ground truth, precision/recall, STP rate

## Limitations (honest)

- Local mode is rule-based parsing of PDF *text* — not OCR. Scanned
  image invoices are rejected with a clear message, not guessed at.
- Sample data, vendors and POs are fictional. The store is in-memory
  unless `DATABASE_URL` points at Postgres; the Postgres path is
  unit-tested but untested against live Neon, and source files
  themselves are not stored (extracted text is, inside the payload).
- No auth, multi-tenancy, or payment execution — approval is a state,
  not a bank transfer. Settings endpoints are unauthenticated: anyone
  on a public deployment could save/clear the Gemini key, so self-host
  for real use.
- A Settings-panel Gemini key lives in server memory only and is lost
  on restart (use `GEMINI_API_KEY` for a durable key).
- Gemini extraction is implemented with local fallback but untested
  with a real key; test-key and fallback behaviour are covered by
  mocked-HTTP unit tests.
