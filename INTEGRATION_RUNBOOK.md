# MedQuery / Dalil — Local Integration Runbook (`integration/mvp`)

> **Status:** Academic research prototype — not clinically validated. Keep private R1 archives, API keys, and session SQLite files outside this Git repository.

## 1. Prerequisites

- Docker with the pinned `pgvector` image (`pgvector/pgvector@sha256:b513c48566e4777cd3370451400000c78eda6a08131d68f4c31d4a76f27bd8fd`)
- Python 3.12 (recommended via `uv`) and Node.js 24+ (for built-in `node:sqlite`)
- Verified private R1 package (`medquery_final_corpus.zip`, SHA-256 `2f39d51b2ff2187762e0ac46bf42e1280d208189e33cbddb4e15f8f9f85c2f54`) unpacked **outside** this repository (e.g. `../data/r1_release/unpacked/`)

## 2. Restore R1 & Create Fast Read-Only Serving Views

After restoring R1 into a local `pgvector` container (`mq-study`, bound only to `127.0.0.1:5435`, see `docs/handover/FORMAT.md`):

```bash
# Apply fast materialized views (keeps corpus.* 100% immutable; ~60-155 ms cosine vs 184 s on raw view)
docker exec -i -u postgres mq-study psql -X -v ON_ERROR_STOP=1 \
  -d medical_rag_v2_pharma_staging < database/serving_views.sql

# Grant least-privilege read-only access (never grant corpus.observation_audit)
docker exec -i -u postgres mq-study psql -X -v ON_ERROR_STOP=1 -d medical_rag_v2_pharma_staging <<'SQL'
CREATE ROLE medquery_reader LOGIN PASSWORD '<strong-local-password>';
GRANT CONNECT ON DATABASE medical_rag_v2_pharma_staging TO medquery_reader;
GRANT USAGE ON SCHEMA serving, corpus TO medquery_reader;
GRANT SELECT ON serving.research_fast, serving.documents_fast TO medquery_reader;
GRANT SELECT ON corpus.documents, corpus.citations, corpus.pages TO medquery_reader;
SQL
```

Save `<strong-local-password>` outside Git (e.g. `../data/r1_release/.reader_pass`, `chmod 600`).

## 3. Set Up Python Environment & Offline `multilingual-e5-small` Cache

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python \
  --extra-index-url https://download.pytorch.org/whl/cpu \
  --index-strategy unsafe-best-match \
  torch transformers sentencepiece huggingface_hub "psycopg[binary]" numpy

# Cache exact R1 pinned revision once, then run offline with HF_HUB_OFFLINE=1
.venv/bin/python -c "from huggingface_hub import snapshot_download; snapshot_download('intfloat/multilingual-e5-small', revision='614241f622f53c4eeff9890bdc4f31cfecc418b3', allow_patterns=['*.json','*.safetensors','*.model','*.txt'])"
```

## 4. Start the Integrated Local Stack

### Terminal 1 — Local R1 NLP API (`:8108`)

Provider priority: `LLM_WORKER_URL` (local ENSIA HPC GPU `Qwen/Qwen3.5-9B`) → `OPENROUTER_API_KEY_FILE` (dev fallback using `qwen/qwen3.5-9b`) → extractive CPU preview.

```bash
HF_HUB_OFFLINE=1 \
MEDQUERY_DB_HOST=127.0.0.1 \
MEDQUERY_DB_PORT=5435 \
MEDQUERY_DB_PASSWORD_FILE=../data/r1_release/.reader_pass \
OPENROUTER_API_KEY_FILE=../data/r1_release/.openrouter_key \
NLP_API_PORT=8108 \
.venv/bin/python -m services.nlp_api.server
```

### Terminal 2 — Dalil Web App (`:3108`)

```bash
cd web
PORT=3108 \
NLP_API_URL=http://127.0.0.1:8108 \
DALIL_DB_PATH=../data/r1_release/dalil_sessions.sqlite \
node server.js
```

Open `http://localhost:3108`. Omit `NLP_API_URL` to run Dalil in standalone `mock` mode (9 synthetic documents, zero DB required).

## 5. Run Verification Suites

```bash
# 111 Python unit tests (query_processing v0.5.0, verification, evaluation, retrieval, R1 adapter)
HF_HUB_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest \
  tests/test_query_processing.py tests/test_verification.py tests/test_evaluation.py \
  tests/test_review.py tests/test_scoring.py tests/test_retrieval_*.py tests/test_r1_retrieval.py

# 10 Dalil end-to-end smoke checks against live stack
node web/test/smoke.mjs http://127.0.0.1:3108
```
