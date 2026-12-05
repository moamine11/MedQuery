# Academic asset audit and completion report

The 3 December 2026 revision applies the standing policy in the root [AGENTS.md](../../AGENTS.md). The audit matched the frozen V1 extraction selection, integration plans and exclusions, the V1 dump asset data and private-sharing registry, V2 Phase 1 and Phase 1B candidate and baseline registries, the previous academic selection and restriction queue, and the available processing, rejected-transfer and test logs. It used the frozen candidate inventories and local originals because the initial harvest's `file-inventory.csv` and workbook relationship CSV are absent from the workspace. All 28 frozen V1 inputs referenced by the revision matched their stored digests. Nothing was written to the existing V1 or V2 database destinations.

## Conflicts and corrections

| Previous behavior | Current behavior |
| --- | --- |
| The Therapeutic Guidelines adapter set an intake hold for any `supplied_local` record or a broad catalogue `permission_required` label. | Local supply and unknown source rights are ordinary intake provenance. The known operation-specific restrictions in the collection remain on the exact assets. |
| V2 Phase 1 treated unresolved private extraction and embedding rights as selection barriers. The later selection used a single permission queue for several types of issue. | The prior license assertions remain in source records. Designated assets use the academic declaration, while decisions name a documented processing conflict, a technical problem, or the specific identity, edition or scope issue. |
| Phase 9 offered a strict-license mode that assigned unknown-license PDFs to local fallback. | The historical option name is accepted for replay and uses the private academic baseline. Explicit asset-specific fallbacks remain available. V2 campus transfer uses the exact-scope ENSIA workflow. |
| Workbook staging required a fresh approval file, and reviewed real workbook retrieval required the version and asset to have an explicit allowed status. | The exact mapped workbooks can use standing authorization in isolated staging. Migration 004 recognizes the recorded workbook basis after the same batch and row review and checks the version and asset for concrete restrictions. |
| License evidence and work scope were carried together in some selection records. | Canonical record and asset metadata carry `academic_authorization`. License and acquisition evidence remain in their existing provenance fields. Load attempts retain the authorization and the research lane for V2 PDFs. |

## Historical impact

- **V1.** The dump contains 98 assets with `use_status = unknown`. The final selection excludes or holds 203 physical paths. The older adapter reports identified **82** plan-eligible Collection 3 PDFs and two cross-collection aliases affected by the broad intake rule. The revised ledger preserves the exact-byte and alternative-rendition references. The Phase 9 inventory reports zero local fallbacks in the executed run. The Phase 10 report separates 40 direct sharing clearances from 58 indexed assets with unresolved source sharing. Sharing classifications concern transfer of source PDFs.
- **V2 Phase 1 and Phase 1B.** Both record 277 rows with `local_rights_unresolved`, including 22 workbooks. Four PDF rows were held with only that reason. The 2019 ACR axial SpA full guideline was already restored in the later selection. The KDIGO AKI guideline is restored in this revision. SIGN 155 and SIGN 159 retain the exact extracted transformation conditions. Both versions also record 72 rows labeled `rights_restricted`. Nine of these had no separate recorded reason. Eight IDSA/ESCMID SAB items retain the software-incorporation restriction. The 2026 ACR summary moved to eligible contextual processing after review of its reserved-rights notice.
- **Prior academic revision.** The permission-review list contained 110 readable PDFs. The new revision restores seven, moves five to document identity, relationship or coverage review, archives the ESH slide deck as presentation material and records concrete processing restrictions for the other 97. The audit also identifies ten PDFs already restored in the previous selection that were affected by earlier rights or intake holds.
- **Updated selection.** The 40 eligible PDFs total 3,064 physical pages. The generator verified all hashes, page counts, identity and URI checks, and confirmed no exact-byte collision with the 98 selected V1 assets. Across the 736 candidate rows, 106 rows match the retained V1 corpus, including aliases, and 22 are selected structured workbooks. The remaining 568 rows keep specific decisions in the exclusion ledger.

### Newly restored PDFs

| Asset | Physical pages | Research role and basis |
| --- | ---: | --- |
| WHO Model Formulary for Children, 2010 | 528 | Historical comparison. Its rights notice and permissions contact remain recorded. |
| ACR axial spondyloarthritis summary, 2026 | 23 | Contextual summary. Its reserved-rights notice remains recorded. |
| KDIGO acute kidney injury guideline, 2012 | 141 | Dated contextual reference. The later update in the inventory is a public-review draft. |
| WFH haemophilia guideline, English third edition | 158 | Historical reference. Recovered and verified the exact local archived bytes. |
| WFH haemophilia guideline, Arabic third edition | 176 | Parallel-language reference. The source states terms for reprinting, redistribution and translation. |
| SPILF/SPLF community-acquired pneumonia update | 19 | French reference. The prior finding establishes no publisher reuse grant. |
| Algerian Ministry maternity protocols | 350 | Algeria-specific reference. The recorded UNICEF site access terms do not establish a conflicting term for this designated PDF. |

Source notices, catalogue metadata and cross-edition relationships remain in the new inventory. The English WFH source was copied to a confined ingestion path and its original archive locator was retained.

### Corpus holds

