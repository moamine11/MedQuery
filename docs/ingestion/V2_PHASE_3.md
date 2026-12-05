# V2 Phase 3 implementation and validation

**3 December 2026.** The V2 pharmaceutical schema, structured importer, research lookups, and synthetic ENSIA smoke workflow are implemented. Database validation used a temporary pgvector container. The real workbook pilot is prepared and awaits clearance. V1 and the persistent V2 baseline received no connections or changes as part of Phase 3.

## Deliverables

| Deliverable | Result |
| --- | --- |
| Versioned V2 migration | Adds the `pharma` schema and version 3 ledger entry. Reuses MedQuery sources, documents, versions and assets. [Migration](../../database/v2_migrations/003_pharma.sql) · [Schema and research semantics](../../database/v2_migrations/PHARMA_SCHEMA.md) |
| Workbook importer | Streams typed cells and original Excel representations. Validates exact bytes, sheet names and headers. Supports row checkpoints or whole-workbook rollback. [Importer](../../ingestion/pharma/importer.py) · [XLSX reader](../../ingestion/pharma/xlsx.py) |
| Mappings and real pilot | Five workbooks, ten sheets and 23,673 audited record-like rows in the pilot. Full mapping covers 22 workbooks, 74 sheets and 141,367 audited rows. [Column mapping](../../ingestion/pharma/workbook_mappings.json) · [Local staging runbook](V2_PHARMA_INGESTION.md) |
| Lookup functions | Parameterized DCI, brand, registration, form and strength searches, dated status evidence, adverse status evidence and comparison by edition. Returns unknown and conflicting outcomes with evidence. [Research functions](../../ingestion/pharma/retrieval.py) |
| Essential medicines | Reviewed PDF table rows use the same core asset and cell-level citation model. The importer requires explicit visual adjudication and matching PDF identity and cell locators. [Reviewed PDF importer](../../ingestion/pharma/reviewed_pdf.py) |
| Synthetic validation | Synthetic registry, historical and availability XLSX fixtures plus an in-memory essential-list PDF. [Fixtures](../../tests/fixtures/pharma) · [Tests](../../tests/test_pharma.py) · [Complete test results](phase3-validation/test-suite.txt) |
| ENSIA smoke test | Generates the sole PDF input inside the smoke workspace and uses the V2 runner, resource profile and pinned V1 model. [Notebook](../../notebooks/phase3_ensia_synthetic_smoke.ipynb) · [Local run log](phase3-validation/local-smoke.txt) · [Machine-readable result](phase3-validation/local-smoke.json) |

The mapping was cross-checked against **1,064 audited header coordinates** and **73** sheet relationships carried forward by the academic selection. This check used the saved audit artifacts. Workbook titles, statuses, dates and the full 141,367-row load have not been verified by importing real files.

## Synthetic results

- **80 tests passed**, including **15 Phase 3 tests**, with migrations 001, 002 and 003 applied to a fresh isolated PostgreSQL instance. The run covered repeated registration numbers, different presentations, duplicate citations, conflicting and unknown statuses, overlapping editions, annual registration events, missing and invalid dates, formatted identifiers, decimal commas, units, multilingual text, and original Excel serial and formula evidence.
- A constraint error in the second chunk preserved the first checkpoint and rolled back the failing chunk. Replay completed the original batch. A separate whole-workbook transaction rolled back its core metadata and observations. Concurrent imports of the same file converged on one batch, while a separate edition imported concurrently.
- Tests reconstructed workbook cells, checked database foreign keys and cell references, and rejected unresolved OCR candidates, mismatched PDF bytes and out-of-bounds cell locators. Access tests denied unauthorized SQL reads and writes and checked the real-asset view gate using synthetic records.
- The local V2 smoke processed **three synthetic PDF pages** with two extracted and one held for review. It verified **two** chunks with **six** citation spans and produced **two 384-dimensional pinned E5 CPU embeddings**. Replay reused all three page checkpoints and both embeddings, with matching chunk and embedding output hashes. The cold extraction reported approximately 1,009 MiB peak worker RSS using one local worker. Four Tesseract language packs were detected. Docling generated a candidate, and Paddle was detected but did not run on this fixture.

## Remaining blockers

1. Use the standing academic authorization and exact mapped file hashes for local staging. Confirm per-sheet observation dates and reconcile the October non-renewal row-count discrepancy. Then run the ten-sheet pilot and reconcile row counts and source citations before expanding.
2. Finish the Phase 2 visual adjudication and applicable local-use decisions for essential-medicines tables. This includes the bilingual Algerian annex and affected WHO corrections and footnotes. No real PDF rows were staged.
3. Run the synthetic notebook on the assigned ENSIA H100 MIG session to measure CPU/CUDA vector parity and validate live cgroup headroom and checkpoint storage. The available local runtime is CPU-only. Any subsequent transfer of real PDFs requires the existing asset-level approval process.

The pharmaceutical research view has no application integration or assigned login. Authoritative clinical retrieval remains disabled.
