# Authoritative Academic Eligibility Specification (Contract v3)

This document defines the **implementation-independent behavioral contract** for internal non-commercial academic asset eligibility in MedQuery. Both Python (`ingestion/academic_policy.py`) and PostgreSQL (`database/migrations/009_academic_policy_contract_v3.sql`, `database/v2_migrations/010_pharma_policy_contract_v3.sql`) must independently satisfy every invariant and outcome rule defined here.

---

## 1. Authoritative Invariant

> **An otherwise eligible asset covered by valid authorization for internal non-commercial academic processing must not be excluded solely because of unknown licensing, missing explicit open licensing, generic copyright notices, legacy publisher licensing labels, or unestablished public redistribution rights.**

This invariant holds identically regardless of whether the applicable authorization is recorded at:

1. **Asset level** (`asset.academic_authorization`)
2. **Record / version level** (`record.academic_authorization` / `version.academic_authorization`)
3. **Batch / plan / manifest level** (`batch_authorization` / `mapping.authorization`)
4. **Multiple compatible levels** simultaneously

**Location invariance:** Moving an equivalent, in-scope positive authorization across asset, record/version, or batch levels must never change the eligibility outcome when no level carries an explicit denial, scope conflict, or malformed declaration.

---

## 2. Seven Orthogonal Policy Concepts

Implementations and schemas must keep these seven concepts distinct and never conflate one with another:

| # | Concept | Canonical Representation | Effect on Internal Academic Processing |
| :--- | :--- | :--- | :--- |
| 1 | **Established authorization basis** | `academic_authorization` (`PROJECT_OWNER_DECLARATION`, `SUPERVISOR_AUTHORIZATION`), batch `authority_reference`, verified publisher `allowed` on both asset & version, or evidenced `academic_review: approved_for_academic_work` | Required positive basis (`authorized = true`) for `eligible`. Absent and `null` are identical and fall through across levels. |
| 2 | **Intended processing scope** | `usage_scope = INTERNAL_NON_COMMERCIAL_ACADEMIC_RESEARCH` | Must match internal non-commercial academic research. Out-of-scope declarations block (`blocked`). Does not grant commercial, external API, or deployment permissions. |
| 3 | **Descriptive publisher licensing information** | `reuse.use_status` (`unknown`, `restricted`, `prohibited`, `allowed`), `reuse.license_code`, `reuse.license_note`, `reuse.publisher_license_status` | Provenance only when Concept 1 is established via owner/supervisor/batch/review authorization. Never overrides valid authorization at any level. |
| 4 | **Concrete operation-specific restrictions** | Structured `processing_restrictions[]` with category, verbatim quote, exact source locator, provenance, affected asset, affected operations, scope applicability (`confirmed` \| `unresolved` \| `not_applicable`), and `review_status` (`verified` \| `unverified` \| `disputed`) | Blocks (`blocked`) **only** when `applicability = confirmed` and `review_status = verified` for a substantive processing restriction category. Unverified or scope-ambiguous clauses route to `review_required`. Generic copyright/redistribution categories (`descriptive`) never block internal academic processing. |
| 5 | **Scientific and technical readiness** | Independent blocker codes (`corrupt_pdf`, `encrypted_pdf`, `historical_edition`, `source_or_edition_unverified`, `unrelated_textbook`, `duplicate_sha256`, `clinical_safety`, `clinical_currency`, `confidentiality`, `technical_integrity`, `relevance`, `access_control`) and scientific review ledger | Completely independent of licensing provenance and standing authorization. Always preserved unless explicitly resolved with asset-specific evidence in the review ledger. |
| 6 | **Clinical publication readiness** | `clinical_reviews` table approval + `publish_extraction()` + `retrievable_chunks` view | Separately governed. Internal academic eligibility (`research_retrieve`, `pharma.research_evidence`) never publishes content to clinical views (`retrievable_chunks`). |
| 7 | **Public redistribution & commercial rights** | `academic_authorization.public_redistribution_rights`, `academic_authorization.commercial_use`, `reuse.public_redistribution_status`, `reuse.commercial_reuse_status`, `reuse.external_embedding_status` | Separately governed. `NOT_ESTABLISHED` / `prohibited` / `restricted` redistribution or commercial status does not restrict private internal university processing. |

---

## 3. Canonical Decision Outcomes

Every evaluation yields one of three mutually exclusive outcomes, paired with structured reason codes (`hold_reasons` / `blockers` / `reconciliation`):

1. **`eligible`** (`eligible = true`):
   - An in-scope positive authorization basis is established at asset, version/record, or batch level (or verified publisher `allowed` on both asset and version, or evidenced `academic_review` approval), **AND**
   - Zero levels carry an explicit denial, out-of-scope declaration, malformed authorization object, or declined academic review, **AND**
   - Zero nodes carry a confirmed blocker, unresolved scope-review restriction, invalid/unmaterialized restriction record, independent technical/scientific/clinical blocker, or unreconciled hold/exclusion.