The 97 concrete restriction records cover 74 NICE assets with recorded international AI licensing requirements, eight IDSA/ESCMID SAB assets with software-incorporation terms, three MSF exports with reproduction or adaptation restrictions, three ESC assets with recorded software or AI conditions, two SIGN documents with transformation terms, two GOLD editions with recorded copying restrictions, one GINA edition with an explicit copying prohibition, two KDIGO items with reproduction or storage conditions, one Resuscitation Council UK guideline with an imprint reproduction condition, and one HCSP replacement with a reproduction restriction. Each row carries the recorded basis and available evidence. The review used the publisher evidence already on record.

Three priority replacement paths remain encrypted and correspond to two works, GINA 2026 and GOLD 2027. The original travel-guidance harvest is HTML. The readable HCSP replacement remains in the restriction group. Five KDIGO ancillary or translated items need exact source or parent coverage review. The April 2026 Algerian oncology collection needs chapter-level reconciliation against the 2024 baseline. Other exclusions are preserved individually for relevance, teaching-only use, duplicated or alternate bytes, draft or superseded coverage, lack of a local rendition, or overlap with their parent work.

The local decision files under `data/ingestion/v2/academic-policy-2026-12-03/` include `candidate-inventory.jsonl`, `permission-hold-reassessment.csv`, `v1-exclusion-reassessment.csv`, `remaining-exclusions.csv`, `pdf-delta-selection.json`, `pharma-workbook-selection.json` and `validation.json`. Regenerate into a new directory with `PYTHONPATH=. .venv/bin/python docs/ingestion/revise_v2_academic.py --output <new-directory>`. The frozen manifests and reports remain available at their original paths.

## Files changed

- **Created.** `AGENTS.md`, `CHANGELOG.md`, `docs/ACADEMIC_ASSET_POLICY.md`, `docs/ingestion/DATA_COLLECTION_PLAN.md`, this audit, `ingestion/academic_policy.py`, `database/v2_migrations/004_academic_asset_authorization.sql` and `tests/test_academic_policy.py`.
- **Modified runtime and schema.** `ingestion/adapters.py`, `ingestion/metadata.py`, `ingestion/extraction/selection.py`, `ingestion/transfer.py`, `ingestion/storage.py`, `ingestion/pharma/__main__.py`, `docs/ingestion/metadata.schema.json`, `docs/ingestion/v2_academic_decisions.json`, `docs/ingestion/resolve_v2_candidates.py`, `docs/ingestion/resolve_v2_phase1b.py` and `docs/ingestion/revise_v2_academic.py`.
- **Modified documentation.** `README.md`, `database/v2_migrations/PHARMA_SCHEMA.md`, and the ingestion metadata specification, V1 HPC and teammate guides, local implementation plan, V2 roadmap, prior academic selection, Phase 2 pilot record, Phase 3 and 4A pharmaceutical guides, Phase 4B ENSIA plan and local pharmaceutical runbook.
- **Extended tests.** `tests/test_pharma.py` tests that the standing declaration permits reviewed workbook evidence with unknown license status and that a concrete restriction still blocks access. The new policy suite exercises license variants, supervisor-supplied sources, government and copyrighted publications, absent redistribution rights, exact duplicates, clinical currency, irrelevance, corrupt input, specific restrictions, and workbook staging without a fresh approval.

## Verification and processing

The 89 tests in `bash tests/run_isolated.sh` passed against a fresh isolated pgvector database with migrations 001–004. All 22 mapped workbooks were staged locally, with 74 complete sheets and 141,367 preserved observations. The five-workbook pilot accounted for ten sheets and 23,673 observations. The current record retains the known October non-renewal masthead discrepancy and pending clinical and pharmaceutical evidence review.

| PDF processing cohort | Assets | Physical pages attempted | Pages marked for review | Chunks | Citation spans |
| --- | ---: | ---: | ---: | ---: | ---: |
| Restored in this revision | 7 | 1,395 | 1,053 | 3,380 | 19,537 |
| Restored in an earlier revision after an intake or rights flag | 10 | 484 | 361 | 1,152 | 6,431 |

The extraction runner used the local PyMuPDF, Poppler and Tesseract profile. It processed every selected physical page with zero failed or unreadable pages. Both chunk runs passed citation validation with zero errors. The review queue retains unresolved reading order, table or figure relationships, and OCR disagreements in critical text. The workflow carries usable text into research staging with the review items preserved for adjudication. The 23 other verified, already-eligible PDFs remain scheduled in the selection outside this retrospective cohort.

Both PDF cohorts completed offline embedding and isolated PostgreSQL staging. The saved databases contain 17 completed extractions, 4,532 pinned multilingual E5 small vectors, 25,968 citation spans and 1,232 staged tables. Clinical review counts are zero. The pharmaceutical backup was restored and verified with 22 standing-authorization batches and zero approved batches or research-visible observations. All three backups remain in the ignored local data tree.

The exact cohort results and test log are under `data/ingestion/v2/academic-policy-2026-12-03-final/` in `reprocessing-summary.json` and `test-suite.txt`. The remaining work is visual adjudication of flagged PDF content, pharmaceutical batch and row review, and resolution of the documented source, edition and technical holds. The root `AGENTS.md` is the repository-wide instruction and the repository has no nested `AGENTS.md` or `AGENTS.override.md` files.
