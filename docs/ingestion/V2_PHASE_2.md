# V2 Phase 2 local PDF extraction pilot

The 2 December pilot record below is historical. See the [3 December audit](ACADEMIC_ASSET_AUDIT_2026-12-03.md) for current local processing and workbook staging.

**Decision, 2 December 2026.** The isolated database test environment and local extraction pilot are ready for use. Keep the PDF production batch gate closed pending the document-quality checks and ENSIA authorization below. Phase 3 structured schema design and synthetic testing can proceed independently. The five-workbook real-source pilot still needs workbook/operation-specific scope, and any persisted load remains a later authorized action.

## Isolation and baseline

The 13 database tests shared the application connector. With the default environment it resolves to the V1 endpoint, and the shell did not export credentials from the Compose dotenv file. Phase 0 ran the suite by overriding the connector in-process against a disposable migration database. The new repeatable entry point provisions a fresh SCRAM-authenticated pgvector instance on an ephemeral loopback port, applies both migrations, verifies the database, role and cluster identity, and removes the container at exit. The production connection defaults remain as before.

```bash
tests/run_isolated.sh
```

**65 tests passed**, including all six schema and seven storage integration tests and three new extraction regressions. Only synthetic fixtures entered the temporary database. Neither V1 nor the restored V2 database was contacted. The offline Phase 0 verifier checked all 155,133 frozen row fingerprints, 98 baseline assets, and the documented embedding and citation counts. The two pinned Phase 0 input hashes matched. [Test log](../../data/ingestion/v2/phase2/test-suite.txt) · [Offline verification](../../data/ingestion/v2/phase2/baseline-verification.json)

## Pilot scope and reproducibility

The pilot coverage file keys all 33 planned PDFs by source digest. Private sampled extraction used six assets with a documented local basis. It used the older pilot's paired Order 21 renditions, the WHO general list, the ESH diagnostic consensus and ALAT COPD, plus the HyperChildNET/EAP management chapter for two-column recommendations and table interaction. Exact pages follow.

| Source | Physical pages | Scope and quality target |
| --- | --- | --- |
| Algerian Order 21, French and Arabic editions | 1–4 in each | Official order and annex under the existing Article 11 decision. Check RTL, mixed-script source anchors, scanned grid, identifiers, strengths, article text and date. |
| WHO general list, 24th edition | 4, 8, 16 | Visually screened WHO-owned content under CC BY-NC-SA 3.0 IGO. Check the corrigendum continuation, table cells, footnote markers and physical-to-printed-page relationship. The logo-bearing first corrigendum page stayed outside the extraction sample. |
| ESH orthostatic-hypertension consensus | 2 | CC BY 4.0. Check ordinary clinical prose, numeric intervals and two-column order. |
| ALAT COPD | 4 | CC BY 4.0. Check Spanish headings, recommendation prose and numeric qualifiers. |
| HyperChildNET/EAP blood pressure management | 2 | CC BY 4.0. Check clinical recommendations, two-column order, table extent and footnotes. |

The fixtures exercise French clinical text, sections, decimal commas, units, negation, a born-digital table, a scan of that table, a footnote and a document-level correction. A scanned Spanish page exercises the new Spanish OCR route. They are original test inputs and stand in for unresolved French clinical documents, including the 2026 Algerian pain guide and SAPP COPD, and for layout and editorial cases from the ACR historical editions. The oncology comparison uses private visual reading and PDF navigation metadata. It has its own reconciliation hold. [Source-scope evidence](V2_CANDIDATE_RESOLUTION.md) · [Pilot coverage](../../data/ingestion/v2/phase2/pilot-coverage.json) · [Oncology chapter crosswalk](V2_ONCOLOGY_EDITION_COMPARISON.md)

Use the project venv, Poppler, and available local Tesseract with `ara`, `fra`, `eng` and `spa`. The measured run used the locally unpacked Tesseract 5.3.4 and the available local layout and OCR adapters where routed. Set `MEDQUERY_TESSERACT` and `MEDQUERY_TESSDATA` to override their paths. The output identity guards checkpoints against incompatible code, engine models or input scope. When deliberately changing one of these, retain the old evidence and use a fresh output directory.

