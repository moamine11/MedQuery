"""Standing authorization and validation for private academic processing."""

from dataclasses import dataclass
from datetime import date
import re

OWNER_DECLARATION = {
    "authorization_status": "USER_AUTHORIZED",
    "authorization_basis": "PROJECT_OWNER_DECLARATION",
    "usage_scope": "INTERNAL_NON_COMMERCIAL_ACADEMIC_RESEARCH",
    "academic_processing_allowed": True,
    "license_status": "UNVERIFIED",
    "public_redistribution_rights": "NOT_ESTABLISHED",
    "commercial_use": "NOT_IN_SCOPE",
}

AUTHORIZATION_BASES = ("PROJECT_OWNER_DECLARATION", "SUPERVISOR_AUTHORIZATION")
DENIED_AUTHORIZATION_STATUSES = {
    "DENIED", "USER_DENIED", "REVOKED", "PROHIBITED", "RESTRICTED", "NOT_AUTHORIZED", "UNAUTHORIZED",
}
BLOCKING_CODES = {
    "access_control", "clinical_safety", "clinical_currency", "confidentiality",
    "concrete_processing_restriction", "relevance", "scientific_reliability", "technical_integrity",
}
LEGACY_DENIED = {"restricted", "prohibited"}

LEGACY_LICENSING_CODES = {
    "authorization_unverified",
    "license_unverified",
    "licensing_provenance",
    "local_rights_unresolved",
    "metadata_only_pending_license",
    "no_explicit_license",
    "permission_required",
    "permission_scope_pending",
    "rights_restricted",
    "rights_unresolved",
    "unknown_license",
}

# Known non-licensing independent machine codes emitted by inventory/plan builders.
LEGACY_INDEPENDENT_CODES = {
    "administration_publicity_methodology",
    "archive_only",
    "authorization_review_required",
    "clinical_draft_or_proposal",
    "clinical_support_or_annex",
    "collection_audit",
    "collection_manifest",
    "companion_or_overlapping_evidence",
    "companion_reference",
    "corrupt_pdf",
    "draft_or_tracked_changes",
    "duplicate",
    "duplicate_circumvents_hold",
    "duplicate_new_bytes",
    "duplicate_sha256",
    "edition_reconciliation_pending",
    "educational_tier_excluded_from_v1",
    "encrypted_pdf",
    "excluded",
    "historical_edition",
    "identity_review_pending",
    "invalid_pdf_signature",
    "invalid_record",
    "invalid_replaced",
    "missing_from_validated_inventory",
    "not_in_reviewed_clinical_delta",
    "outside_clinical_delta_scope",
    "outside_medical_scope",
    "outside_pilot_sample",
    "oversized_alternate_rendition_prefer_searchable_copy",
    "oversized_150mib_vector_outlined_alternate_of_9_73mib_maternity",
    "patient_or_education",
    "primary_asset_excluded",
    "regulatory_policy_or_cnas_context",
    "replacement_required",
    "scientific_or_technical_review",
    "source_or_edition_unverified",
    "structure_warning_requires_review",
    "summary_of_baseline",
    "superseded_current_lane",
    "tracked_changes",
    "unclassified",
    "unrelated_textbook",
    "unresolved_classification",
    "unresolved_identity",
    "unresolved_issuer_or_society_classification",
    "unresolved_or_held_in_plan",
    "v1_inventory_or_raw_exact_bytes",
    "v1_selected_exact_bytes",
    *BLOCKING_CODES,
}

_MACHINE_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")


