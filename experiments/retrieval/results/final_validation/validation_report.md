# MedQuery Task 03 — Final Validation Report

- Generated (UTC): 2026-12-08T19:40:27.393807+00:00
- Branch/worktree root: `C:\Users\ACER 2022\MedQuery`
- Python executable: `C:\Users\ACER 2022\MedQuery\.venv\Scripts\python.exe`
- Virtual environment: `True`

> This report distinguishes software/test validation from retrieval-quality evaluation. The current relevance labels are provisional; the reported ranking metrics are not a clinically validated gold-standard result.

## Validation checks

| Check | Status | Details |
|---|---|---|
| Python environment | PASS | `C:\Users\ACER 2022\MedQuery\.venv` |
| Python compile check | PASS | compileall.log |
| Full repository unittest suite | FAIL | tests_run=95; see full_unittest.log |
| Recalculate metrics from saved benchmark results | PASS | evaluation.log |
| Benchmark artifact integrity (10 queries × 4 methods) | PASS | 40 runs; 200 ranked passages; CSV rows=200 |
| Read-only database/corpus/filter smoke test | PASS | loaded=14610; filtered=13086; excluded=1524 |
| Git diff whitespace check | PASS | git_diff_check.log |

## Database and evidence-filter smoke test

- Database: `medical_rag` (user `medical_user`)
- Research passages loaded: **14,610**
- Passages after evidence filters: **13,086**
- Excluded by filters: **1,524**

| Sample check | Result |
|---|---|
| `arabic_title_page_24052_excluded` | PASS |
| `arabic_bibliography_24058_excluded` | PASS |
| `arabic_clinical_passage_24133_kept` | PASS |

## Existing multilingual experiment artifacts

- Benchmark questions: **10**
- Retrieval runs: **40**
- Methods: BM25, DENSE, HYBRID, HYBRID_RERANKED
- Ranked passage rows: **200**
- Matching CSV rows: **200**
- Judgment statuses: `{'provisional_seed': 10}`

### Current evaluation summary

| Method | Queries | P@5 | Recall@5 | MRR | Mean latency (s) | Judgment status |
|---|---:|---:|---:|---:|---:|---|
| BM25 | 10 | 0.08 | 0.2 | 0.2 | 6.554260000000001 | provisional_seed_labels |
| DENSE | 10 | 0.08 | 0.25 | 0.25 | 7.11172 | provisional_seed_labels |
| HYBRID | 10 | 0.06000000000000001 | 0.15 | 0.15 | 7.226039999999999 | provisional_seed_labels |
| HYBRID_RERANKED | 10 | 0.08 | 0.25 | 0.2 | 137.89513 | provisional_seed_labels |

## Test interpretation and handoff notes

- Retrieval unit tests were previously run separately: **35/35 passed** (recorded in the project conversation).
- The multilingual retrieval benchmark was already executed: **10 queries × 4 methods = 40 runs**. This validation runner verifies those saved artifacts; it does not rerun the embedding or reranking models.
- The database smoke test is read-only and verifies corpus loading plus three previously checked Arabic title/bibliography/content filter examples.
- The full repository test suite is run by this script and its complete output is saved as `full_unittest.log`.
- `compileall.log`, `evaluation.log`, `database_smoke.json`, `benchmark_artifact_check.json`, and `validation_report.json` are saved alongside this report.
- Relevance judgments must be reviewed by a human/domain reviewer before describing P@5, Recall@5, or MRR as final benchmark metrics.
- All corpus data remains research-only/staged; this report does not imply clinical approval or deployment readiness.