```bash
PYTHONPATH=. .venv/bin/python docs/ingestion/run_v2_phase2_pilot.py
```

## Measured extraction quality

| Run | Physical pages | Page statuses | Chunks | Citation spans |
| --- | ---: | --- | ---: | ---: |
| Cleared PDF sample | 14 | 2 extracted, 12 need review | 22 | 151 |
| Synthetic fixtures | 5 | 2 extracted, 3 need review | 4 | 9 |

Both runs completed with zero failed or unreadable pages and zero citation validation errors. The checks verified asset identity, physical pages, printed labels when found, source slices, normalized offset maps, block anchors and bounding boxes. No reviewed-table or held block entered a chunk. A repeat reused all 19 page checkpoints. The pinned V1 tokenizer and `section_aware` parameters of 300/380/450 tokens with zero overlap matched the ENSIA runner. Offline CPU inference on four **synthetic** chunks produced four compatible 384-dimensional E5 vectors. The maximum absolute norm deviation was 7.35 × 10⁻⁸. The real sample produced extraction and chunk artifacts only. [Machine-readable results](../../data/ingestion/v2/phase2/pilot-results.json) · [Cold run](../../data/ingestion/v2/phase2/pilot-run.txt) · [Resume](../../data/ingestion/v2/phase2/pilot-resume.txt) · [CPU smoke](../../data/ingestion/v2/phase2/synthetic-cpu-embed/embedding_summary.json)

| Check | Observed result and outstanding acceptance condition |
| --- | --- |
| Reading order and clinical prose | ESH p. 2 followed the left-column testing and therapeutic sections before the right-column conclusion, preserving the sampled 1, 3 and 5 minute interval. HyperChildNET p. 2 preserved the introductory and right-column patient-history sequence, with its table held. ALAT p. 4 preserved the sampled headings and the ≥60% qualifier. These checks cover the reviewed passages. Confirm recommendation order and its relationship to figures and tables in the ENSIA smoke sample. |
| OCR, terminology and normalization | Synthetic French retained accents, the test terminology, decimal commas, units and negation across normalized text and citations. Synthetic Spanish OCR retained the accented text and the test quantity in source evidence, with the critical OCR line held. For the real French order p. 1, Tesseract misread the stamped year as 2028 and the block was held. Arabic p. 2 had ~41 mean OCR confidence. The Arabic articles and mixed-script annex need bilingual visual adjudication, including marginal marks. |
| Scanned medical tables | Docling returned five-column candidates on pp. 3–4 in both Order 21 renditions. Visual review confirmed the apparent 42-to-43 row boundary. Candidate cells merged neighboring rows and confused digits or unit characters, including near that boundary. OCR text is insufficient for cell fidelity. Complete the bilingual row/cell comparison on ENSIA and require exact identifiers, strengths, units, form, wrap ownership, row order and source coordinates before reusing any table facts. |
| Born-digital tables and corrigenda | Thin filled rules had hidden WHO grids from native table routing. After the fix, p. 4 produced separate Delete and Insert candidates, including the added concentration in the Insert cell. Both sets stayed held. Pp. 8 and 16 yielded grid candidates and printed labels `page 3` and `page 11`. Physical p. 4 and the cited target on the corrigendum remain distinct locators. Cell merges, footnote links and a complete correction-to-target map still need review. |
| Scanned fixture and footnotes | The OCR-only table caption now requests layout analysis. The fixture's born-digital table yielded all six candidate cells and a footnote candidate. Its scanned counterpart retained matching OCR text and footnote candidates but yielded zero resolved cells. Context and raw evidence were preserved while both table pages contributed zero normalized prose. An uncaptioned or low-quality scan still needs visual validation. |

The ENSIA runner uses the same extraction profile and section-aware chunk interface. It rejects failed or unreadable pages before chunking and invalid chunk citations before embedding. Code-archive inclusion and the pending decision's rejection were checked locally. Table candidates and OCR review flags require an explicit quality decision outside the runner before any downstream staging.

## Remaining ENSIA transfer and execution requirements