def is_authority_reference_authorization(value):
    if not isinstance(value, dict):
        return False
    if any(k in value for k in (
        "authorization_status", "authorization_basis", "usage_scope", "academic_processing_allowed"
    )):
        return False
    ref = value.get("authority_reference")
    scope = value.get("scope_reference")
    approved_on = value.get("approved_on")
    if not (isinstance(ref, str) and ref.strip() and isinstance(scope, str) and scope.strip()):
        return False
    if not (isinstance(approved_on, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", approved_on)):
        return False
    try:
        date.fromisoformat(approved_on)
    except ValueError:
        return False
    return True


def authorization_state(value, *, allow_reference=False):
    """Classify an authorization object as absent, authorized, authorized_reference, denied, out_of_scope, or malformed."""
    if value is None:
        return "absent"
    if not isinstance(value, dict):
        return "malformed"
    allowed_flag = value.get("academic_processing_allowed")
    status = value.get("authorization_status")
    if allowed_flag is False or (isinstance(status, str) and status in DENIED_AUTHORIZATION_STATUSES):
        return "denied"
    if (
        status == OWNER_DECLARATION["authorization_status"]
        and value.get("authorization_basis") in AUTHORIZATION_BASES
        and value.get("usage_scope") == OWNER_DECLARATION["usage_scope"]
        and allowed_flag is True
    ):
        return "authorized"
    if allow_reference and is_authority_reference_authorization(value):
        return "authorized_reference"
    if ("usage_scope" in value and value.get("usage_scope") != OWNER_DECLARATION["usage_scope"]) or status == "OUT_OF_SCOPE":
        return "out_of_scope"
    return "malformed"


def confirmed_authorization(value):
    return authorization_state(value) == "authorized"


def asset_authorization(record, asset, batch_authorization=None):
    """Resolve the first non-null authorization across asset -> record/version -> batch."""
    for candidate in (
        asset.get("academic_authorization") if isinstance(asset, dict) else None,
        record.get("academic_authorization") if isinstance(record, dict) else None,
        batch_authorization,
    ):
        if candidate is not None:
            return candidate
    return None


USAGE_SCOPE = OWNER_DECLARATION["usage_scope"]

# --- Structured restriction evidence model (policy contract v3) -------------------------------
# A concrete processing restriction is only *confirmed* when it carries verified, operation-specific
# evidence whose applicability to internal academic processing has been adjudicated.  Everything else
# is either descriptive provenance or an explicit reconciliation item.  No keyword matching is used.
PROCESSING_OPERATIONS = frozenset({
    "all_internal_processing", "inspection", "extraction", "ocr", "normalization", "segmentation",
    "indexing", "embedding", "internal_rag", "training", "evaluation",
})
# Categories that describe publisher licensing or public/commercial reuse.  They never become
# prohibitions on internal academic processing by themselves.
NON_PROCESSING_RESTRICTION_CATEGORIES = frozenset({
    "generic_copyright", "missing_license", "redistribution_restriction", "commercial_use_restriction",
    "non_derivatives_sharing_condition", "attribution_requirement", "personal_use_download_terms",
})
RESTRICTION_APPLICABILITY = frozenset({"confirmed", "unresolved", "not_applicable"})
RESTRICTION_REVIEW_STATUSES = frozenset({"verified", "unverified", "disputed"})

# Decision reasons that require review/reconciliation rather than constituting a confirmed block.
REVIEW_REASONS = frozenset({
    "authorization_review_required",
    "authorization_malformed",
    "unauthorized_legacy_permission_label",
    "restriction_needs_reconciliation",
    "restriction_applicability_review",
    "restriction_materialization_required",
    "restriction_code_without_evidence",
    "legacy_exclusion_needs_reconciliation",
    "intake_hold_needs_reconciliation",
    "intake_review_hold",
})

OUTCOME_ELIGIBLE = "eligible"
OUTCOME_REVIEW = "review_required"
OUTCOME_BLOCKED = "blocked"


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def restriction_state(item):
    """Return (state, reason) for one restriction object.

    state is one of ``confirmed`` (blocks), ``unresolved`` (scope-specific review), ``descriptive``
    (provenance only, never blocks) or ``invalid`` (malformed/unsupported/contradictory -> reconciliation).
    """
    if not isinstance(item, dict):
        return "invalid", "restriction_not_object"
    code = item.get("code")
    if not (isinstance(code, str) and code in BLOCKING_CODES):
        return "invalid", "unsupported_restriction_code"
    if item.get("scope") != USAGE_SCOPE:
        return "invalid", "restriction_scope_mismatch"
    if not (_text(item.get("basis")) and _text(item.get("locator"))):
        return "invalid", "restriction_basis_or_locator_missing"
    review_status = item.get("review_status")
    if code != "concrete_processing_restriction":
        # Independent scientific, technical, clinical, privacy and access blockers stay effective
        # when documented; reviewer disputes route them to review instead of silently dropping them.
        if review_status is not None and review_status not in RESTRICTION_REVIEW_STATUSES:
            return "invalid", "restriction_review_status_invalid"
        if review_status in {"unverified", "disputed"}:
            return "unresolved", "independent_restriction_unverified"
        return "confirmed", code
    category = item.get("category")
    if not _text(category):
        return "invalid", "restriction_category_missing"
    evidence = item.get("evidence")
    if not (isinstance(evidence, dict) and _text(evidence.get("quote"))
            and _text(evidence.get("source_locator")) and _text(evidence.get("provenance"))):
        return "invalid", "restriction_evidence_missing"
    if not _text(item.get("affected_asset")):
        return "invalid", "restriction_affected_asset_missing"
    operations = item.get("affected_operations")
    if not (isinstance(operations, list) and operations
            and all(isinstance(op, str) and op in PROCESSING_OPERATIONS for op in operations)):
        return "invalid", "restriction_operations_invalid"
    applicability = item.get("applicability")
    if applicability not in RESTRICTION_APPLICABILITY:
        return "invalid", "restriction_applicability_invalid"
    if review_status not in RESTRICTION_REVIEW_STATUSES:
        return "invalid", "restriction_review_status_invalid"
    if category in NON_PROCESSING_RESTRICTION_CATEGORIES:
        if applicability == "confirmed":
            return "invalid", "restriction_category_contradicts_applicability"
        return "descriptive", "non_processing_restriction_category"
    if applicability == "not_applicable":
        return "descriptive", "restriction_not_applicable_to_scope"
    if applicability == "confirmed" and review_status == "verified":
        return "confirmed", code
    return "unresolved", "restriction_applicability_unresolved"


def valid_restriction(item):
    """True only for a confirmed (blocking) restriction under the evidence model."""
    return restriction_state(item)[0] == "confirmed"


def documented_restriction(code, basis, locator, **evidence_fields):
    """Build a restriction object.  Concrete restrictions need the structured evidence fields."""
    item = {"code": code, "scope": USAGE_SCOPE, "basis": basis, "locator": locator}
    item.update({k: v for k, v in evidence_fields.items() if v is not None})
    return item


def evidenced_restriction(*, category, basis, quote, source_locator, provenance, affected_asset,
                          affected_operations, applicability, review_status, code="concrete_processing_restriction",
                          adjudication=None):
    """Structured concrete restriction with verifiable evidence."""
    return documented_restriction(
        code, basis, source_locator, category=category,
        evidence={"quote": quote, "source_locator": source_locator, "provenance": provenance},
        affected_asset=affected_asset, affected_operations=list(affected_operations),
        applicability=applicability, review_status=review_status, adjudication=adjudication,
    )


@dataclass(frozen=True)
class ProcessingDecision:
    authorized: bool
    blockers: tuple[str, ...]
    advisories: tuple[str, ...]
    authorization_basis: str | None = None
    authorization_state: str = "absent"
    reconciliation: tuple[dict, ...] = ()

    @property
    def eligible(self):
        return self.authorized and not self.blockers

    @property
    def outcome(self):
        if any(b not in REVIEW_REASONS for b in self.blockers):
            return OUTCOME_BLOCKED
        if self.blockers or not self.authorized:
            return OUTCOME_REVIEW
        return OUTCOME_ELIGIBLE

    @property
    def hold_reasons(self):
        if self.blockers:
            return list(self.blockers)
        if not self.authorized:
            return ["authorization_review_required"]
        return []


def _catalogue_row(node):
    if not isinstance(node, dict):
        return None
    ctx = node.get("adapter_context")
    if not isinstance(ctx, dict):
        return None
    row = ctx.get("original_csv_row")
    return row if isinstance(row, dict) else None


def materialize_restrictions(node):
    """Return the materialized restriction list for a node.

    Used at adapter/storage boundaries.  When ``processing_restrictions`` is absent, documented
    catalogue terms are converted into structured, *unverified* evidence objects so that downstream
    decisions (Python and SQL) consume the same explicit data.
    """
    if not isinstance(node, dict):
        return []
    if "processing_restrictions" in node:
        restrictions = node.get("processing_restrictions")
        if restrictions is None:
            return []
        return restrictions if isinstance(restrictions, list) else [restrictions]
    row = _catalogue_row(node)
    if row and (item := catalogue_restriction_evidence(row)):
        return [item]
    return []


# Backwards-compatible name used by storage/metadata/generators.
node_restrictions = materialize_restrictions


def node_restriction_findings(node):
    """Return [(state, reason, item)] for a node *without* inferring anything from catalogue text."""
    if not isinstance(node, dict):
        return []
    if "processing_restrictions" not in node:
        if _catalogue_row(node) is not None:
            return [("invalid", "restriction_materialization_required", None)]
        return []
    restrictions = node.get("processing_restrictions")
    if restrictions is None:
        return []
    if not isinstance(restrictions, list):
        return [("invalid", "restrictions_not_list", restrictions)]
    return [(*restriction_state(item), item) for item in restrictions]


def _valid_academic_review(node):
    if not isinstance(node, dict):
        return False
    review = node.get("academic_review")
    return (
        isinstance(review, dict)
        and review.get("status") == "approved_for_academic_work"
        and isinstance(review.get("evidence"), str)
        and bool(review["evidence"].strip())
    )


def _declined_academic_review(node):
    if not isinstance(node, dict):
        return False
    review = node.get("academic_review")
    return isinstance(review, dict) and review.get("status") == "declined"


def classify_legacy_reason(reason, *, structured_category=None, licensing_context=False):
    """Classify a legacy exclusion/hold token.

    Only exact structured machine codes can be classified.  Free text is explanatory evidence and is
    never promoted: it always routes to explicit reconciliation (``ambiguous``).
    Returns one of ``licensing_only``, ``independent``, ``restriction_claim`` or ``ambiguous``.
    """
    text = (reason or "").strip()
    folded = text.casefold()
    if not text or folded in {"unknown", "plan_ineligible"}:
        if structured_category == "licensing_provenance" or licensing_context:
            return "licensing_only", text or "licensing_provenance"
        return "ambiguous", text or "plan_ineligible"
    if not _MACHINE_CODE_RE.fullmatch(text):
        return "ambiguous", text
    if folded == "concrete_processing_restriction":
        return "restriction_claim", text
    if folded in LEGACY_LICENSING_CODES:
        return "licensing_only", text
    if (
        folded in LEGACY_INDEPENDENT_CODES
        or folded.startswith(("exact_sha256_duplicate_extracted_via_", "oversized_"))
    ):
        return "independent", text
    if structured_category == "licensing_provenance":
        return "licensing_only", text
    return "ambiguous", text


def processing_decision(
    record,
    asset,
    *,
    legacy_reason=None,
    legacy_hold=False,
    batch_authorization=None,
    batch_metadata=None,
    adapter_context=None,
):
    record = record or {}
    asset = asset or {}
    batch_meta = batch_metadata or {}

    asset_auth_state = authorization_state(asset.get("academic_authorization"))
    version_auth_state = authorization_state(record.get("academic_authorization"))
    batch_auth_state = authorization_state(batch_authorization, allow_reference=True)

    asset_status = (asset.get("reuse") or {}).get("use_status", "unknown")
    version_status = (record.get("reuse") or {}).get("use_status", "unknown")
    statuses = {asset_status, version_status}

    blockers, advisories, reconciliations = [], [], []
    confirmed_concrete = False
    for level, node in (("version", record), ("asset", asset), ("batch", batch_meta)):
        for state, reason, item in node_restriction_findings(node):
            if state == "confirmed":
                if item["code"] == "concrete_processing_restriction":
                    confirmed_concrete = True
                    blockers.append("permission_restricted_or_prohibited")
                else:
                    blockers.append(item["code"])
            elif state == "unresolved":
                blockers.append("restriction_applicability_review")
                reconciliations.append({"level": level, "classification": "restriction_unresolved",
                                        "reason": reason, "action": "review"})
            elif state == "descriptive":
                advisories.append("descriptive_restriction_retained_as_provenance")
            else:
                code = ("restriction_materialization_required"
                        if reason == "restriction_materialization_required" else "restriction_needs_reconciliation")
                blockers.append(code)
                reconciliations.append({"level": level, "classification": "restriction_invalid",
                                        "reason": reason, "action": "reconcile"})

    states = (asset_auth_state, version_auth_state, batch_auth_state)
    authorized = False
    auth_basis = None
    effective_state = "absent"

    if "denied" in states or _declined_academic_review(record) or _declined_academic_review(asset):
        effective_state = "denied"
        blockers.append("authorization_denied")
    elif "out_of_scope" in states:
        effective_state = "out_of_scope"
        blockers.append("authorization_out_of_scope")
    elif "malformed" in states:
        effective_state = "malformed"
        blockers.append("authorization_malformed")
        reconciliations.append({"classification": "authorization_malformed", "action": "reconcile"})
    elif asset_auth_state == "authorized":
        authorized, auth_basis, effective_state = True, "asset_academic_authorization", "authorized"
    elif version_auth_state == "authorized":
        authorized, auth_basis, effective_state = True, "version_academic_authorization", "authorized"
    elif batch_auth_state in ("authorized", "authorized_reference"):
        # Descriptive publisher labels never override applicable authorization, whatever its level.
        authorized, auth_basis, effective_state = True, "batch_academic_authorization", batch_auth_state
    elif asset_status == "allowed" and version_status == "allowed":
        authorized, auth_basis, effective_state = True, "publisher_reuse_allowed", "publisher_allowed"
    elif _valid_academic_review(record) or _valid_academic_review(asset):
        authorized, auth_basis, effective_state = True, "academic_review_approved", "academic_review"
    elif statuses & LEGACY_DENIED:
        blockers.append("unauthorized_legacy_permission_label")

    catalogue = _catalogue_row(asset) or (adapter_context or {}).get("original_csv_row") or {}
    licensing_context = (
        catalogue.get("rag_review_state") == "permission_required"
        or record.get("intake_review_reason") == "licensing_provenance"
        or asset.get("intake_review_reason") == "licensing_provenance"
    )
    structured_cat = record.get("exclusion_category") or record.get("intake_review_reason")

    def apply_reason(token_in, *, hold_source):
        kind, token = classify_legacy_reason(
            token_in, structured_category=structured_cat, licensing_context=licensing_context)
        if kind == "licensing_only":
            if authorized:
                advisories.append("resolved_licensing_hold")
                reconciliations.append({"original_reason": token, "classification": "licensing_only",
                                        "action": "reconciled"})
            else:
                blockers.append("authorization_review_required")
        elif kind == "independent":
            blockers.append(token)
        elif kind == "restriction_claim":
            if not confirmed_concrete:
                blockers.append("restriction_code_without_evidence")
                reconciliations.append({"original_reason": token, "classification": "restriction_claim",
                                        "action": "reconcile"})
        else:
            blockers.append("intake_hold_needs_reconciliation" if hold_source
                            else "legacy_exclusion_needs_reconciliation")
            reconciliations.append({"original_reason": token, "classification": "ambiguous",
                                    "action": "reconcile"})

    structured_codes = record.get("exclusion_codes")
    if structured_codes:
        for code in structured_codes:
            apply_reason(code, hold_source=False)
    elif legacy_reason:
        for part in legacy_reason.split("|"):
            if part.strip().casefold() == "intake_review_hold":
                if not authorized:
                    blockers.append("intake_review_hold")
                elif licensing_context:
                    advisories.append("resolved_licensing_hold")
                else:
                    blockers.append("intake_hold_needs_reconciliation")
                    reconciliations.append({"original_reason": part, "classification": "ambiguous",
                                            "action": "reconcile"})
                continue
            apply_reason(part, hold_source=False)

    metadata_hold = record.get("intake_review") == "hold" or asset.get("intake_review") == "hold"
    if metadata_hold or (legacy_hold and not legacy_reason and not structured_codes):
        if not authorized:
            blockers.append("intake_review_hold")
        else:
            hold_reasons = [n.get("intake_review_reason") for n in (record, asset)
                            if n.get("intake_review") == "hold" and _text(n.get("intake_review_reason"))]
            if hold_reasons:
                for reason in hold_reasons:
                    apply_reason(reason, hold_source=True)
            elif licensing_context:
                advisories.append("resolved_licensing_hold")
            elif not legacy_reason:
                blockers.append("intake_hold_needs_reconciliation")
                reconciliations.append({"original_reason": "", "classification": "unclassified_hold",
                                        "action": "reconcile"})

    if authorized and (statuses & LEGACY_DENIED):
        advisories.append("legacy_permission_label_retained_as_provenance")

    return ProcessingDecision(
        authorized=authorized,
        blockers=tuple(dict.fromkeys(blockers)),
        advisories=tuple(dict.fromkeys(advisories)),
        authorization_basis=auth_basis,
        authorization_state=effective_state,
        reconciliation=tuple(reconciliations),
    )


def manifest_processing_decision(item, *, batch_authorization=None):
    record = {
        "reuse": {"use_status": item.get("document_use_status", "unknown")},
        "processing_restrictions": item.get("processing_restrictions", []),
    }
    if "academic_authorization" in item:
        record["academic_authorization"] = item.get("academic_authorization")
    if item.get("exclusion_codes"):
        record["exclusion_codes"] = item.get("exclusion_codes")
    return processing_decision(
        record,
        {"reuse": {"use_status": item.get("asset_use_status", "unknown")}},
        batch_authorization=batch_authorization,
    )


def catalogue_restriction_locator(row):
    return row.get("rights_evidence_url")


# Catalogue transcriptions of publisher terms.  Each entry declares the evidence category it
# represents; the operative internal-academic applicability is left unresolved for adjudication.
_CATALOGUE_TERMS = {
    "MQ-TG-ESC-ENDOCARDITIS": ("Request software and AI licence from ESC.", "ai_tdm_reservation"),
    "MQ-TG-ESC-PAD": ("The PDF imprint and ESC policy reserve software and AI reuse.", "ai_tdm_reservation"),
    "TG-0004": ("The PDF imprint and ESC policy reserve software and AI reuse.", "ai_tdm_reservation"),
    "TG-0029": ("reserves reproduction and storage uses absent publisher authorization.", "generic_copyright"),
    "TG-0016": ("GINA prohibits distributing or posting copies without authorization and prohibits changes.",
                "redistribution_restriction"),
}


def catalogue_processing_restriction(row):
    """Return the transcribed publisher term for known collection entries (descriptive evidence)."""
    identifier = row.get("document_id", "")
    condition = row.get("ai_reuse_condition", "")
    evidence = catalogue_restriction_locator(row)
    if (identifier.startswith("MQ-TG-") and evidence == "https://www.nice.org.uk/terms-and-conditions"
            and "AI and international use require NICE approval" in condition):
        return condition
    term = _CATALOGUE_TERMS.get(identifier)
    if evidence and term and term[0] in condition:
        return condition
    return None


def catalogue_restriction_category(row):
    identifier = row.get("document_id", "")
    if identifier in _CATALOGUE_TERMS:
        return _CATALOGUE_TERMS[identifier][1]
    return "publisher_website_ai_or_international_use_terms"


def catalogue_restriction_evidence(row):
    """Structured, unverified restriction evidence derived from a frozen catalogue row."""
    detail = catalogue_processing_restriction(row)
    if not detail:
        return None
    locator = catalogue_restriction_locator(row)
    return evidenced_restriction(
        category=catalogue_restriction_category(row),
        basis=detail,
        quote=detail,
        source_locator=locator,
        provenance=f"frozen_catalogue_transcription:metadata/documents.csv#{row.get('document_id', '')}",
        affected_asset=row.get("relative_path") or row.get("document_id") or "unknown",
        affected_operations=["all_internal_processing"],
        applicability="unresolved",
        review_status="unverified",
    )
