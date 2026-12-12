# MedQuery finalization audit · 12 December 2026

**Decision proposed for discussion.** Keep the current consolidation database unchanged. Build a reproducible research snapshot on a restored clone, with a separately removable V10 store. Give teammates one query interface and an independently usable synthetic setup. Keep clinical publication closed. This audit creates no release or import approval.

## Reconciled inventory

| Source | PDF assets | Pages | Chunks | Vectors | Citation spans | Pages needing review | Chunks touching those pages |
|---|---:|---:|---:|---:|---:|---:|---:|
| Local baseline | 138 | 9,948 | 21,900 | 21,900 | 149,919 | unknown | unknown |
| V5 | 147 | 1,796 | 3,245 | 3,245 | 19,626 | 1,271 | 2,627 |
| V7 | 94 | 2,301 | 3,639 | 3,639 | 31,545 | 1,463 | 2,306 |
| V9 | 5 | 2,630 | 4,135 | 4,135 | 30,548 | 1,113 | 1,632 |
| V10 temporary | 97 | 4,438 | 7,459 | 7,459 | 61,821 | 1,794 | 2,979 |
| Total | 481 | 21,113 | 40,378 | 40,378 | 293,459 | — | — |

The 632 unique source hashes partition into 138 baseline, 343 new, 85 owner exclusions, 18 unprocessed language exclusions and 48 deferred. The 11 previously processed language exclusions are inside the 343. The V10 publisher file lists 46 deferred assets. Two one-page companion records in the reconciliation ledger cover the difference. Keep all 48 frozen. The optional V10 disposition file is absent. No raw PDFs are in this ZIP. Identity checks use recorded hashes, without rehashing original PDFs or establishing authenticity independently of the supplied records.

The 138 baseline assets map to 136 page-bearing document versions and 136 documents. The entire database also contains workbook metadata and has 141 documents, 158 versions and 160 assets. Of 136 extractions, 125 are completed and 11 staged. None are selected. All baseline chunks link to spans and vectors. No out-of-bounds baseline span offsets or vector norm failures were found. Clinical reviews, retrievable chunks, retrievable vectors and pharma research evidence each number zero.

The separate pharma schema contains 22 real XLSX batches, 74 completed sections and 141,367 unresolved observations. Preserve workbook, sheet, row, cell, dated status and conflicting observations. Keep structured lookup separate from semantic search. Do not collapse a registration, withdrawal or availability observation into a current product claim.

## Evidence and limits

The [HPC aggregate audit](hpc-audit-2026-12-12.json) covers 1,087 manifest entries and 761 receipt-bound paths across 49 verified batches. The latter include approval copies. V5 receipts bind fewer files than later runs. The local checksum pins this snapshot for repeat runs. Embedded receipts provide internal consistency only. We checked row counts, per-asset page counts, chunk-to-span ID coverage, vector correspondence, dimensions and norms. Full HPC citation semantics and reading order still require validation. Existing reports record verified spans and zero review-barrier violations.

The 343 manifest decisions pass the current academic policy. Every selection has an empty inventory map and sets `v2_load_authorized=false`. All 343 deny research visibility and flag currency as unverified. Clinical authority is unverified throughout. Roles comprise 192 supporting, 147 educational and four historical assets. Retain these classifications until reviewed. A source's reputation cannot settle whether a particular edition is current.

| Chunk tag | Baseline | HPC | Combined |
|---|---:|---:|---:|
| Arabic | 998 | 1,018 | 2,016 |
| French | 11,785 | 4,876 | 16,661 |
| English | 8,947 | 11,444 | 20,391 |
| Undetermined or multilingual | 69 | 851 | 920 |
| Other languages | 101 | 289 | 390 |

The 39,068 target-tagged chunks are a screening count. Check actual language locally at passage level, especially mixed pages, short strings and Arabic OCR. Route disagreements to review. Exact retrieval text repeats account for 819 excess rows within baseline and 1,211 within HPC. Cross-store overlap remains unmeasured. Record aliases and citation sets by source hash and passage hash. Collapse repeated hits at ranking time. Keep translations, later editions and conflicting numbers distinct. Compare near duplicates within language and preserve variants in dose, unit, negation, date and population.

The chunker checks extracted block status, source ranges, geometry and continuity. Discarding every flagged page would affect 9,544 of 18,478 HPC chunks. Rejoin spans to source blocks and review items. Hold overlaps with suspect text, incomplete context, uncertain reading order, unverified tables, diagrams, algorithms and high-risk numeric evidence. Keep independently validated spans from mixed pages as candidates. Recover baseline quality metadata from matching extraction artifacts or mark it unknown. Never infer a clean page from missing flags.

