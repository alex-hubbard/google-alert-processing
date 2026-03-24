# Google Alert → data-center extraction (CBORG + human review)

Private tool to sync **Google Alert** emails from Gmail, extract structured **data-center-related** fields using the **LBNL CBORG** (OpenAI-compatible) API, and **review or edit** results in a local web UI before exporting analysis-ready files.

**Important:** CBORG is not for publicly exposed LLM chat UIs. Run this on **localhost** or a **private network** per [CBORG acceptable use](https://cborg.lbl.gov/api_examples/).

## Prerequisites

- Python **3.10+** (3.11+ recommended; use `python3.10` / `python3.11` if your default is older)
- Node **18+** (for the frontend dev server / build)
- A **Google Cloud** project with the **Gmail API** enabled
- OAuth **Web application** client with authorized redirect URI: `http://127.0.0.1:8000/auth/callback` (or your chosen API host/port)
- A **CBORG API key** from [CBorg Key Manager](https://cborg.lbl.gov/api_request)

## Quick start

1. **Clone / open this repo** and copy environment template:

   ```bash
   cp .env.example .env
   ```

2. **Fill `.env`:** `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `CBORG_API_KEY`, and paths as needed. Optionally set `CBORG_BASE_URL` to `https://api-local.cborg.lbl.gov` when on the LBNL network.

3. **Backend** (from repo root):

   ```bash
   cd backend
   python3.10 -m venv .venv   # or python3.11
   source .venv/bin/activate   # Windows: .venv\Scripts\activate
   pip install -e .
   uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
   ```

   Place `.env` in the **repository root** or under `backend/` (both are loaded).

4. **Frontend** (second terminal):

   ```bash
   cd frontend
   npm install
   npm run dev
   ```

5. Open **http://127.0.0.1:5173** — click **Connect Gmail**, complete OAuth, then **Sync alerts** and **Run CBORG on new messages**. Review items in the list, edit JSON if needed, **Approve** / **Reject**, and download **approved** exports (CSV, JSONL, Parquet).

## API highlights

| Endpoint | Purpose |
|----------|---------|
| `GET /auth/login` | Start Gmail OAuth |
| `GET /api/auth/status` | Whether Gmail token exists |
| `POST /api/sync` | Fetch Google Alert messages into SQLite |
| `POST /api/extractions/run-pending` | Run CBORG on messages without an extraction |
| `GET /api/extractions` | List extractions (`status_filter` query) |
| `PATCH /api/extractions/{id}` | Update JSON, status, notes |
| `GET /api/exports/approved?format=csv|jsonl|parquet` | Download approved rows |

## Project layout

- [`backend/app`](backend/app) — FastAPI, Gmail sync, CBORG extraction, SQLite models
- [`schemas/extraction_v1.json`](schemas/extraction_v1.json) — JSON Schema for structured fields
- [`frontend`](frontend) — Vite + React review UI

## Data

By default, SQLite and OAuth token files live under `./data/` (see `.env.example`). Add `data/` to backups if needed.
