# CLAUDE.md

This file is the current working guide for agents editing `wenciai_v3`.

Last updated: 2026-06-01

## Project Overview

`wenciai_v3` is the active 文辞AI novel workflow project. It has four product stages:

1. AI拆解
2. AI改编
3. AI重写
4. 导语优化

The browser UI lives in `frontend/index.html`; workflow code is split under `frontend/js/workflow/`. The Flask backend lives in `backend/`. The long-form rewrite engine lives in `novel-rewrite-engine/`.

## Active Structure

```text
frontend/
  index.html
  css/style.css
  js/workflow/common.js
  js/workflow/init.js
  js/workflow/task1-split.js
  js/workflow/task2-adapt.js
  js/workflow/task3-write.js
  js/workflow/task4-intro-edit.js
  generation_trace.html
  rag_debug.html
  rag_library.html

backend/
  app.py
  db/
  models/
  repositories/
  routes/
  services/
  tests/

novel-rewrite-engine/
  scripts/
  generators/
  novel_introduction/
  data/
  outputs/
```

## Local Development

Backend:

```bash
cd /Users/xiaoruan/Desktop/wenciai_v3/backend
source venv/bin/activate
python app.py
```

Frontend:

```bash
open /Users/xiaoruan/Desktop/wenciai_v3/frontend/index.html
```

Health checks:

```bash
curl -fsS http://127.0.0.1:5002/api/workflow/metadata
curl -fsS http://127.0.0.1:5002/api/tasks?user_id=999
```

## Production Deployment

Current production checkout:

```text
/www/wwwroot/wenciai_v3
```

Standard deploy:

```bash
cd /www/wwwroot/wenciai_v3
git pull --ff-only origin main
bash deploy_bt.sh
```

The deployment script owns dependency installation, environment injection, Gunicorn restart, and health check. Manual Gunicorn commands in older docs are fallback/debug-only.

## RAG / Qdrant

Production RAG should use Qdrant Server:

```text
QDRANT_URL=http://127.0.0.1:6333
RAG_EMBED_MODEL=/www/data/models/sbert-local
HF_HUB_OFFLINE=1
TRANSFORMERS_OFFLINE=1
```

Rebuild current corpus assets:

```bash
cd /www/wwwroot/wenciai_v3
bash rebuild_rag.sh
```

Useful validation pages:

- `/generation-trace`
- `/rag-debug`
- `/rag-library`

## Current Agent Notes

- Do not assume old `frontend/js/main.js` exists or owns workflow logic.
- Do not use old deployment paths `/www/wwwroot/wenciai` or `/www/wwwroot/wenciai_v2`.
- For Step 3, inspect `frontend/js/workflow/task3-write.js`, `backend/services/rewrite_engine/`, and `novel-rewrite-engine/scripts/backend_generate.py`.
- For Step 4, inspect `frontend/js/workflow/task4-intro-edit.js` and `novel-rewrite-engine/novel_introduction/generate_intro.py`.
- For RAG rebuilds, keep online Step 1 splitter behavior intact; corpus rebuild/source-chapter-aware logic belongs in `novel-rewrite-engine/scripts/split_corpus_outlines.py` and `rebuild_rag.sh`.
- Generated outputs, cache files, Qdrant local storage, and trace artifacts should not be treated as source code.