## Proposed implementation order

1. **Freeze inputs and reconcile code.** The starting branch was `nlp/final-corpus` at `272094c` with eight modified tracked files and 45 untracked files. Preserve that work separately before cleanup. Compare HPC native table handling in `experiments/extraction/engines.py`, bounded rendering in `worker.py`, checkpoint compatibility in `runner.py`, VLM package fingerprinting in `vlm_gpu.py` and the single archived-source exception in `ingestion/intake.py`. Port general fixes with regression fixtures. Keep the exception scoped to its original source. Archive the four HPC recovery scripts as private history. The older GPU handover is historical. Keep existing CLI paths and migrations 001–011.
2. **Build a new private import revision.** Bind source hashes, record/version keys, exact aliases, parents, approvals, provenance, retention class and policy results. Reconstruct validated inventories from matching local evidence. A provisional Phase 1b key join covers only 171 of 343 assets and does not establish byte identity. The storage loader requires validated inventory entries. Check for version collisions and annexes split across runs before writing. Obtain a scoped load decision for the new revision. Never edit frozen flags. Recheck positive eligibility at every boundary using asset, version and batch precedence. Quarantine missing or conflicting metadata with explicit reasons.
3. **Restore and rehearse.** Restore a consistent private baseline backup to a new isolated target. Verify migrations, pgvector, baseline digest and pharma totals. Reuse storage validators and load complete version groups transactionally with a source-to-database ID crosswalk. Compare checksums, citations, table references, model inputs and totals after a second import and a simulated interruption. Preserve structured review evidence alongside the relational rows. Keep the original baseline as rollback.
4. **Separate temporary storage.** Keep all V10 originals, derived artifacts and identifiers in a controlled removable store with its own backup policy. Federate only approved results behind one API. Use stable store-qualified IDs and merge exact cosine scores only after verifying identical encoding. The baseline model row matches HPC on multilingual E5-small, revision, 384 dimensions, cosine and e5_passage_v1. HPC has one fingerprint. Verify baseline pooling, prefixes, normalization and full fingerprint from original evidence or local parity tests before mixing scores. Use the existing query encoder. Avoid wholesale recomputation.
5. **Define a positive research allowlist.** Require separate visibility approval, policy eligibility, language, citation, quality, authority scope and retention checks before ranking. Existing `research_retrieve` is an opt-in staged-data helper and lacks the proposed release checks. Restrict teammate roles to approved views. Keep educational and historical results explicitly labelled and opt-in. Preserve geography, issuer, publication date and supersession. Evaluate Algerian applicability separately. Keep clinical views and pharma review gates intact.
6. **Validate and hand over.** Use stratified French, English and Arabic queries with bilingual review, including Algerian sources, OCR, conflicting editions, abstention and drug-value errors. Report recall@k, duplicate hits, correct citation rate and held-content leakage by stratum. Require zero leakage and test removal end to end. Ship a clean-clone guide, locked runtime profiles, synthetic fixture, restore checks, query examples and architecture, experiment, coverage and limitations reports. Keep private manifests separate from Git. No external delivery until recipients, storage and transfer scope are established.

## Retention and reproduction

The owner reports NICE, IDSA and ESC permission subject to deletion after presentation. Emails were not examined. The V10 register covers all 97 assets across 16 batches. Preserve the private register and record a responsible person and presentation trigger. Track the mixed ZIP itself, HPC and local originals, checkpoints, extraction outputs, spans, embeddings, indexes, caches, evaluation copies, logs containing excerpts, replicas, backups and teammate copies. Rehearse deletion on synthetic data. At the trigger remove restricted material everywhere and verify absence by the private crosswalk. Retain only permitted aggregate evidence. No deletion occurred during this audit.

The expected private directory was absent. The ignored mixed ZIP was in the repository root. Keep it out of commits, release bundles and repository-wide backups. Move it to approved private storage before packaging. These commands use the original location and require the local project environment with Python 3.11+ and Docker access.

```bash
.venv/bin/python -B -m scripts.audit_hpc_export medquery_codex_handover_20261211_233447.zip
docker exec -i -u postgres medquery-consolidation-db psql -XAt -d medical_rag_v2_pharma_staging < scripts/audit_staging.sql
PYTHONDONTWRITEBYTECODE=1 bash tests/run_isolated.sh
```

Compare the two baseline digests and the JSON counts. The SQL uses a read-only repeatable snapshot. The consolidation container has pgvector 0.8.7 and migrations 1 through 11. The separate V2 development instance is a different target. The existing disposable database suite passed 156 tests. The archive audit and SQL were exercised separately on the actual inputs. No production policy, migration, corpus row or release flag changed.