2. **`review_required`** (`eligible = false`):
   - No confirmed permanent block applies, **AND** at least one item requires human review or structured reconciliation:
     - `authorization_review_required` / `unauthorized_legacy_permission_label` (no positive authorization basis established, e.g., external unsolicited asset).
     - `authorization_malformed` (malformed authorization structure).
     - `restriction_applicability_review` (documented publisher/PDF clause whose applicability to internal non-commercial academic research is `unresolved` or `unverified`).
     - `restriction_needs_reconciliation` (malformed, unsupported, 4-field legacy relabeled, or contradictory restriction object).
     - `restriction_materialization_required` (`adapter_context.original_csv_row` present without materialized `processing_restrictions`).
     - `restriction_code_without_evidence` (`concrete_processing_restriction` exclusion code without a confirmed restriction evidence object).
     - `legacy_exclusion_needs_reconciliation` (unrecognized legacy code or free-text exclusion prose lacking an explicit structured `licensing_provenance` category).
     - `intake_hold_needs_reconciliation` / `intake_review_hold` (unresolved metadata hold, including clinical safety holds such as `"Suspected clinical dosing error"`).
3. **`blocked`** (`eligible = false`):
   - At least one confirmed blocker applies:
     - `authorization_denied` (explicit `academic_processing_allowed: false`, denied `authorization_status`, or `academic_review.status == "declined"` at any level).
     - `authorization_out_of_scope` (`usage_scope != INTERNAL_NON_COMMERCIAL_ACADEMIC_RESEARCH` or `OUT_OF_SCOPE` at any level).
     - `permission_restricted_or_prohibited` (confirmed, verified concrete processing restriction on an internal operation).
     - Established independent blockers (`clinical_safety`, `clinical_currency`, `confidentiality`, `technical_integrity`, `relevance`, `access_control`, `corrupt_pdf`, `unrelated_textbook`, `duplicate_sha256`, etc.).

Downstream selection, manifest generation, transfer, staging, import, and internal research retrieval gates admit **only** `outcome == "eligible"` (`eligible == true`).

---

## 4. Mandatory Behavioral Rules

1. **Unknown licensing + applicable authorization -> `eligible`** (when no independent or concrete restriction applies).
2. **Generic copyright (`"© All rights reserved"`, `"DO NOT COPY OR DISTRIBUTE"`, missing CC license) + applicable authorization -> `eligible`** regardless of whether recorded in `reuse`, `license_note`, or descriptive restriction provenance.
3. **Legacy `reuse.use_status` (`restricted` or `prohibited`) + applicable authorization at asset, version, OR batch level -> `eligible`** (`legacy_permission_label_retained_as_provenance` advisory).
4. **Absent and `null` authorization fall through** identically across `asset -> version/record -> batch`.
5. **Non-override of vetoes:** An explicit denial, out-of-scope token, malformed authorization, declined review, or confirmed/unresolved restriction at any level is never overridden by positive authorization at another level.
6. **Structured restriction evidence:** A `concrete_processing_restriction` requires `category`, `evidence.{quote, source_locator, provenance}`, `affected_asset`, non-empty `affected_operations`, `applicability`, and `review_status`. Categories in `{generic_copyright, missing_license, redistribution_restriction, commercial_use_restriction, non_derivatives_sharing_condition, attribution_requirement, personal_use_download_terms}` are descriptive (`not_applicable`); marking them `applicability: confirmed` is contradictory (`invalid` -> `review_required`).
7. **No prose-substring promotion:** Free-text legacy or new exclusion prose is never classified as licensing-only via keyword/substring matching (`"rights"`, `"license"`, `"permission"`, `"reuse"`). Only exact structured licensing codes (`LEGACY_LICENSING_CODES`) or records explicitly tagged with structured category `licensing_provenance` resolve under standing authorization; all other prose routes to reconciliation.
8. **Provenance-bounded authorization:** Standing owner/supervisor declarations attach only to assets with documented owner-supplied, owner-designated, or supervisor-supplied provenance—never unconditionally to external unsolicited inputs, and never restricted to hardcoded historical filename lists.

---

## 5. Independent Verification Oracle

The machine-readable decision table in [`tests/policy_contract/decision_table.json`](../tests/policy_contract/decision_table.json) and contract runner [`tests/test_policy_contract.py`](../tests/test_policy_contract.py) encode these rules declaratively without calling or copying `ingestion/academic_policy.py` or SQL functions, verifying both Python and PostgreSQL independently across named scenarios and the full multi-thousand-case Cartesian factor space.
