# MedQuery | Multilingual medical retrieval

MedQuery is a private ENSIA academic corpus and local PostgreSQL/pgvector research pipeline for French, Arabic and English. It includes Algerian ministry and pharmaceutical material, international guidelines and educational resources. R1 supports retrieval experiments and source audits. Clinical publication remains closed.

Read the [illustrated corpus report](docs/reports/FINAL_CORPUS_REPORT.pdf), [restore and data contract](docs/handover/FORMAT.md) and [retention note](docs/handover/GOVERNANCE.md). In the private ZIP the PDF, FORMAT.md and GOVERNANCE.md sit at the root. Use the repository for the Python CLI.

**Task 5 and model handover.** Use base Qwen3.5-9B for internal research. The epoch-2 LoRA remains experimental. See the [workstream report](MODEL_WORKSTREAM_REPORT.md), [integration guide](MODEL_INTEGRATION_GUIDE.md) and [handover](MODEL_HANDOVER.md).

**Task 4 is complete.** [Qwen3.5-9B was selected](experiments/llm/reports/FINAL_MODEL_SELECTION.md) for adaptation. Gemma 4 12B is the strongest alternative. See the [final report and private access procedure](experiments/llm/reports/TASK4_FINAL_REPORT.md) and [ENSIA HPC notebook](experiments/llm/Task4.ipynb). The evaluation used two AI assessments without human or medical expert validation.

| R1 inventory | Count |
|---|---:|
| PDF assets / catalogue document keys | 481 / 479 |
| Pages / citation spans | 21,113 / 293,459 |
| Stored passages and vectors | 40,378 each |
| Distinct research results | 21,216 |
| Additional accepted citation aliases | 563 |
| Review / language exclusions | 18,209 / 390 |
| Workbook observations, all unresolved | 141,367 |

Results include 10,867 French, 10,217 English and 132 Arabic representatives. Treat every passage as unverified research evidence. Check editions, local applicability, missing context, numbers and original pages before drawing conclusions. The observation audit is restricted to authorized curators.

## Installation

Use Linux, Python 3.12, Git, Bash and Docker with the pinned pgvector image. Start at the repository root. The private data and model weights are distributed separately under their applicable controls. Do not add them to this checkout.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

The CLI uses Docker's local stdin transport and requires no database password or port mapping. For older DB workflows see .env.example. To use search, provision the pinned model once through your approved model cache. The following optional download sends the public model identifier only. Skip it on offline systems with the cache already installed.

```bash
.venv/bin/python -c "from huggingface_hub import snapshot_download; snapshot_download('intfloat/multilingual-e5-small',revision='614241f622f53c4eeff9890bdc4f31cfecc418b3',allow_patterns=['*.json','*.safetensors','*.model'])"
export HF_HUB_OFFLINE=1
```

The verified CPU environment used Transformers 5.24.1, Torch 2.15.0+cpu, tokenizers 0.23.3 and psycopg 3.3.9. Historical GPU service profiles require separate environments. Do not install the HPC dependencies over the local environment.

## Restore and use

Check the private ZIP digest against the owner's recorded SHA-256. Extract it outside the repository with restrictive permissions. Follow FORMAT.md to initialize a new container named mq-study and restore the portable snapshot. Keep the entire dataset on controlled local storage. Back in the code checkout, run the following examples in an authorized private terminal.

```bash
.venv/bin/python -m scripts.research mq-study --evaluate
.venv/bin/python -m scripts.research mq-study --language fr --search 'hypertension artérielle'
.venv/bin/python -m scripts.research mq-study --language ar --search 'ارتفاع ضغط الدم'
.venv/bin/python -m scripts.research mq-study --language en --search 'diabetes mellitus'
.venv/bin/python -m scripts.research mq-study --audit-dci 'paracetamol'
docker exec -it -u postgres mq-study psql -X -d medical_rag_v2_pharma_staging
```

The CLI is for local database owners. It returns at most five results with provenance. Never expose Docker access as an API. Applications should use a restricted read role on the research and citations views. Avoid the older staging helper for R1. Use exact cosine as a reference before experimenting with approximate indexing.

```sql
SELECT language, count(*) FROM corpus.research GROUP BY language;
SELECT decision, count(*) FROM corpus.chunks GROUP BY decision;
SELECT reasons, count(*) FROM corpus.review_queue GROUP BY reasons ORDER BY 2 DESC LIMIT 10;
SELECT sha, sheet, row_no, strength, recorded_status, review_state
FROM corpus.observation_audit WHERE search->>'dci_name'='paracetamol' LIMIT 5;
```

## Repository guide

- ingestion/ contains canonical academic policy, intake, extraction, chunking, local embeddings, storage and pharma normalization. Start with ingestion/extraction/page.py for routing and ingestion/chunking.py for accepted spans.
- database/ contains unchanged foundation migrations, the isolated release schema and integrity checks. scripts/ contains the release builder, importer, offline queries, audits, packaging and report renderer.
- tests/ contains synthetic fixtures, policy and extraction regressions and post-restore checks. experiments/ and notebooks/ retain research history. The old phase guides in docs/ingestion describe earlier datasets. Use the R1 documents for current totals and access.
- [Build and verification](docs/handover/BUILD.md) explains how to regenerate R1 from authorized local source holdings. [Decisions](docs/architecture/decisions/) and the [pre-release audit](docs/handover/FINALIZATION_AUDIT.md) record the background.

## Tests and report

```bash
PYTHONDONTWRITEBYTECODE=1 bash tests/run_isolated.sh
MEDQUERY_TEST_UPGRADE=1 PYTHONDONTWRITEBYTECODE=1 bash tests/run_isolated.sh
.venv/bin/python -m pip install -r requirements-report.txt
.venv/bin/python -m scripts.render_report
```

The suites use disposable Docker databases. For report regeneration install DejaVu fonts at the standard Debian/Ubuntu path. Edit docs/reports/report.md and use the supplied aggregate measurements.json. The report generator requires no private records. Test changes to the extraction profiles on authorized fixtures before proposing any new corpus revision.
