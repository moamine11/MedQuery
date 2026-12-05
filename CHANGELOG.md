# Changelog

## 2026-12-04

- Resolved all four second-audit defects and adapter/schema gaps across `ingestion/academic_policy.py`, `ingestion/extraction/selection.py`, `ingestion/storage.py`, `ingestion/transfer.py`, `ingestion/hpc_v2.py`, `ingestion/adapters.py`, `ingestion/treatment_protocols.py`, `docs/ingestion/metadata.schema.json`, and `docs/ingestion/revise_v2_academic.py`.
- Enforced positive `ProcessingDecision.eligible` (authorization basis + zero blockers/holds) across Python boundaries and forward PostgreSQL migrations `007_academic_authorization_contract.sql` and `008_pharma_authorization_contract.sql`, achieving full Python/SQL semantic parity on absent, JSON `null`, malformed, out-of-scope, denied, batch-fallback, and restricted states.
- Replaced permissive fallback in `classify_legacy_reason()` and `build_selection_manifest()` so non-licensing exclusions (`unrelated_textbook`, `administration_publicity_methodology`, `corrupt_pdf`, `duplicate_new_bytes`, `not_in_reviewed_clinical_delta`) and unrecognized reasons never promote to `eligible_assets`.
- Fixed `docs/ingestion/revise_v2_academic.py` to handle null/missing `processing_restrictions`, derive deterministic `scientific_readiness()` from explicit or equivalent inventory fields, emit structured exclusion categories/codes, and write derived revision `data/ingestion/v2/academic-policy-2026-12-04-audit2` (preserving frozen artifacts).
- Individually reassessed all 97 previously restricted PDFs (retaining 92 concrete restrictions; reclassifying 3 MSF, RCUK Anaphylaxis, and HCSP Oct 2026 travel guidance from `concrete_processing_restriction` to `scientific_or_technical_review`), while keeping all 40 verified selected PDFs (3,064 pages).
- Added comprehensive regression, 2,700-case parameterized Python/SQL matrix, 21-wording metamorphic invariance, upgrade-path (`004` and `005/006 -> 007/008`), and disposable mutation test coverage in `tests/test_academic_audit_regressions.py` and `tests/run_isolated.sh`.

## 2026-12-03

- Adopted standing authorization for internal academic use of designated project assets, with separate license provenance and operation-specific restrictions.
- Updated PDF intake, selection validation, HPC fallback and pharmaceutical staging. Preserved clinical publication, transfer and external-use controls.
- Reassessed historical V1 and V2 decisions and recorded the updated local selection in a separate revision.
