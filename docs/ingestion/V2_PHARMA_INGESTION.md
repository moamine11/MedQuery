# Local pharmaceutical ingestion runbook

The [academic asset policy](../ACADEMIC_ASSET_POLICY.md) authorizes local academic staging of the exact mapped workbooks. The import command uses the standing declaration when `--approval` is omitted. A supplied approval can add reviewed observation dates and source references.

## Prepare the structured pilot

The existing academic selection supplies the source scope. The checked-in mapping binds 22 exact file digests, eight column layouts, 74 sheet names and 141,367 audited record-like rows. The five pilot workbooks contain ten sheets and 23,673 record-like rows. The choices below reuse the previous audit. [Academic selection](V2_ACADEMIC_SELECTION.md) · [Phase 1B pilot](V2_PHASE_1B.md) · [Workbook mappings](../../ingestion/pharma/workbook_mappings.json)

| Workbook | Sheets |
| --- | ---: |
| October 2026 registry, temporary suspension, non-renewal and withdrawal | 4 |
| August 2025 standalone non-renewal | 1 |
| August 2025 standalone withdrawal | 1 |
| August 2026 historical register and status sheets | 3 |
| Annual 2025 registration activity | 1 |

Run these commands from the repository. The plan reads only the checked-in mapping.

```bash
.venv/bin/python -m ingestion.pharma plan --cohort pilot
.venv/bin/python -m ingestion.pharma plan --cohort pilot --approval-template > pharma-pilot-approval.json
```

The template contains blank authorization fields. Use this optional file to record a separate approval or reviewed dates. Record the supporting decision in `authority_reference`, the decision date in `approved_on` and each workbook’s scope decision in `scope_reference`. Preserve the exact workbook SHA-256, mapping SHA-256 and worksheet names, including trailing spaces. For each sheet with a verified date, include `observed_on` as a full ISO date and `date_evidence` with either a `reference` or an original masthead `cell` and `raw_value`. A cell reference is checked against the source. Retain empty metadata where a date remains ambiguous, including embedded status lists that cannot inherit the main registry date. An edition label is never expanded to an artificial day.

## Rehearse in a disposable local cluster

1. Create a fresh PostgreSQL 17/pgvector instance with separate credentials, SCRAM and an ephemeral or otherwise dedicated loopback port other than 5432, 5433 or 5434. Initialize `medical_rag_v2_pharma_staging`. Apply migrations 001 and 002 for a clean rehearsal, or restore a separately authorized V2 clone for a later integration rehearsal. Apply migrations 003 and 004, followed by core migration 005 and pharmaceutical migration 006, using `psql -X -v ON_ERROR_STOP=1 -f` against that explicitly selected disposable instance.
2. Obtain its PostgreSQL system identifier from the new instance with `SELECT system_identifier FROM pg_catalog.pg_control_system();`. Export it as `MEDQUERY_PHARMA_STAGING_CLUSTER_ID`. Set `PGHOST=127.0.0.1`, `PGDATABASE=medical_rag_v2_pharma_staging`, `PGPORT` to the dedicated port and `PGUSER` to the isolated staging role. Use a private passfile or dedicated staging password. The loader verifies database, role and system identifier. Install the project requirements, including the XLSX reader.
3. Run the following against the designated local directory containing the mapped `algeria/...` paths.

```bash
.venv/bin/python -m ingestion.pharma import --cohort pilot \
  --raw-root /path/to/cleared/local/workbooks
```

The loader verifies every file digest and size before SQL loading, checks the selected workbook bytes again, and verifies worksheet names and headers before registering each workbook. By default it commits observations and their checkpoint together every 500 rows. Rerun with the same plan and input to resume. Use `--atomic-workbook` on a fresh batch when you need a whole-workbook rollback on failure. An interrupted checkpointed batch must be resumed in checkpointed mode. Concurrent imports of the same digest serialize.

The CLI reports per-sheet audited counts, preserved rows, rows with an identity signal and unresolved rows. Review differences instead of adjusting evidence to match advertised totals. Reconstruct citations for representative repeated identifiers, blank and malformed dates, date-formatted non-date cells, Arabic and French text, and original strengths and package strings. Preserve the October 2026 non-renewal difference of 1,490 recorded rows versus 1,491 on the masthead as an open reconciliation item. Review date and identity discrepancies before marking pending rows reviewed. Leave unverified facts pending or reject them. Migration 006 applies the same standing-authorization decision to all supported formats after row and batch review. It honors concrete asset and edition restrictions. [Schema and access model](../../database/v2_migrations/PHARMA_SCHEMA.md)

For all 22 workbooks, use the `--cohort all` plan and import after the pilot reconciliation. Availability tab relationships and historical comparisons are already present in the mapping. Workbook imports, workbooks and the approval records stay local.

## Reviewed essential-medicines tables

The Phase 2 candidates remain held for cell fidelity. After permitted visual adjudication, build a manifest using format version 1 with the existing PDF `asset_id`, exact `sha256`, a `list_key`, and reviewed `rows`. Each row specifies `physical_page`, optional `printed_page`, `table`, one-based `row`, `cells` keyed by table coordinate with `value` and `bbox`, and a `field_cells` map. A `review` object records `state: accepted`, `method: visual_cell_review`, `reviewer`, `reference` and `reviewed_on`. Use a full observation date only with reviewed document evidence. Record standing authorization on the registered asset or version, or put it under `authorization` in the digest-bound review manifest. Call `import_essential_pdf(conn, manifest, pdf_bytes, synthetic=False)` in local isolated staging with the verified existing asset. Reject OCR candidates and resolve the Arabic/French annex comparison and WHO corrigendum and footnote links before including affected facts. [PDF adapter](../../ingestion/pharma/reviewed_pdf.py) · [Phase 2 table findings](V2_PHASE_2.md)

## Prepared Phase 4A clone

The [Phase 4A pilot runbook](V2_PHASE_4A_PHARMA.md) records the prepared clone, worksheet-level date findings, October count reconciliation, SQL checks and rollback commands.