1. Record approval for each exact asset digest and edition, including the permitted PDF operations and returnable derivatives. For WHO, screen the full files for credited third-party content and marks and record attribution and licence obligations. Confirm source-specific limits for the academically selected material, including the unresolved French guidelines and historical publications. Secure the current institutional and ENSIA controls for named users and operators, access and backups, workspace location, storage allocation, retention and deletion, and the approved return channel and recipients. The existing approval decision has **zero approved assets**. Public redistribution and commercial use remain disabled.
2. From the reviewed batch plans, create a portable selection containing only explicitly cleared whole assets within the batch and complete primary/annex bundles. Preserve keys, record identities, digests, byte counts, physical page counts and approved metadata. Use `raw/<collection>/<asset_path>` and omit private inventories and held entries. Bind the real approval JSON to the exact portable selection bytes with `transfer_authorized: true`, `source_selection_sha256`, and unique `transfer_ready_assets` objects containing `asset_key` and `sha256`. Keep the formal scope evidence alongside the decision in the authorized project workspace. A page-only local permission does not authorize upload of the containing PDF.
3. Package the V2 code, the reviewed selection, approval, a path map, the approved PDFs and per-member SHA-256 checksums. Independently compare the ZIP member names and digests against the approved selection and verify archive checksums before and after transfer. Exclude V1 inputs and artifacts, both database credentials and backups, workbooks, other candidates, and locally scoped pilot materials. The V1 packaging helpers provide archive and checksum mechanics. The documented V2 approval remains the authority for membership.
4. In the isolated ENSIA workspace, use V1 setup groups 1–2, the V2 profile and the pinned model cache and tokenizer. Verify installed OCR language packs, local Docling and Paddle, and no network model resolution during processing. Run `../setup/embedding-venv/bin/python -m ingestion.hpc_v2 --preflight` from the V2 repo. Confirm the H100 MIG 3g.47gb device and PyTorch 2.5.1+cu124 with CUDA 12.4, cgroup limits, free storage on the input, cache and output mounts, and usable persistent checkpoint storage. Start at three workers, one OCR thread per worker, and CUDA batch 128. Use two workers if the live resource check warrants it.
5. Run an approved ENSIA smoke sample with explicit asset and physical-page selectors under the V2 profile. Check multilingual installed engines, tables and OCR fixes, and run CPU/CUDA inference on the same small permitted smoke input. Verify the pinned representation and numerical consistency within inference precision. Confirm table and corrigendum handling, joint Arabic/French annex cell and locator comparison, and the quality thresholds below. Full-corpus extraction, OCR, chunking and embeddings run only on ENSIA.
6. Run each approved complete batch separately with the V2 command in the runner guide. The proposed batches have **6 / 4 / 23 PDFs** and estimated storage requirements of **16.12 / 15.14 / 17.15 GiB**, including setup and reserve. Confirm available space before every batch and track actual use. Keep checkpoints on the approved persistent volume. Use the approved return channel for the reviewed manifest, path map, checksums, runtime and verification reports, and verified extraction, chunk and embedding artifacts. Use the Group 9 member list with V2 paths, add `runtime.json` and the reviewed V2 manifest identity, and verify the member and outer checksums before accepting results or retiring the approved campus copy.

The offline readiness check verified all 33 digests and page counts, all three portable selection digests, disjointness from V1 and the pinned model and tokenizer. The existing runner rejected the pending decision. Local preflight stopped at the cgroup check, so the actual ENSIA environment and CUDA path remain unverified. All 110 additional candidates remain in the private inventory for incremental batching by recorded disposition. [Readiness evidence](../../data/ingestion/v2/phase2/ensia-readiness.json) · [ENSIA runner guide](V2_ENSIA_HPC.md) · [Transfer decision](../../data/ingestion/v2/academic-revision/hpc-transfer-eligibility.json)

## Phase 4A follow-up

The visual review of the 12 flagged pages, bilingual annex alignment checks, WHO corrigendum and footnote findings, and oncology locator verification are recorded in the [Phase 4A extraction quality report](V2_PHASE_4A_EXTRACTION_QUALITY.md). Outstanding cell and release decisions remain held.
