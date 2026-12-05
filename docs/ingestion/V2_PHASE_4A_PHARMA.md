# Phase 4A local pharmaceutical pilot

The disposable PostgreSQL 17/pgvector clone `medical_rag_v2_pharma_staging` was restored from the same frozen archive used to initialize and verify V2 in Phase 0. It uses a dedicated Docker container, temporary storage, SCRAM on a separate loopback port, and private connection files. All **155,133** frozen core row fingerprints matched after applying migration 003. The pre-import reconciliation completed with zero pharma batches and zero authoritative retrieval rows. V1 and the persistent V2 database were outside the clone setup. [Clone script](phase4a/pharma_clone.sh) · [Phase 0 baseline](V2_BASELINE_RESTORE.md)

## Dates and October count

The audit records **23,673** record-like rows. Dates below are observation cutoffs read from saved masthead evidence, except where indicated. The August 2026 main cutoff is also named on the Ministry site. Exact publisher bytes, publication dates, status-effective dates and staging permission still require confirmation. [Frozen workbook audit](../../data/ingestion/v2/phase1b/pharma-workbook-inventory.jsonl) · [Ministry nomenclature index](https://www.miph.gov.dz/fr/nomenclature-nationale-des-produits-pharmaceutiques/) · [Ministry August notice](https://www.miph.gov.dz/fr/) · [Ministry publication hub](https://www.miph.gov.dz/fr/unisip-2/)

| Workbook | Exact worksheet | Audited rows | Masthead locator and cutoff |
| --- | --- | ---: | --- |
| October 2026 | `Nomenclature Octobre 2026` | 5,397 | Row 11, 31 October 2026 |
| October 2026 | `SUSPENSION TEMPORAIRE` | 87 | Row 11 names the list and gives no as-of date. Keep null. |
| October 2026 | `Non Renouvelés ` | 1,490 | Row 10, 31 October 2026 |
| October 2026 | `Retraits` | 2,679 | Row 10, 31 October 2026 |
| August 2025 non-renewal | `Non renouvelés ` | 1,515 | Row 9, 31 August 2025 |
| August 2025 withdrawal | `retrais ` | 2,681 | Row 9, 31 August 2025 |
| August 2026 | `Nomenclature Aout 2026` | 5,425 | Row 12, 31 August 2026 |
| August 2026 | `Non Renouvelés ` | 1,491 | Row 9, 31 August 2026 |
| August 2026 | `Retraits` | 2,679 | Row 9, 31 August 2026 |
| Annual 2025 | `2025` | 229 | Row 10 defines calendar-year coverage. Use explicit row event evidence and keep the sheet cutoff null. |

October non-renewal has a header at row 13 and a last nonempty row of 1503. The saved audit records 1,490 record-like rows, 1,490 distinct registration IDs, and zero nonempty unclassified rows after the header. That accounts for every row from 14 through 1503. The August sheet has the same last row, its header is at row 12, and its masthead and audit both give 1,491. The October masthead advertises 1,491. This establishes the discrepancy and rules out a nonempty unclassified row within the audited range. It leaves the publication cause open. An exact publisher workbook or confirmation of a corrected masthead or omitted decision is needed to close it. A later August/October identity difference supports investigation and requires the underlying decision to establish a legal status change. Keep 1,490 as the audited October expectation throughout. No real XLSX was opened for fresh structured processing or imported during Phase 4A.

## Execute in private academic staging

Run from the repository root. Reuse the prepared clone for this pilot. If it has expired, generate a fresh clone with the same script and a new state directory.

```bash
state=data/ingestion/v2/phase4a/pharma-clone
# For a fresh clone use a new path and then run:
# docs/ingestion/phase4a/pharma_clone.sh "$state"
for variable in ${!PG@}; do unset "$variable"; done
source "$state/connection.env"

.venv/bin/python -m ingestion.pharma plan --cohort pilot
.venv/bin/python -m ingestion.pharma plan --cohort pilot --approval-template > "$state/pilot-approval.template.json"
```

The standing declaration covers local staging of the five mapped workbooks. To add verified sheet cutoffs, save an optional `pilot-approval.json` in the private state directory and pass it with `--approval`. Use exact sheet names, including trailing spaces, and retain the date evidence. [Phase 3 approval format](V2_PHARMA_INGESTION.md)

For the default standing-authorization run, substitute the actual local collection root and run:

```bash
raw_root='/absolute/path/to/cleared/root/containing/algeria'
set -o pipefail
.venv/bin/python -m ingestion.pharma import --cohort pilot \
  --raw-root "$raw_root" | tee "$state/import.jsonl"
psql -X -v ON_ERROR_STOP=1 -v cluster_id="$MEDQUERY_PHARMA_STAGING_CLUSTER_ID" \
  -f docs/ingestion/phase4a/pharma_reconcile.sql > "$state/reconcile-after.txt"
psql -X -q -f database/v2_baseline_fingerprints.sql > "$state/post-import-fingerprints.csv"
.venv/bin/python docs/ingestion/phase4a/compare_baseline.py \
  "$state/baseline.csv" "$state/post-import-fingerprints.csv"
```

The default loader commits resumable 500-row batches. Repeat the identical command to resume after failure. Once complete, repeat the import before reviewing or changing any rows. Re-run the reconciliation SQL to `reconcile-replay.txt` and compare it byte-for-byte with `reconcile-after.txt`. Compare the initial and replayed import JSONL and confirm stable batch IDs, worksheet counts, statuses and citation rows. A fresh import may use `--atomic-workbook` for one transaction per workbook. Completed earlier workbooks still persist in that mode.

## Acceptance and rollback

- Require 5 complete batches, 10 complete sheets and matching per-sheet counts from the table above, with any independently confirmed revisions documented against their exact bytes and mapping. Review pending observations with textual and cell evidence. Count reviewed/accepted, rejected and unresolved/ambiguous separately. Keep ambiguous rows and original locators for research reconciliation. Keep access closed throughout the pilot.
- Confirm repeated registration numbers across distinct presentations, incomplete identifiers, and candidates with multiple dated or undated statuses. Review source-level versus row-event dates, independently dated adverse lists, and annual registration events. Leave unsupported status transitions unresolved.
- Open each sampled cell on the exact cleared workbook. Compare exact sheet, coordinate, raw text or serialized numeric/date value, original unit, number format and cached formula evidence. Follow the SQL identity/status outputs to take extra samples of historical overlaps and the October discrepancy. Require zero invalid cell references. Verify an unchanged core baseline and zero visible authoritative retrieval.
- For complete rollback, remove the dedicated container after verifying its recorded ID and purpose label. Its temporary database, observations and checkpoints will be discarded. Keep any private audit files according to the recorded scope. Recreate the clone in a new state directory and compare all frozen fingerprints for a clean retry. A failed atomic workbook can be rerun on the same clone. Prefer a fresh clone for a clean rollback of a partially committed pilot.

```bash
container=$(cat "$state/container-id")
test "$(docker inspect --format '{{index .Config.Labels "medquery.purpose"}}' "$container")" \
  = phase4a-pharma-disposable && docker rm -f "$container"
```

The rollback command is for use after the later authorized pilot. The prepared clone is available now and has no real workbook observations. Keep its `pgpass`, dump and audit files local.
