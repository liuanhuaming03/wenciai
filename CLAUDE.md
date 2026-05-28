# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

文辞AI (Wenci AI) is a novel adaptation and generation system with a Flask backend and a pure HTML/JS frontend (no build step). It takes raw novels, splits them into outlines, generates adaptation frameworks, and writes chapter-by-chapter content using LLMs (primarily Volcano Engine ARK / DeepSeek).

## Common Commands

### Local Development

```bash
# Start the backend (port 5002)
cd backend && source venv/bin/activate && python app.py

# Open frontend (served by Flask in dev, or open file directly)
open frontend/index.html

# Run tests
cd backend && pytest tests/

# Run a single test
cd backend && pytest tests/test_task_sidebar_and_step1_draft_routes.py::test_me_returns_mock_user -v

# Stop the backend
lsof -ti:5002 | xargs kill -9
```

### Production Deployment

```bash
# From project root
gunicorn -c gunicorn_conf.py wsgi:app
```

The `gunicorn_conf.py` binds to `0.0.0.0:5002` and assumes deployment at `/www/wwwroot/wenciai_v2`.

## Architecture

### Frontend

- **No build system**: Pure HTML/CSS/JS. `frontend/index.html` is a single-page application.
- `frontend/js/main.js` contains all client logic. `frontend/js/workflow/` contains additional workflow modules.
- API base URL is auto-detected: `http://localhost:5002` for localhost, empty string (same-origin) for production.
- In local dev, Flask serves static files directly via `app.static_folder`.

### Backend (`backend/`)

- **Entry point**: `app.py` — a monolithic Flask app with ~30 API routes.
- **WSGI entry**: `wsgi.py` at project root (adds `backend/` to `sys.path`).
- **Port**: 5002 (hardcoded in `app.py`, `gunicorn_conf.py`, and Nginx config).

#### Core Services (`backend/services/`)

The backend merges three original modules:

1. **`splitter/`** — Novel text analysis and outline splitting engine. Contains `novel_splitter.py` and `hook_tags.json` (core tag taxonomy).
2. **`adapter/`** — Adaptation framework generation. `llm_extractor.py` (100K+ lines, contains massive prompt templates) extracts elements via LLM; `hook_matcher.py` matches core scenes to hook tags.
3. **`writer/`** — Chapter-by-chapter writing orchestration (`novel_generator.py`).
4. **`rewrite_engine/`** — **Bridge** to the standalone `novel-rewrite-engine` module. Calls `scripts/backend_generate.py` via subprocess (Popen with JSON stdin/stdout protocol). This is how the third-part engine is integrated — do not try to import it directly.

#### Workflow State (`backend/services/workflow_state/`)

- Persisted in JSON files under `backend/output/workflow_state/` (file repository) and synchronized to MySQL (task table).
- `TaskService` / `Step1DraftService` / `Step2DraftService` manage the 3-step workflow state.
- The file repository is the source of truth for draft content; MySQL stores task metadata for the sidebar.

#### Routes (`backend/routes/`)

- `history_reference.py` — routes for browsing historical "爆款" (hit novel) reference data from `novel-splitter/runs/`.

#### Models (`backend/models/`)

- SQLAlchemy declarative models. `Task` is the primary workflow task model.
- Database setup: `backend/db/base.py` (DeclarativeBase), `backend/db/session.py`.

### Standalone Engines (Subprocess/CLI)

- **`novel-rewrite-engine/`** — A fully independent Python module for 10-chapter short novel generation (8K–12K characters). Has its own `config/`, `generators/`, `scorer/`, and `scripts/`. The backend talks to it exclusively through `backend/services/rewrite_engine/bridge.py`.
- **`novel-splitter/`** — Historical reference data and standalone splitter scripts. The `runs/` directory contains dated output used by the history reference feature.
- **`novel-adaptation-workflow/`** — An earlier standalone Flask app. Most of its functionality has been merged into `backend/app.py`; this directory is largely superseded.

### Authentication

- OAuth 2.0 integration with a kanban system (看板) at `manager.tianzhi8888.com`.
- Set `OAUTH_ENABLED=false` in `.env` to disable login checks for local development.
- When disabled, the `/api/me` endpoint returns a mock user (`demo_user`).
- In production, the kanban system passes user info via `X-User-Id` / `X-User-Nickname` headers or query params (iframe mode).

### Environment Variables

Key variables from `.env`:

- `OAUTH_ENABLED` — toggle OAuth login checks
- `FLASK_SECRET_KEY` — session secret
- `KANBAN_BASE_URL` / `KANBAN_CLIENT_ID` / `KANBAN_CLIENT_SECRET` / `KANBAN_REDIRECT_URI` — OAuth config
- `VOLCENGINE_API_KEY` / `VOLCENGINE_BASE_URL` — LLM provider (Volcano Engine ARK)
- `FRONTEND_URL` — OAuth callback redirect target

## Testing

- Uses `pytest` with Flask's `test_client`.
- Tests are in `backend/tests/`.
- The `client` fixture in `test_task_sidebar_and_step1_draft_routes.py` sets `TESTING=True`, points `WORKFLOW_STATE_DATA_DIR` to a `tmp_path`, and mocks the user.

## Important Notes

- **Do not** try to inline `novel-rewrite-engine` into the backend. It is designed to run as a subprocess via the bridge.
- `backend/services/adapter/llm_extractor.py` is extremely large (~100K) because it contains massive inline LLM prompt templates. Be cautious with bulk edits.
- The frontend uses relative paths and the `file://` protocol in local development; do not introduce frontend routing that depends on a dev server.
- Backend output directories (`backend/output/`, `backend/tests/snapshots/`) are created automatically at startup if missing.
