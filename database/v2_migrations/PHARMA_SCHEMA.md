# MedQuery V2 pharmaceutical schema

Migration 004 recognizes recorded standing authorization for reviewed workbook evidence in internal research retrieval. It preserves concrete asset and version restrictions, the legacy permission path, and batch and row review.

Migration [003_pharma.sql](003_pharma.sql) appends version 3 to the core migration ledger. It runs on PostgreSQL 17 with the existing V2 core and publication migrations. The Phase 3 migration accepts only the disposable test and pharmaceutical staging database names.

| Relation | Grain and purpose |
| --- | --- |
| `medical_rag.sources`, `documents`, `document_versions`, `document_assets` | Issuer, publication series, edition and exact file. Assets retain SHA-256, path, byte count, media type and permission status. Workbook editions in a series share a document. The reviewed PDF adapter references an existing exact asset. |
| `pharma.import_batches` | Asset and versioned import-plan digest. Records source kind, synthetic flag, the complete mapping and authorization reference, completion time and batch review. At most one batch per asset can be approved. |
| `pharma.source_sections` | An exact workbook tab or a reviewed PDF table on one physical page. Holds sheet role, exact name, header position, masthead cells, optional observation date and its evidence, and the last committed row. |
| `pharma.medicine_concepts` | An issuer-scoped observed DCI/INN name key used for navigation. Spelling, translations and changes in composition require evidence for any future curated equivalence. |
| `pharma.observations` | One row at one original locator. Includes DCI and code, brand and mapped aliases, registration number and holder, form, original strength, safely parsed magnitude and unit where available, packaging, independent date fields, status evidence and review diagnostics. The same source assertion can appear on multiple rows, tables or editions. |
| `pharma.research_evidence` | Restricted view over completed, approved batches. Exposes reviewed rows and explicitly unresolved evidence. Pending and rejected rows are filtered. Migrations 006 and 008 authorize reviewed evidence using the shared academic policy across formats (`medical_rag.academic_pair_unblocked`), preserving authorization precedence and concrete restrictions while distinguishing `synthetic` test batches from real pharmaceutical assets. Documented restrictions on the core edition or asset still apply. |

Presentations are represented by observed form, strength, package, brand and DCI fields. A nullable product key groups complete normalized tuples within an issuer, and a nullable registration candidate key adds the registration number. These are comparison keys and can appear on many observations. Registration identifiers, DCI codes and brand names also repeat across different candidate presentations. Incomplete records keep their raw cells and can be searched by their available fields. Availability tabs can corroborate a complete product tuple with separate locators. A code-only match remains an association for review.

Registration, availability and essential list membership occupy separate database fields, with at most one of those assertions on a row. Latest dated evidence can disagree across lists and editions. Registration observations carry observation date, initial and final registration dates, explicit event date and original status text independently. Annual activity corroborates registration history. It does not assert snapshot status. Reimbursement, patient dosing and treatment recommendations have no derivation or serving path here. The source labels `LISTE`, `P1`, `P2`, `TYPE` and unmapped status values remain available as raw cells.

## Citation reconstruction

Read `source_asset`, `source_sha256`, `edition_label`, `observation_date`, `source_section` and `source_row`. Look up the requested field in `field_cells`, then resolve the coordinate in `cells`. The database checks those references. The cell contains its decoded value and type, Excel storage type, serialized value where present, number format and formula metadata. For a typed Excel date, the numerical serial remains alongside the decoded date. A formula remains evidence with its original expression and cached serialized value. The importer does not evaluate it. Reviewers can find sheet-derived observations and dates in the stored role, original header and masthead cells, and the referenced date evidence. Unverified observation dates remain null.

A reviewed PDF row provides `physical_page`, optional `printed_page`, table and row labels, cell coordinates, original transcription and bounding boxes in display-page points from the top-left. A per-row adjudication reference accompanies each PDF assertion. The adapter checks source SHA-256, byte size, physical page and box bounds. It requires explicit visual cell review before accepting a row.

## Research access

The migration creates the `pharma_research` group as `NOLOGIN`. The group can read the permission-filtered evidence view. PostgreSQL denies it access to the underlying pharma tables and write operations. The migration assigns it to no login and does not alter application retrieval views. Research functions in [retrieval.py](../../ingestion/pharma/retrieval.py) use bound parameters with an explicitly selected database connection.

- `search` uses exact normalized DCI, brand or explicit alias, registration number, form and strength. Filters can be combined, with a cursor and a limit up to 500.
- `registration_evidence(..., adverse_only=True)` exposes withdrawal, suspension and non-renewal evidence, including an unresolved raw-versus-sheet dispute.
- `registration_as_of` returns the latest dated assertions per candidate within each document series, plus the usable history and undated assertions. A missing date or unresolved presentation can give an unknown result. Multiple incompatible latest assertions for the same candidate give a conflicting result. Different candidate presentations under a single number remain visible individually.
- `compare_editions` groups evidence by explicit version IDs and includes a slot for each requested edition, even when it has no matching row. Absence can reflect coverage and is not an assertion about legal registration status.

Reviewed rows require a `review_evidence` object. Batch approval requires a completed import, reviewer, timestamp and note. Unresolved rows expose uncertainty for research review. Retiring a batch by setting its review state to `rejected` removes its evidence from the view while preserving the original staged rows. [Migration](003_pharma.sql)
