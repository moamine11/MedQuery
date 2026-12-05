"""Produce the private MedQuery selection from frozen V1 and V2 evidence."""
import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import csv
from hashlib import file_digest, sha256
from math import ceil, floor
from pathlib import Path
import re
from shutil import copyfile

import resolve_v2_candidates as phase1
from resolve_v2_phase1b import read_json, write_csv
from ingestion.academic_policy import (
    OWNER_DECLARATION, catalogue_processing_restriction, catalogue_restriction_locator, confirmed_authorization, documented_restriction,
    node_restrictions, processing_decision, valid_restriction,
)
from ingestion.extraction.selection import rebase_selection_manifest, read_jsonl
from ingestion.hpc_v2 import approved_assets
from ingestion.metadata import text_key, validate
from ingestion.reconciliation import identity, revision, verified_ids
from ingestion.storage import _derive_identity_key, _derive_revision_key, _derive_source_key
from ingestion.transfer import _portable_uri

DATA = Path("data/ingestion")
PREVIOUS = DATA / "v2/phase1b"
FROZEN_REVISION = DATA / "v2/academic-revision"
OUTPUT = DATA / "v2/academic-policy-2026-12-03-r2"
RAW = Path("data/raw")
PHASE = "1-academic-revision"
SELECTED = "selected"
PENDING = "permission_scope_pending"
RESTRICTED = "concrete_processing_restriction"
LEGACY_PERMISSION_DISPOSITIONS = {PENDING, "metadata_only_pending_license", "permission_required"}
DECISIONS = read_json(Path(__file__).with_name("v2_academic_decisions.json"))
REASSESSMENT = DECISIONS["academic_policy_reassessment_2026_12_03"]


def historical_restriction(row):
    """Translate reviewed asset-specific evidence from the frozen input into a typed restriction."""
    rights = row.get("rights") or {}
    catalog = (row.get("source") or {}).get("catalogue") or {}
    detail = catalogue_processing_restriction(catalog)
    locator = catalogue_restriction_locator(catalog)
    line = (row.get("evidence") or {}).get("audit_csv_line")
    if line is not None and line in {256, 258, 260, 262, 264, 266, 268, 270, 317, 318}:
        detail = rights.get("basis")
        locator = next(iter(rights.get("evidence_urls", [])), None)
    if exact := REASSESSMENT["exact_imprint_restrictions"].get(str(line)):
        detail, locator = exact, f"{row['path']}#copyright-imprint"
    if detail and locator:
        return documented_restriction("concrete_processing_restriction", detail, locator)
    return None


def scientific_readiness(row):
    """Evaluate scientific and technical readiness from explicit review or equivalent existing inventory fields."""
    if row.get("scientific_review") is not None:
        val = str(row["scientific_review"]).strip().casefold()
        if val == "accepted":
            return "accepted", "explicit_scientific_review", ["scientific_review"]
        if val in {"rejected", "declined"}:
            return "rejected", "explicit_scientific_review", ["scientific_review"]
        return "pending", "explicit_scientific_review", ["scientific_review"]

    academic_review = row.get("academic_review")
    if isinstance(academic_review, dict) and academic_review.get("status"):
        st = academic_review["status"]
        if st == "approved_for_academic_work":
            return "accepted", "explicit_academic_review", ["academic_review"]
        if st == "declined":
            return "rejected", "explicit_academic_review", ["academic_review"]
        return "pending", "explicit_academic_review", ["academic_review"]

    if row.get("clinical_review") in {"rejected", "revoked"}:
        return "rejected", "explicit_clinical_review", ["clinical_review"]

    if (
        row.get("content_type") in {
            "unrelated_textbook", "administration_publicity_methodology", "collection_audit",
            "collection_manifest", "patient_or_education", "regulatory_policy_or_cnas_context",
        }
        or row.get("technical_state") in {"corrupt", "invalid_pdf_signature"}
        or row.get("disposition") in {"excluded", "invalid_replaced"}
    ):
        fields = [k for k in ("content_type", "technical_state", "disposition") if row.get(k)]
        return "rejected", "existing_exclusion_evidence", fields

    source = row.get("source") or {}
    catalogue = source.get("catalogue") or {}
    currency_note = str(catalogue.get("currency_status") or "").casefold()
    open_currency_check = "cross-check" in currency_note or "verify" in currency_note
    legacy_reasons = row.get("prior_reasons") or row.get("v1_exclusion_reasons") or []
    unresolved = processing_decision(row, {}, legacy_reason="|".join(legacy_reasons) if legacy_reasons else None)

    evidence_fields = []
    ev_level = source.get("evidence_level")
    if ev_level in {
        "official_record_matches", "official_asset_hash_matches",
        "publisher_or_nlm_version_of_record", "licensed_publisher_rendition_from_society_copy",
    }:
        evidence_fields.append("source.evidence_level")
    if (
        row.get("title_state") in {"reviewed", "publisher_version_of_record"}
        and row.get("language_state") in {"reviewed", "verified_on_document", "publisher_record"}
    ):
        evidence_fields.append("title_state+language_state")
    if row.get("prior_phase1b") == "eligible_pdf_delta" or row.get("prior_phase1") == "eligible_pdf_delta":
        evidence_fields.append("prior_phase1b")
    if (
        row.get("cohort") == "v1_inventory"
        and row.get("validation_state") == "valid"
        and row.get("phase2_classification") in {
            "official_algerian_clinical_candidate", "international_clinical_candidate", "contextual",
        }
    ):
        evidence_fields.append("validation_state+phase2_classification")

    if (
        unresolved.blockers
        or open_currency_check
        or row.get("disposition") in {
            "identity_review_pending", "edition_reconciliation_pending",
            "scientific_or_technical_review", "replacement_required",
        }
    ):
        return "pending", "pending_scientific_or_technical_verification", evidence_fields

    has_required_fields = bool(
        row.get("corpus_lane")
        and source.get("issuer")
        and all(row.get(field) for field in ("path", "language", "bytes", "physical_pages", "sha256"))
        and row.get("language") != "und"
    )
    tech_ok = row.get("technical_state") in {"readable", "readable_warning", "validated_v1_inventory", "ok"}
    if evidence_fields and has_required_fields and tech_ok:
        return "accepted", "derived_from_existing_inventory_evidence", evidence_fields
    if row.get("title_state") == "acquisition_label" or ev_level == "local_audit":
        return "pending", "unverified_acquisition_metadata", []
    return "missing", "missing_scientific_review_evidence", []


def apply_academic_policy(row, *, designated_local=False, frozen_evidence=False):
    previous = row["disposition"]
    row["previous_academic_disposition"] = previous
    row["previous_academic_decision"] = row.get("decision", "")
    if designated_local and not row.get("catalog_only"):
        row.setdefault("academic_authorization", dict(OWNER_DECLARATION))
    if not confirmed_authorization(row.get("academic_authorization")) or row.get("catalog_only"):
        return
    row["processing_scope"] = "authorized_private_local_academic"
    if previous not in LEGACY_PERMISSION_DISPOSITIONS:
        return

    line = (row.get("evidence") or {}).get("audit_csv_line") if frozen_evidence else None
    if frozen_evidence and (restriction := historical_restriction(row)):
        existing = row.get("processing_restrictions")
        if not isinstance(existing, list):
            existing = []
            row["processing_restrictions"] = existing
        if restriction not in existing:
            existing.append(restriction)

    effective_restrictions = node_restrictions(row)
    decision = processing_decision(row, {})
    if decision.blockers:
        valid_bases = [item["basis"] for item in effective_restrictions if valid_restriction(item)]
        if valid_bases and not row.get("processing_restrictions"):
            row["processing_restrictions"] = [item for item in effective_restrictions if valid_restriction(item)]
        row["disposition"] = RESTRICTED
        row["decision"] = valid_bases[0] if valid_bases else "|".join(decision.blockers)
        return
    if review := REASSESSMENT["non_permission_review"].get(str(line)):
        row["disposition"], row["corpus_lane"], row["decision"] = review
        return
    restored = None
    if frozen_evidence:
        restored = (REASSESSMENT["new_pdf_restorations"].get(str(line))
                    or REASSESSMENT["legacy_pdf_restorations"].get(row.get("prior_record_id")))
    if restored:
        row["disposition"] = SELECTED
        row["corpus_lane"], row["decision"] = restored
        row["scientific_review_status"] = "accepted"
        row["scientific_review_provenance"] = {"basis": "frozen_academic_restoration", "evidence_fields": ["reassessment"]}
    else:
        legacy_reasons = row.get("prior_reasons") or row.get("v1_exclusion_reasons") or []
        unresolved = processing_decision(row, {}, legacy_reason="|".join(legacy_reasons) if legacy_reasons else None)
        readiness_status, readiness_basis, readiness_fields = scientific_readiness(row)
        row["scientific_review_status"] = readiness_status
        row["scientific_review_provenance"] = {"basis": readiness_basis, "evidence_fields": readiness_fields}
        if not unresolved.blockers and readiness_status == "accepted":
            row["disposition"] = SELECTED
            row["decision"] = "Advance the scientifically accepted, readable asset under standing authorization."
            return
        if readiness_status == "rejected":
            row["disposition"] = "excluded"
            row["decision"] = "Excluded based on independent scientific or technical evidence."
        else:
            row["disposition"] = "scientific_or_technical_review"
            row["decision"] = "Standing academic authorization confirmed. Evaluate source identity, currency and technical readiness."
        row["remaining_independent_blockers"] = list(unresolved.blockers)


GROUPS = {
    "AAN": "Neurology", "AAP": "Pediatrics / Neonatology", "AASLD": "Gastroenterology / Hepatology", "ACC": "Cardiology",
    "ACR_RAD": "Radiology", "ACR_RHEUM": "Rheumatology", "AHA": "Cardiology",
    "ATS": "Pulmonology", "EASD": "Endocrinology", "EASL": "Hepatology",
    "ERS": "Pulmonology", "ESCMID": "Infectious diseases", "ESH": "Cardiology",
    "ESHRE": "Obstetrics / Gynecology", "GINA": "Pulmonology", "GOLD": "Pulmonology",
    "IDSA": "Infectious diseases", "KDIGO": "Nephrology", "SIGN": "Neurology",
    "SPILF": "Infectious diseases", "USPSTF": "Primary care / General medicine",
}
ARCHIVE = Path("therapeutic_guidelines_data./therapeutic_guidelines_data/archive")
CATALOG = RAW / ARCHIVE.parent / "therapeutic_guidelines/metadata/documents.csv"
ACADEMIC = {
    "standing_local_academic_authorization": OWNER_DECLARATION,
    "publisher_or_relevant_organization": {
        "id": "academic-use-user-declaration",
        "status": "user_reported_formal_approval",
        "locator": "Project owner task and follow-up, 2026-12-01",
        "scope": "Private, noncommercial MedQuery university research on supplied documents.",
        "verification": "User attests to accuracy. Correspondence, grantors, asset lists and operation-specific terms were unavailable.",
    },
    "professor": {
        "id": "professor-project-use-user-declaration",
        "status": "user_reported_confirmation",
        "locator": "Project owner task and follow-up, 2026-12-01",
        "scope": "Use of supplied documents in the university project.",
    },
    "institution": {
        "status": "unverified",
        "scope": "Formal institutional authorization and current ENSIA access, storage, retention, transfer and artifact return are unverified.",
    },
    "commercial_use": False,
    "public_redistribution": False,
    "unapproved_clinical_deployment": False,
}


def year(value):
    match = re.search(r"\b(?:19|20)\d{2}\b", value or "")
    return match[0] if match else "unknown"


def decide_new(row, audit):
    line = row["evidence"].get("audit_csv_line")
    group = audit.get("source_group", "")
    content = row["content_type"]
    if row["file_type"] == "xlsx":
        return "selected_structured", "structured", "Select the workbook as structured SQL input with sheet-level source observations."
    if row["file_type"] != "pdf":
        return "excluded", "", "Collection audit or acquisition manifest. Retain as provenance only."
    if "v1_selected_exact_bytes" in row["reasons"]:
        return "retained_v1", "", "Exact SHA-256 is present in the frozen V1 extraction selection."
    if line == 222:
        return "replacement_required", "current_reference", "Exact copy of the encrypted V1 hold TG-0016. Seek a publisher-supplied readable copy of the 2026 GINA update with machine-processing scope."
    if line == 247:
        return "replacement_required", "current_reference", "The publisher's final GOLD 2027 v1.1 report is the preferred release. Obtain an authorized readable copy and permission covering machine processing."
    if line in (205, 212, 213, 219):
        return "excluded", "historical", "Encrypted tracked-changes copy. Prefer the final version of the same edition for historical research."
    if row["technical_state"] == "encrypted_readable":
        if content == "direct_guideline_candidate":
            is_support = "pocket guide" in row["relative_path"].lower() or line == 246
            lane = "contextual" if line == 246 else "historical"
            statement = "Encrypted pocket or comparison rendition. Prefer the full strategy for its edition."
            if not is_support:
                statement = "Preserve the encrypted edition or translation in the archive. Obtain a readable authorized rendition only if later prioritized for edition research."
            return "archive_only", lane, statement
        return "excluded", "", "Encrypted administrative or methodology item outside the clinical corpus."
    if str(line) in DECISIONS["new_files_by_frozen_audit_line"]:
        return DECISIONS["new_files_by_frozen_audit_line"][str(line)]
    if row["technical_state"] == "corrupt":
        return "excluded", "", "Invalid PDF signature. The downloaded content is HTML. No qualifying publication was established for this path."
    if "duplicate_new_bytes" in row["reasons"]:
        return "duplicate", "", "Exact SHA-256 of another audited path. Retain the acquisition path as an alias."
    if row["disposition"] == "eligible_pdf_delta":
        lane = "contextual" if line == 194 or "summary" in row["relative_path"].lower() else "current_reference"
        return SELECTED, lane, "Carry forward the independently documented Phase 1B PDF selection and its exact edition and conditions."
    if 256 <= (line or 0) <= 270:
        if line == 270 or line % 2 == 0:
            lane = "contextual" if line == 270 else "current_reference"
            return PENDING, lane, "IDSA/ESCMID SAB release. Retain the executive overview and the seven distinct numbered manuscripts as one series. Confirm explicit permissions for software incorporation before indexing."
        return "companion_reference", "contextual", "SAB evidence appendix for the immediately preceding numbered manuscript. Preserve the attachment and verify whether later citation work requires it."
    if content in {"clinical_draft_or_proposal", "tracked_changes"}:
        return "excluded", "", "Draft, proposal or tracked-changes material. Prefer a final publication."
    if content in {"clinical_support_or_annex", "summary_of_baseline"}:
        return "companion_reference", "contextual", "Ancillary figure, methods, tables, summary or evidence material. Retain citation context with the parent and limit independent indexing to separately justified material."
    if content in {"direct_guideline_candidate", "clinical_consensus_reference"}:
        return "identity_review_pending", "current_reference", "Confirm exact issuer, edition, rendition, currency and citation identity using the acquisition evidence."
    detail = {
        "unrelated_textbook": "Unrelated textbook outside the medical project scope.",
        "regulatory_policy_or_cnas_context": "Administrative committee or policy material outside the clinical and formulary fact scope.",
        "patient_or_education": "Patient handout, course or public education material with lower evidence priority than clinician guidance.",
        "administration_publicity_methodology": "Administrative, advocacy, publicity, meeting or guideline-development material without standalone clinical recommendations.",
    }
    if group == "USPSTF":
        return "excluded", "", "Press bulletin or methods material. Cite the original final recommendation if the topic is added."
    return "excluded", "", detail.get(content, "Collection report or material outside the clinical and formulary corpus.")


def legacy_decision(asset, by_sha, catalog):
    record_id = asset["record_id"]
    reasons = asset["v1_exclusion_reasons"]
    if asset["sha256"] in by_sha:
        return "retained_v1", "", "Keep the already loaded V1 asset and every dependent artifact."
    if record_id in DECISIONS["legacy_record_decisions"]:
        return DECISIONS["legacy_record_decisions"][record_id]
    if any("exact_sha256_duplicate" in reason for reason in reasons):
        return "duplicate", "", "Exact alias. Use the matching canonical path or existing V1 asset indicated by SHA-256."
    if any("oversized_150mib" in reason for reason in reasons):
        return "duplicate", "", "Oversized outlined maternity rendition. The smaller publisher copy is the canonical candidate."
    if "encrypted_pdf" in reasons:
        return "replacement_required", "current_reference", "Encrypted clinical PDF. Obtain a readable version directly from the rights holder and retain the original hash as a same-edition reference."
    if any("educational_tier" in reason for reason in reasons):
        return "excluded", "", "Local course or teaching file. The historic inventory establishes education provenance, with insufficient clinical authority and citation reliability for this corpus."
    if any("unrelated_non_medical" in reason for reason in reasons):
        return "excluded", "", "Non-medical or truncated JORA false positive."
    if catalog.get("reuse_status") == "permission_required":
        return PENDING, "current_reference", catalog["ai_reuse_condition"] or "Match the publisher's specific restrictions to the scope of the reported academic permission."
    if "unresolved_classification" in reasons:
        return SELECTED, "current_reference", "Prior publisher page or exact download identifies the French reference-centre or national-authority issue. Keep the named issuer and French applicability. Use the reported academic scope for candidate selection."
    return SELECTED, "current_reference", "Prior intake hold lacked a specific conflicting processing restriction in the frozen records. Use the reported academic scope for candidate selection."


def new_rows(audit_dir, baseline_shas, original_ids, workbooks):
    audits = phase1.read_csv(audit_dir / "file-inventory.csv")
    old = {r["candidate_id"]: r["disposition"] for r in read_jsonl(PREVIOUS.parent / "phase1/candidate-disposition.jsonl")}
    result = []
    for row in read_jsonl(PREVIOUS / "candidate-disposition.jsonl"):
        line = row["evidence"].get("audit_csv_line")
        audit = audits[line - 2] if line else {}
        if line and (audit["sha256"], audit["relative_path"]) != (row["sha256"], row["relative_path"]):
            raise ValueError(f"Frozen audit mismatch at line {line}")
        status, lane, rationale = decide_new(row, audit)
        source = row["source"]
        pub_year = year(source.get("publication_date") or source.get("issue_date"))
        if row["file_type"] == "xlsx":
            pub_year = year(workbooks[row["candidate_id"]]["metadata"].get("edition"))
        elif pub_year == "unknown" and audit.get("source_group") in {"GINA", "GOLD", "KDIGO"}:
            pub_year = year(Path(row["relative_path"]).name)
        if line == 247:
            pub_year = "2026"  # 2027 edition published in November 2026.
        if line in (174, 253):
            pub_year = {174: "2024", 253: "unknown"}[line]
        if line in (67, 232, 233, 240, 244, 246, 290, 298, 299, 301, 302, 304, 305):
            pub_year = {67: "2016", 232: "2023", 233: "2023", 240: "2026", 244: "2026", 246: "2026",
                        290: "2012", 298: "unknown", 299: "unknown", 301: "unknown", 302: "unknown",
                        304: "unknown", 305: "unknown"}[line]
        if line in (222, 297, 245):
            pub_year = "2026"
        specialty = GROUPS.get(audit.get("source_group"), row["phase1b_specialty"])
        if specialty == "Pediatrics":
            specialty = "Pediatrics / Neonatology"
        if line in (174, 249, 250, 251, 252, 253):
            specialty = {174: "Infectious diseases", 249: "Nephrology", 250: "Vascular surgery",
                         251: "Vascular surgery", 252: "Vascular surgery", 253: "General surgery"}[line]
        source_type = row["phase1b_source_category"]
        if source_type.casefold() == "professional society guideline or consensus" or source_type.startswith("Professional harvest:"):
            source_type = source_category(source.get("issuer") or {}) if line else "Professional society guideline or consensus"
        if line == 174:
            row["title"] = "EUCAST guidance on use of fosfomycin i.v. breakpoints"
        if line in (222, 246, 247):
            row["title"] = {222: "GINA 2026 Global Strategy for Asthma Management and Prevention",
                            246: "GOLD 2027 COPD Pocket Guide, revision 1.1",
                            247: "GOLD 2027 Global Strategy for COPD, revision 1.1"}[line]
        previous_status = row["disposition"]
        basis = "existing_asset_terms" if previous_status == "eligible_pdf_delta" or line == 8 else "academic-use-user-declaration"
        row.update(
            prior_phase1=old.get(row["candidate_id"]), prior_phase1b=previous_status, prior_reasons=row["reasons"],
            path=(Path(row["collection_folder"]) / row["relative_path"]).as_posix(),
            cohort="new_collections" if line else "phase1b_acquisitions",
            disposition=status, corpus_lane=lane, decision=rationale,
            specialty=specialty, source_category=source_type, publication_year=pub_year,
            v1_loaded_matches=baseline_shas.get(row["sha256"], []),
            known_v1_inventory_match=bool(row["baseline_matches"]),
            permission_basis=basis,
            catalog_only=False,
        )
        if line in (67, 206, 222, 232, 233, 240, 246, 247):
            row["language"] = "en"
        if line == 8:
            row["work_group"] = "dz-nlme-order-21-2026"
            row["baseline_note"] = "One scholarly work with the French rendition. Dedicated translation citation locations."
        if line == 9:
            row["work_group"] = "dz-nlme-order-21-2026"
        if row["candidate_id"] in original_ids:
            raise ValueError(f"Candidate ID collides with V1: {row['candidate_id']}")
        result.append(row)
    phase1.require(Counter(r["cohort"] for r in result) == {"new_collections": 356, "phase1b_acquisitions": 8},
                   "New collection and Phase 1B coverage mismatch")
    return result


def legacy_rows(plan, final, inventories, catalog, baseline_shas):
    historic = {(r["collection"], r["record_id"], r["asset_path"]): r for r in final["excluded_assets"]}
    result = []
    for asset in plan:
        col, rid, src_path = (asset[k] for k in ("collection", "record_id", "asset_path"))
        path = (Path(asset["collection_root"]).relative_to(RAW) / src_path).as_posix()
        evidence = inventories.get((col, rid), {})
        meta = evidence.get("metadata", {})
        pub = catalog.get(rid, {})
        reasons = historic.get((col, rid, src_path), {}).get("exclusion_reasons", [])
        asset = {**asset, "v1_exclusion_reasons": reasons}
        if reasons and "encrypted_pdf" in reasons:
            technical = "encrypted_readable"
        elif asset["validation_state"] != "valid":
            technical = "inventory_invalid_or_outside_manifest"
        else:
            technical = "validated_v1_inventory"
        status, lane, decision = legacy_decision(asset, baseline_shas, pub)
        specialist = pub.get("primary_domain")
        if not specialist:
            if src_path.startswith("pdfs/"):
                specialist = Path(src_path).parts[1].replace("_", " ").title()
            elif "(cardiology)" in asset["title"]:
                specialist = "Cardiology"
            else:
                match = re.search(r"Educational course module \((.*?)\)", asset["title"])
                specialist = match[1].capitalize() if match else "Other or unclassified"
                if not match:
                    for pattern, label in [
                        ("neonat|newborn|nouveau.né|pediatric|enfant", "Pediatrics / Neonatology"),
                        ("onco|cancer", "Oncology"), ("diab|obés|السمنة", "Endocrinology"),
                        ("hépat|covid|tubercul|vaccin|antibiot", "Infectious diseases"),
                        ("tabac|respir|bpco", "Pulmonology"), ("hypertension|cardio", "Cardiology"),
                    ]:
                        if re.search(pattern, asset["title"], re.I):
                            specialist = label
                            break
        issuer = meta.get("issuer", {})
        category = source_category(issuer)
        url = meta.get("official_url") or ""
        if "has-sante.fr" in url or (issuer.get("kind") == "public_agency" and issuer.get("country") == "FR"):
            category = "French public authority or reference centre"
        if rid == "MQ-TG-DZ-COPD":
            category = "Algerian professional society"
        candidate_id = "MQ-V2-LEGACY-" + sha256(f"{col}/{rid}/{path}".encode()).hexdigest()
        result.append({
            **asset, "candidate_id": candidate_id, "path": path, "cohort": "v1_inventory",
            "category": col, "prior_record_id": rid, "file_type": "pdf", "technical_state": technical,
            "physical_pages": asset["pages"], "catalog_only": False,
            "specialty": specialist, "source_category": category,
            "source": {"issuer": issuer, "authority": asset["source_authority"],
                       "publication_date": meta.get("publication_date"),
                       "edition": meta.get("edition"), "official_url": meta.get("official_url"),
                       "applicability": meta.get("applicability"), "catalogue": pub,
                       "acquisition": next((a.get("acquisition") for a in meta.get("assets", []) if a["path"] == src_path), None)},
            "rights": meta.get("reuse"), "permission_basis": "academic-use-user-declaration",
            "publication_year": year(meta.get("publication_date") or pub.get("publication_date")),
            "v1_loaded_matches": baseline_shas.get(asset["sha256"], []),
            "known_v1_inventory_match": True, "v1_original_identity": evidence.get("identity_key"),
            "v1_original_revision": evidence.get("revision_key"),
            "v1_hold_detail": asset["exclusion_or_hold_reason"],
            "disposition": status, "corpus_lane": lane, "decision": decision,
            "relationships": meta.get("relations", []),
        })
    return result


def source_category(issuer):
    kind = issuer.get("kind")
    if kind in {"government", "public_agency"} and issuer.get("country") == "DZ":
        return "Algerian government source"
    if kind in {"government", "public_agency"}:
        return "Other public authority"
    if kind == "professional_body":
        return "Professional society guideline or consensus"
    if kind == "publisher":
        return "Peer-reviewed journal publication"
    if kind == "intergovernmental":
        return "WHO publication" if "world health organization" in issuer.get("name", "").lower() else "Intergovernmental source"
    return "Other or unclassified"


def archive_and_leads(audit, catalog, recorded, baseline_shas):
    by_hash = {r["sha256"]: r for r in catalog.values() if r["sha256"]}
    local = []
    for observation in audit:
        if observation["scope"] != "archive":
            continue
        sha = observation["sha256"]
        pub = by_hash[sha]
        rid = pub["document_id"]
        path = (ARCHIVE / observation["rel_path"]).as_posix()
        status, lane, reason = legacy_decision({
            "record_id": rid, "sha256": sha, "v1_exclusion_reasons": [],
        }, baseline_shas, pub)
        local.append({
            "candidate_id": "MQ-V2-LEGACY-" + sha256(path.encode()).hexdigest(),
            "path": path, "category": phase1.PROF, "cohort": "v1_archive",
            "file_type": "pdf", "title": pub["title"], "language": pub["language"],
            "sha256": sha, "bytes": int(observation["bytes"]), "physical_pages": int(observation["pages"]),
            "technical_state": observation["probe_status"], "catalog_only": False,
            "specialty": pub["primary_domain"], "source_category": (
                "Algerian government source" if rid == "MQ-TG-DZ-RAMADAN" else
                "Other public authority" if "NICE" in rid else "Professional society guideline or consensus"
            ),
            "publication_year": year(pub["publication_date"]),
            "source": {"catalogue": pub, "official_url": pub["official_source_url"],
                       "publication_date": pub["publication_date"], "edition": pub["edition"],
                       "issuer": pub["issuing_organization"], "applicability": pub["local_applicability"]},
            "rights": {"catalogue_status": pub["reuse_status"], "evidence_url": pub["rights_evidence_url"],
                       "condition": pub["ai_reuse_condition"]},
            "prior_record_id": rid, "permission_basis": "academic-use-user-declaration",
            "v1_loaded_matches": baseline_shas.get(sha, []), "known_v1_inventory_match": True,
            "disposition": status, "corpus_lane": lane, "decision": reason,
        })
    live = {r["prior_record_id"] for r in recorded + local} | {r["sha256"] for r in recorded + local}
    leads = [{
        "candidate_id": "catalogue:" + rid, "prior_record_id": rid, "path": None,
        "cohort": "v1_catalogue_lead", "catalog_only": True, "file_type": "pdf",
        "title": pub["title"], "language": pub["language"] or "und", "sha256": pub["sha256"],
        "specialty": pub["primary_domain"] or "Other or unclassified", "publication_year": year(pub["publication_date"]),
        "source_category": "Catalogue acquisition lead", "source": {"catalogue": pub},
        "disposition": "catalogue_only", "corpus_lane": "",
        "decision": "Catalogue reference with no verified local bytes for this edition. Preserve recorded edition, restrictions, relationships and acquisition lead.",
    } for rid, pub in catalog.items() if rid not in live and (not pub["sha256"] or pub["sha256"] not in live)]
    return local, leads


def travel_guidance():
    path = FROZEN_REVISION / "acquisitions/hcsp-travel-guidance-october-2026.pdf"
    digest = "c1787d742eaaad977b896553a1554c50e5b1da77fe4492561a988c01869e2011"
    phase1.require(phase1.digest(path) == digest, "The HCSP acquisition differs from the reviewed copy")
    return {
        "candidate_id": "MQ-V2-HCSP-OCTOBER-2026-TRAVEL-GUIDANCE",
        "cohort": "revision_acquisition", "category": phase1.PROF, "file_type": "pdf",
        "path": path.as_posix(), "path_root": ".", "catalog_only": False,
        "title": "Recommandations sanitaires aux voyageurs, actualisées en octobre 2026",
        "language": "fr", "physical_pages": 307, "bytes": path.stat().st_size, "sha256": digest,
        "technical_state": "readable", "specialty": "Infectious diseases",
        "source_category": "French public authority or reference centre", "publication_year": "2026",
        "source": {
            "issuer": "Haut Conseil de la santé publique",
            "official_url": "https://www.hcsp.fr/explore.cgi/avisrapportsdomaine?clefr=1528",
            "acquisition_url": "https://www.hcsp.fr/Explore.cgi/Telecharger?NomFichier=hcspr20261016_audecadefityimdusnetacderesapole.pdf",
            "publication_date": "2026-10", "applicability": "French travel medicine reference. Verify Algeria-specific applicability separately.",
            "acquisition_note": "Acquired directly from the issuing authority. PDF signature, page count, encryption flag and checksum checked. The French Ministry's alternate URL returned HTML in this environment.",
        },
        "rights": {"evidence_url": "https://www.hcsp.fr/explore.cgi/mentionslegales",
                   "basis": "HCSP requires Secretariat authorization for reproducing its documents."},
        "permission_basis": "academic-use-user-declaration", "disposition": PENDING,
        "corpus_lane": "current_reference",
        "decision": "Readable publisher replacement for the invalid July harvest path. Hold machine processing pending HCSP reproduction scope and applicable third-party material conditions.",
    }


def reconcile_rows(rows, prior_findings, baseline_shas):
    by_sha = defaultdict(list)
    by_id = {r["candidate_id"]: r for r in rows}
    by_legacy = defaultdict(list)
    for row in rows:
        if row.get("sha256") and not row["catalog_only"]:
            by_sha[row["sha256"]].append(row)
        if row.get("prior_record_id"):
            by_legacy[row["prior_record_id"]].append(row)
    for row in rows:
        peers = [r for r in by_sha[row.get("sha256")] if r is not row]
        row["byte_aliases"] = [r["candidate_id"] for r in peers]
        if peers and row["disposition"] == "duplicate":
            row["canonical_candidate_id"] = next(
                (r["candidate_id"] for r in peers if r["disposition"] != "duplicate"), peers[0]["candidate_id"]
            )
        rid = row.get("prior_record_id")
        relation_targets = {
            "MQ-CP-MATERNITY-2025-ALT": "MQ-TG-DZ-MATERNITY",
            "MQ-TG-KSN-HYPONATREMIA-KJIM": "MQ-TG-KSN-HYPONATREMIA",
            "LOCAL-84358c30c2ed": "MQ-CP-ONCO-2024",
            "MQ-TG-HAS-HIV": "TG-0028",
            "MQ-TG-FINAL-FR-HCV": "MQ-CP-HEPATITIS-BC-2022",
            "MQ-TG-FINAL-WFH-HEMOPHILIA-AR": "MQ-TG-FINAL-WFH-HEMOPHILIA",
        }
        if rid in relation_targets:
            row["reviewed_related_legacy_reference"] = relation_targets[rid]
            row["reviewed_related_candidates"] = [r["candidate_id"] for r in by_legacy[relation_targets[rid]]]
        if row["disposition"] == SELECTED and row["sha256"] in baseline_shas:
            raise ValueError(f"Loaded V1 asset selected: {row['path']}")
        if row["disposition"] == SELECTED:
            basis = row["permission_basis"]
            row["processing_scope"] = (
                "existing_asset_terms_with_conditions" if basis == "existing_asset_terms"
                else "user_reported_scope_operation_and_ENSIA_checks_pending"
            )
        else:
            row["processing_scope"] = "not_in_pdf_execution_manifest"
        row["hpc_transfer_ready"] = False
    by_line = {r["evidence"]["audit_csv_line"]: r for r in rows if r.get("evidence", {}).get("audit_csv_line")}
    curated_links = [
        (8, 9, "official_parallel_rendition"), (65, 67, "later_full_edition"),
        (76, 65, "later_summary"), (232, 233, "summary_of"), (240, 244, "summary_of"),
        (245, 247, "summary_of"), (246, 247, "summary_of"), (247, 244, "later_edition"),
        (251, 252, "related_analysis"), (281, 289, "supplement_to"), (282, 289, "supplement_to"),
        (297, 289, "public_review_draft_update"), (298, 299, "summary_of"),
        (299, 289, "translation_of"), (301, 289, "adaptation_of"), (302, 289, "translation_of"),
        (304, 291, "translation_of"), (305, 289, "translated_summary_of"),
        (324, 317, "summary_of"), (325, 318, "summary_of"), (327, 317, "supplement_to"),
    ]
    curated_links += [(line, line - 1, "supplement_to") for line in range(257, 270, 2)]
    curated_links += [(line, 270, "numbered_manuscript_in_series") for line in range(256, 270, 2)]
    for origin, target, relation in curated_links:
        by_line[origin].setdefault("reviewed_relationships", []).append({
            "type": relation, "target_candidate_id": by_line[target]["candidate_id"],
            "target_audit_line": target,
        })
    for line in range(283, 296):
        if line in (289, 290, 291, 288):
            continue
        by_line[line].setdefault("reviewed_relationships", []).append({
            "type": "companion_to", "target_legacy_record_id": "MQ-TG-KDIGO-ANEMIA",
        })
    by_line[303]["reviewed_relationships"] = [
        {"type": "translation_of", "target_legacy_record_id": "MQ-TG-KDIGO-ANEMIA"}
    ]
    by_line[335]["reviewed_relationships"] = [{
        "type": "superseded_harvest_replacement", "target_candidate_id": "MQ-V2-HCSP-OCTOBER-2026-TRAVEL-GUIDANCE",
    }]
    for finding in prior_findings:
        members = finding["members"]
        for member in members:
            row = by_id.get(member["record_id"])
            if row is not None:
                row.setdefault("prior_reconciliation_kinds", []).append(finding["kind"])
                old_members = [item["record_id"] for item in members if item["record_id"] in by_legacy]
                if old_members:
                    row.setdefault("prior_cross_root_reconciliation", []).append({
                        "kind": finding["kind"], "v1_inventory_record_ids": sorted(set(old_members)),
                        "evidence": finding["evidence"],
                    })
    selected = [r for r in rows if r["disposition"] == SELECTED]
    phase1.require(len({r["sha256"] for r in selected}) == len(selected), "Repeated delta bytes")
    phase1.require(not any(r["sha256"] in baseline_shas for r in rows if r["disposition"] == PENDING),
                   "Loaded V1 asset leaked into the permission clarification queue")
    return selected


def create_pdf_inventory(row, original):
    row_id = row["candidate_id"]
    relpath = row["path"]
    record = deepcopy(original["metadata"])
    raw_path = row.get("asset_path") or row.get("relative_path") or row["path"]
    prior_asset = next(a for a in record["assets"] if a["path"] == raw_path)
    if len(record["assets"]) != 1:
        raise ValueError(f"Selected record requires complete original bundle: {row_id}")
    record.update(record_id=row_id, title=row["title"], language=row["language"], intake_review="pending")
    if row.get("cohort") == "v1_inventory" and record.get("issuer", {}).get("kind") == "unknown":
        record["authority"] = "contextual"
    if row.get("cohort") == "v1_inventory" and row["prior_record_id"] == "MQ-TG-DZ-COPD":
        record["authority"] = "international_reference"
        record["applicability"] = {"geography": "country_list", "countries": ["DZ"],
                                   "scope_text": "Practice guideline of the Algerian specialty society."}
    official_url = row["source"].get("official_url") or row["source"].get("acquisition_url")
    if official_url and not record.get("official_url"):
        record["official_url"] = official_url
    if row.get("evidence", {}).get("audit_csv_line") == 174:
        record["publication_date"] = "2024-05-28"
    reuse = dict(record.get("reuse", {}), external_embedding_status="restricted")
    record["reuse"] = reuse
    authorization = row.get("academic_authorization")
    if authorization:
        record["academic_authorization"] = authorization
    record["assets"] = [{**prior_asset, "path": relpath}]
    decision = processing_decision(record, record["assets"][0])
    if not decision.eligible:
        raise ValueError(f"Independent blocker for {row_id}: {', '.join(decision.hold_reasons)}")
    record["adapter_context"] = {
        **record.get("adapter_context", {}), "phase": PHASE, "v2_candidate_disposition": row["disposition"],
        "academic_permission_basis": row["permission_basis"], "corpus_lane": row["corpus_lane"],
        "original_record_id": row.get("prior_record_id"), "decision": row["decision"],
        "reviewed_relationships": row.get("reviewed_relationships", []),
    }
    valid, errors = validate(record)
    phase1.require(valid is not None and not any(e["severity"] == "error" for e in errors),
                   f"Invalid metadata for {relpath}: {errors}")
    work = identity(valid)
    return {
        "collection": row["category"], "source": "v2-academic:" + relpath, "metadata": valid,
        "original_metadata": record, "validation_state": "valid",
        "classification": "v2_academic_" + row["corpus_lane"], "identity_key": work,
        "revision_key": revision(valid, work), "clinical_review": "not_assessed",
        "treatment_guidance_eligible": False, "observations": {relpath: valid["assets"][0]["observed"]},
    }


def create_manifest(rows, selected, old_inventory, baseline_shas):
    selected_ids = {r["candidate_id"] for r in selected}
    pdf_rows = [r for r in rows if r["file_type"] == "pdf" and not r["catalog_only"] and not r.get("path_root")]
    prior = {entry["metadata"]["record_id"]: entry for col in (phase1.PHARMA, phase1.PROF)
             for entry in read_jsonl(PREVIOUS / f"{col}.inventory.jsonl")}
    inventories = defaultdict(list)
    for row in selected:
        col = row["category"]
        if row["cohort"] == "v1_archive":
            pub = row["source"]["catalogue"]
            original = {"metadata": {
                "schema_version": 1, "record_id": row["prior_record_id"], "categories": [col],
                "title": row["title"], "language": row["language"], "document_type": "clinical_guideline",
                "issuer": {"name": pub["issuing_organization"], "kind": "professional_body"},
                "authority": "international_reference", "publication_date": pub["publication_date"],
                "edition": pub["edition"], "applicability": {"geography": "unknown"},
                "assets": [{"path": row["path"], "role": "primary", "observed": {
                    "sha256": row["sha256"], "bytes": row["bytes"], "pages": row["physical_pages"],
                    "media_type": "application/pdf"}}],
                "evidence": [{"field": "publisher_rendition", "locator": row["original_archive_path"]}],
            }}
        else:
            original = old_inventory.get((col, row.get("prior_record_id"))) or prior.get(row["candidate_id"])
            if original is None:
                source = row["source"]
                observed = {"sha256": row["sha256"], "bytes": row["bytes"],
                            "pages": row["physical_pages"], "media_type": "application/pdf"}
                original = {"metadata": {
                    "schema_version": 1, "record_id": row["candidate_id"], "categories": [col],
                    "title": row["title"], "language": row["language"], "issuer": source["issuer"],
                    "document_type": source.get("document_type") or "other",
                    "authority": source.get("authority") or "contextual",
                    "assets": [{"path": row.get("asset_path") or row.get("relative_path") or row["path"],
                                "role": "primary", "observed": observed}],
                    "reuse": row.get("reuse") or {},
                    "evidence": [{"field": "scientific_review", "locator": row["path"]}],
                }}
        inventories[col].append(create_pdf_inventory(row, original))

    registry = read_json(PREVIOUS / "baseline-registry.json")
    existing_docs = {tuple(r[:3]) for r in registry["documents"]}
    existing_titles = {(text_key(r[3]), r[2]) for r in registry["documents"]}
    existing_versions = {tuple(r) for r in registry["versions"]}
    existing_identifiers = {tuple(r) for r in registry["identifiers"]}
    sources = {r["source_key"]: r for r in read_jsonl(PREVIOUS / "baseline-sources.jsonl")}
    existing_uris = {_portable_uri(r["collection"], r["asset_path"]) for r in pdf_rows if r.get("cohort") == "v1_inventory"}
    documents, versions, identifiers = set(), set(), set()
    for col, entries in inventories.items():
        for entry in entries:
            meta = entry["metadata"]
            asset = meta["assets"][0]
            issuer = meta["issuer"]
            source_key = _derive_source_key(issuer)
            if source_key in sources:
                source = sources[source_key]
                phase1.require((issuer["name"], issuer["kind"]) == (source["name"], source["kind"])
                               and issuer.get("homepage", source["homepage_url"]) == source["homepage_url"]
                               and issuer.get("country", source["country_code"]) == source["country_code"],
                               f"Would modify V1 source metadata: {source_key}")
            document = (source_key, _derive_identity_key(entry, col, meta["record_id"]), meta["language"])
            version = (*document, _derive_revision_key(entry, meta["record_id"], asset["observed"]["sha256"]))
            phase1.require(document not in existing_docs | documents and version not in existing_versions | versions,
                           f"V1 or V2 registry conflict: {meta['record_id']}")
            phase1.require((text_key(meta["title"]), meta["language"]) not in existing_titles,
                           f"Exact V1 title/language match: {meta['record_id']}")
            phase1.require(_portable_uri(col, asset["path"]) not in existing_uris,
                           f"V1 citation URI conflict: {asset['path']}")
            for identifier in verified_ids(meta, include_primary_asset=True):
                phase1.require(identifier[:3] not in existing_identifiers | identifiers,
                               f"V1 or V2 verified identifier conflict: {identifier}")
                identifiers.add(identifier[:3])
            documents.add(document)
            versions.add(version)
    paths = {}
    for col, entries in inventories.items():
        path = OUTPUT / f"{col}.inventory.jsonl"
        phase1.write_jsonl(path, entries)
        paths[col] = path
    plan_path = OUTPUT / "pdf-delta-plan.json"
    phase1.write_json(plan_path, {
        "collection_roots": {col: str(RAW) for col in sorted({r["category"] for r in pdf_rows})},
        "assets": [
            {"collection": row["category"], "record_id": row["candidate_id"], "asset_path": row["path"],
             "sha256": row["sha256"], "bytes": row["bytes"], "pages": row.get("physical_pages") or 0,
             "language": row["language"], "asset_role": row.get("asset_role", "primary"),
             "technical_extraction_eligible": row["candidate_id"] in selected_ids,
             "exclusion_or_hold_reason": row["decision"],
             "exclusion_category": "eligible" if row["candidate_id"] in selected_ids else "independent_blocker",
             "exclusion_codes": [] if row["candidate_id"] in selected_ids else list(dict.fromkeys([
                 row["disposition"], *(row.get("remaining_independent_blockers") or []),
             ])),
             "academic_authorization": row.get("academic_authorization"),
             "processing_restrictions": row.get("processing_restrictions") or [],
             "v1_scope_bucket": "v2_academic_" + (row["corpus_lane"] or "excluded")}
            for row in pdf_rows
        ],
        "summary": {"technical_extraction_eligible": len(selected),
                    "technical_extraction_eligible_pages": sum(r["physical_pages"] for r in selected)},
    })
    manifest = phase1.build_selection_manifest(plan_path, paths, root=Path.cwd())
    manifest.update(v2_phase=PHASE, academic_policy_revision="2026-12-03-r2",
                    v2_scope="future_private_academic_V2_delta", v2_load_authorized=False,
                    v2_hpc_transfer_authorized=False, v2_execution_authorized=False)
    by_id = {r["candidate_id"]: r for r in selected}
    for asset in manifest["eligible_assets"]:
        row = by_id[asset["record_id"]]
        phase1.require(asset["sha256"] not in baseline_shas, "V1 asset leaked into executable delta")
        asset.update(
            v2_pilot_only=False, v2_evidence_group=row.get("work_group", asset["record_id"]),
            v2_corpus_lane=row["corpus_lane"],
            v2_hpc={"private_academic_hpc_processing": "conditional_private_academic",
                    "transfer_readiness": "pending_ENSIA_scope_and_Phase_2"},
            v2_rights={"selection_basis": row["permission_basis"], "prior": row["rights"],
                       "processing_scope": row["processing_scope"],
                       "public_redistribution": False, "commercial_use": False, "clinical_deployment": False},
        )
    phase1.require({r["record_id"] for r in manifest["eligible_assets"]} == selected_ids, "Executable selection drift")
    phase1.require(len(manifest["eligible_assets"] + manifest["excluded_assets"]) == len(pdf_rows), "PDF coverage drift")
    manifest_path = OUTPUT / "pdf-delta-selection.json"
    phase1.write_json(manifest_path, manifest)
    validation = phase1.verify_manifest_assets(manifest_path, root=Path.cwd())
    phase1.require(validation["ok"], str(validation))
    targets, _, _ = phase1.select_from_manifest(manifest_path, [], [], root=Path.cwd())
    phase1.require(sum(len(r.selected_pages) for r in targets) == validation["verified_pages"], "Selection page drift")
    return manifest, manifest_path, {**validation, "registry_documents_checked": len(documents),
                                     "registry_versions_checked": len(versions),
                                     "registry_identifiers_checked": len(identifiers)}


def mark_workbook_authorization(workbook_plan):
    workbook_plan["academic_authorization"] = dict(OWNER_DECLARATION)
    for pilot in workbook_plan["planned_pilot_workbooks"]:
        pilot["previous_status"] = pilot["status"]
        pilot["previous_reasons"] = pilot["reasons"]
        pilot["status"] = "selected_for_local_staging"
        pilot["reasons"] = ["structured_workbook_lane"]
    for workbook in workbook_plan["planned_workbooks"]:
        local = RAW / workbook["local_path"]
        phase1.require((local.stat().st_size, phase1.digest(local)) == (workbook["bytes"], workbook["sha256"]),
                       f"Workbook changed: {local}")
        workbook["processing_and_database_write_authorized"] = True
        workbook["academic_authorization"] = dict(OWNER_DECLARATION)
    workbook_plan["executable_workbooks"] = [item["candidate_id"] for item in workbook_plan["planned_workbooks"]]
    return workbook_plan


def workbook_selection(workbooks, rows, audit_dir, baseline_shas):
    comparisons = phase1.read_csv(audit_dir / "pharma-sheet-relationships.csv")
    by_sheet = defaultdict(list)
    for comparison in comparisons:
        by_sheet[(comparison["source_workbook"], comparison["source_sheet"])].append(comparison)
    planned = []
    for row in rows:
        if row["disposition"] != "selected_structured":
            continue
        workbook = workbooks[row["candidate_id"]]
        path = row["relative_path"]
        phase1.require(row["sha256"] not in baseline_shas and row["sha256"] == workbook["sha256"],
                       f"Workbook baseline or audit mismatch: {path}")
        with (RAW / row["path"]).open("rb") as stream:
            phase1.require(file_digest(stream, "sha256").hexdigest() == row["sha256"], f"Workbook changed: {path}")
        if "/history/" in path:
            role = "historical_registry_snapshot"
        elif "/registrations_by_year/" in path:
            role = "dated_registration_events"
        elif "/availability_observatory/" in path:
            role = "availability_observations"
        elif path.endswith("DZ-NOM-2026-10.xlsx"):
            role = "latest_registry_snapshot_in_supplied_files"
        else:
            role = "independent_status_listing"
        planned.append({**workbook, "disposition": "selected_structured", "v2_role": role,
                        "permission_basis": row["permission_basis"], "local_path": row["path"],
                        "processing_and_database_write_authorized": False, "ensia_pdf_transfer_eligible": False,
                        "sheets": [
                            {**sheet, "state": sheet["state"], "selection": "retain_observations",
                             "known_relationships": by_sheet[(path, sheet["name"])]}
                            for sheet in workbook["sheets"]
                        ]})
    prior = read_json(PREVIOUS / "pharma-workbook-selection.json")
    counts = {"workbooks": len(planned), "sheets": sum(len(r["sheets"]) for r in planned),
              "record_like_source_rows": sum(s["counts"]["record_like_rows"] for r in planned for s in r["sheets"])}
    phase1.require(counts == {"workbooks": 22, "sheets": 74, "record_like_source_rows": 141367},
                   "Workbook or worksheet coverage changed")
    phase1.write_json(OUTPUT / "pharma-workbook-selection.json", mark_workbook_authorization({
        **counts, "v2_phase": PHASE, "source_observation_strategy": "structured_sql",
        "planned_pilot_workbooks": prior["planned_pilot_workbooks"], "planned_workbooks": planned,
        "executable_workbooks": [], "ordinary_text_chunks_from_workbook_rows": False,
        "provenance_key": ["workbook_sha256", "edition", "worksheet", "original_row", "original_column_or_cell"],
        "identity_rules": [
            "Preserve raw and normalized registration identifiers including formatting and leading zeros.",
            "Use medicine, DCI, strength and form as evidence. Keep unresolved or conflicting identifiers as separate observations.",
            "Model status as dated observations from the original workbook and worksheet. Keep simultaneous conflicting observations and partial dates.",
            "Registry snapshots, stand-alone status lists, dated registration events and availability measures have separate SQL semantics.",
            "Use the observatory global sheet and specialty tabs as alternate provenance where observations agree. DCI-only matches are associations.",
        ],
        "pending": ["Reconcile workbook editions and publication provenance before SQL staging.",
                    "Verify workbook rights for any intended source or derived artifact distribution.",
                    "Validate cell mappings, as-of query semantics, idempotency and rollback during the separate structured pilot."],
    }))
    return counts


def hpc_plan(manifest, manifest_path, rows, projections):
    assets = manifest["eligible_assets"]
    eligible = {r["record_id"]: r for r in assets}
    known_phase9 = DATA / "phase9/results"
    # Keep a planning coefficient plus explicit archive and setup allowances.
    prior_bytes = sum(p.stat().st_size for stage in ("extract", "chunk", "embed")
                      for p in (known_phase9 / stage).rglob("*") if p.is_file())
    baseline_pages = projections["V1"]["physical_pages"]
    bytes_per_page = max(1024**2, ceil(4 * prior_bytes / baseline_pages))
    gib = 1024**3
    storage = {"ensia_reported_free_bytes": floor(29.35 * gib), "setup_and_model_allowance_bytes": 10 * gib,
               "minimum_free_reserve_bytes": 5 * gib, "work_output_bytes_per_page": bytes_per_page,
               "v1_measured_work_and_checkpoint_bytes": prior_bytes, "v1_measured_pages": baseline_pages}
    setup_and_reserve = storage["setup_and_model_allowance_bytes"] + storage["minimum_free_reserve_bytes"]
    for label, cohort in (
        ("manifest", [r for r in rows if r["disposition"] == SELECTED]),
        ("shortlist", [r for r in rows if r["disposition"] in {SELECTED, RESTRICTED}]),
    ):
        work_bytes = sum(r["bytes"] + r["physical_pages"] * bytes_per_page for r in cohort)
        storage[f"{label}_all_at_once_required_bytes"] = setup_and_reserve + 2 * work_bytes
    batches = []
    for label, predicate in (
        ("algerian_and_formulary", lambda a: a["collection"] == phase1.PHARMA or
         a["source_authority"] == "official_national" or "mq-tg-dz-copd.pdf" in a["asset_path"]),
        ("historical", lambda a: a["v2_corpus_lane"] == "historical"),
        ("international_and_contextual", lambda a: True),
    ):
        assigned = {r["asset_key"] for b in batches for r in b["assets"]}
        matches = [a for a in assets if a["asset_key"] not in assigned and predicate(a)]
        if not matches:
            continue
        batch = {"id": label, "assets": [
            {k: a[k] for k in ("asset_key", "sha256", "bytes", "pages")} for a in matches
        ]}
        batch["pages"] = sum(a["pages"] for a in matches)
        batch["source_bytes"] = sum(a["bytes"] for a in matches)
        batch["estimated_batch_bytes"] = 2 * (batch["source_bytes"] + batch["pages"] * bytes_per_page)
        batch["estimated_required_free_bytes"] = setup_and_reserve + batch["estimated_batch_bytes"]
        phase1.require(batch["estimated_required_free_bytes"] < storage["ensia_reported_free_bytes"],
                       f"Batch does not fit reported storage: {label}")
        batches.append(batch)
    phase1.require(sum(len(b["assets"]) for b in batches) == len(assets), "Batch membership drift")
    transfer = {
        "phase": PHASE, "source_selection": str(manifest_path),
        "source_selection_sha256": phase1.digest(manifest_path),
        "transfer_authorized": False, "transfer_ready_assets": [],
        "pending": [
            "Verify current ENSIA project access, administrators/backups, private storage, retention, approved location and artifact return scope.",
            "Resolve asset-specific transformation and third-party material conditions before full-file transfer. Keep restricted assets out of the allowlist until scope is established.",
            "After Phase 2 approval, hash the exact sanitized batch selection used on campus and match the transfer decision to that hash.",
        ],
        "eligible_assets": [{
            **{k: a[k] for k in ("asset_key", "sha256", "collection", "asset_path", "bytes", "pages",
                                  "primary_asset_key", "annex_asset_keys", "v2_corpus_lane")},
            "portable_path": f'raw/{a["collection"]}/{a["asset_path"]}',
            "selection_basis": a["v2_rights"]["selection_basis"],
            "transfer_status": "pending",
            "transfer_condition": (
                "Confirm WHO-owned scope, asset-level scanning, attribution and clearance of any third-party material or marks in the full file."
                if a["asset_path"].endswith(("WHO-EML-24.pdf", "WHO-EMLC-10.pdf")) else
                "Apply rendition terms, preserve attribution, and establish applicable campus and artifact-return scope."
            ),
        } for a in assets],
        "other_academic_pdf_candidates": [{
            "candidate_id": r["candidate_id"], "sha256": r["sha256"], "path": r["path"], "pages": r["physical_pages"],
            "transfer_status": r["disposition"], "reason": r["decision"],
        } for r in rows if r["disposition"] in {RESTRICTED, "replacement_required", "identity_review_pending", "edition_reconciliation_pending"}],
        "storage": storage, "planned_batches": batches,
        "hpc_execution_started": False,
    }

    # Exercise approval and path rebasing in memory and a local manifest only.
    check_path = OUTPUT / ".rebase-check.json"
    try:
        rebased = rebase_selection_manifest(
            manifest_path, check_path, {a["collection"]: "raw/" + a["collection"] for a in assets}, inventories={}
        )
    finally:
        check_path.unlink(missing_ok=True)
    phase1.require({(a["asset_key"], a["sha256"], a["pages"]) for a in rebased["eligible_assets"]} ==
                   {(a["asset_key"], a["sha256"], a["pages"]) for a in assets}, "HPC rebase changed identity")
    try:
        approved_assets(manifest, transfer, transfer["source_selection_sha256"])
    except ValueError:
        pass
    else:
        raise ValueError("Unapproved transfer passed the runner")
    portable_assets = {a["asset_key"]: a for a in rebased["eligible_assets"]}
    batch_dir = OUTPUT / "hpc-batches"
    batch_dir.mkdir(exist_ok=True)
    for batch in batches:
        portable_rows = [{k: v for k, v in portable_assets[item["asset_key"]].items() if k != "inventory_path"}
                         for item in batch["assets"]]
        portable = {
            "schema_version": manifest["schema_version"], "v2_phase": PHASE, "v2_scope": manifest["v2_scope"],
            "v2_load_authorized": False, "v2_hpc_transfer_authorized": False, "v2_execution_authorized": False,
            "collection_roots": {a["collection"]: a["collection_root"] for a in portable_rows},
            "inventories": {}, "excluded_assets": [], "eligible_assets": portable_rows,
        }
        batch_path = batch_dir / f'{batch["id"]}.selection.json'
        phase1.write_json(batch_path, portable)
        batch_hash = phase1.digest(batch_path)
        batch["portable_selection"] = str(batch_path)
        batch["portable_selection_sha256"] = batch_hash
        synthetic = {"transfer_authorized": True, "source_selection_sha256": batch_hash,
                     "transfer_ready_assets": batch["assets"]}
        phase1.require(len(approved_assets(portable, synthetic, batch_hash)) == len(batch["assets"]),
                       "Runner contract rejected synthetic approval")
    phase1.require(len(eligible) == len(assets), "Duplicate record identity in transfer selection")
    phase1.write_json(OUTPUT / "hpc-transfer-eligibility.json", transfer)
    return transfer


def metrics(rows):
    fields = ("specialty", "language", "source_category", "publication_year", "corpus_lane")
    return {
        "assets": len(rows), "physical_pages": sum(r.get("physical_pages") or 0 for r in rows),
        "by_disposition": dict(Counter(r["disposition"] for r in rows)),
        **{"by_" + field: dict(sorted(Counter(r.get(field) or "unknown" for r in rows).items())) for field in fields},
    }


def summarize_row(row):
    src = row.get("source", {})
    publication = src.get("catalogue") or {}
    rights = row.get("rights") or {}
    evidence_urls = list(dict.fromkeys(filter(None, [
        rights.get("evidence_url"), publication.get("rights_evidence_url"),
        *rights.get("evidence_urls", []), *(row.get("phase1b_review") or {}).get("evidence_urls", []),
    ])))
    return {
        "candidate_id": row["candidate_id"], "cohort": row["cohort"], "prior_record_id": row.get("prior_record_id"),
        "path": row.get("path"), "path_root": row.get("path_root", str(RAW)), "title": row["title"], "sha256": row.get("sha256"),
        "pages": row.get("physical_pages"), "publication_year": row["publication_year"],
        "specialty": row["specialty"], "language": row["language"], "source_category": row["source_category"],
        "publication_url": src.get("official_url") or src.get("acquisition_url") or publication.get("official_source_url"),
        "technical_state": row.get("technical_state"), "permission_basis": row.get("permission_basis"),
        "authorization_basis": (row.get("academic_authorization") or {}).get("authorization_basis"),
        "restriction_evidence": " | ".join(
            item["locator"] for item in (row.get("processing_restrictions") or [])
            if isinstance(item, dict) and item.get("locator")
        ),
        "remaining_independent_blockers": " | ".join(row.get("remaining_independent_blockers", [])),
        "previous_academic_disposition": row.get("previous_academic_disposition"),
        "previous_academic_decision": row.get("previous_academic_decision"),
        "rights_evidence_urls": " | ".join(evidence_urls),
        "processing_scope": row.get("processing_scope"), "hpc_transfer_ready": row["hpc_transfer_ready"],
        "prior_phase1b": row.get("prior_phase1b"), "prior_reasons": " | ".join(row.get("v1_exclusion_reasons") or row.get("prior_reasons", [])),
        "v1_hold_detail": row.get("v1_hold_detail"), "disposition": row["disposition"],
        "v1_loaded_matches": " | ".join(r["record_id"] for r in row.get("v1_loaded_matches", [])),
        "canonical_candidate_id": row.get("canonical_candidate_id"),
        "corpus_lane": row["corpus_lane"], "decision": row["decision"],
    }


def main():
    global OUTPUT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", type=Path, help="Rebuild from the original audit CSV when available.")
    parser.add_argument("--output", type=Path, default=OUTPUT, help="New output directory for this revision.")
    args = parser.parse_args()
    OUTPUT = args.output
    if OUTPUT.resolve() == FROZEN_REVISION.resolve():
        parser.error("Choose a new output directory to preserve the frozen revision")
    OUTPUT.mkdir(parents=True, exist_ok=False)
    final_path = DATA / "phase9/results/manifests/extraction_selection_manifest.json"
    final = read_json(final_path)
    plan = read_json(DATA / "integration/unified_ingestion_plan.json")["assets"]
    old_inventory = {(r["collection"], r["metadata"]["record_id"]): r for index in (1, 2, 3)
                     for r in read_jsonl(DATA / f"integration/validate_col{index}/inventory.jsonl")}
    baseline_shas = defaultdict(list)
    for item in final["eligible_assets"]:
        baseline_shas[item["sha256"]].append({k: item[k] for k in ("asset_key", "record_id", "collection", "asset_path", "pages")})
    with CATALOG.open(encoding="utf-8-sig", newline="") as source:
        catalog = {row["document_id"]: row for row in csv.DictReader(source)}
    workbooks = {r["candidate_id"]: r for r in read_jsonl(PREVIOUS / "pharma-workbook-inventory.jsonl")}
    previous = read_json(PREVIOUS / "baseline-inputs.json")
    baseline_inputs = {Path(k): v for k, v in previous["inputs"].items()}
    phase1.require(all(phase1.digest(path) == digest for path, digest in baseline_inputs.items()),
                   "A frozen V1 inventory input changed")
    phase1.require(len(baseline_shas) == 98 and len(plan) == 301 and len(final["excluded_assets"]) == 203,
                   "Unexpected V1 PDF inventory coverage")
    if args.audit:
        legacy = legacy_rows(plan, final, old_inventory, catalog, baseline_shas)
        archive, leads = archive_and_leads(phase1.read_csv(DATA / "current_state_audit/document_inventory.csv"),
                                          catalog, legacy, baseline_shas)
        phase1.require({str(RAW / r["path"]) for r in legacy + archive} == set(previous["legacy_raw_files"]),
                       "Frozen V1 physical source path coverage changed")
        fresh = new_rows(args.audit, baseline_shas, {r["record_id"] for r in plan}, workbooks)
        recovery = travel_guidance()
        phase1.require(recovery["sha256"] not in previous["legacy_raw_files"].values() and
                       all(r["sha256"] != recovery["sha256"] for r in fresh), "Acquisition duplicates existing bytes")
        rows = fresh + legacy + archive + leads + [recovery]
        reconcile_rows(rows, read_jsonl(PREVIOUS / "cross-root-reconciliation.jsonl"), baseline_shas)
    else:
        rows = list(read_jsonl(FROZEN_REVISION / "candidate-inventory.jsonl"))
        fresh = [r for r in rows if r["cohort"] in {"new_collections", "phase1b_acquisitions"}]
        legacy = [r for r in rows if r["cohort"] == "v1_inventory"]
        archive = [r for r in rows if r["cohort"] == "v1_archive"]
        leads = [r for r in rows if r["catalog_only"]]
    for row in rows:
        # Use the designation recorded in the acquisition and V1 inventories.
        designated_local = (not row["catalog_only"] and bool(row.get("path") and row.get("sha256"))
                            and row.get("permission_basis") in {"academic-use-user-declaration", "existing_asset_terms"})
        apply_academic_policy(row, designated_local=designated_local, frozen_evidence=True)
    selected = [r for r in rows if r["disposition"] == SELECTED]
    for row in selected:
        if row["cohort"] != "v1_archive":
            continue
        source = RAW / row["path"]
        recovered = RAW / "academic-recovered" / row["candidate_id"] / source.name
        phase1.require(phase1.digest(source) == row["sha256"], f"Archived source changed: {source}")
        recovered.parent.mkdir(parents=True, exist_ok=True)
        if not recovered.exists():
            copyfile(source, recovered)
        phase1.require(phase1.digest(recovered) == row["sha256"], f"Recovered copy differs: {recovered}")
        row["original_archive_path"] = row["path"]
        row["path"] = recovered.relative_to(RAW).as_posix()
    phase1.require(len({r["sha256"] for r in selected}) == len(selected), "Repeated delta bytes")
    phase1.require(len({r["candidate_id"] for r in rows}) == len(rows), "Candidate ID collision")
    phase1.write_json(OUTPUT / "academic-permission-evidence.json", ACADEMIC)
    write_csv(OUTPUT / "permission-hold-reassessment.csv", [summarize_row(r) for r in rows
              if r["previous_academic_disposition"] == PENDING
              or set(r.get("prior_reasons") or []) & {"local_rights_unresolved", "rights_restricted"}
              or "intake_review_hold" in (r.get("v1_exclusion_reasons") or [])])
    phase1.write_jsonl(OUTPUT / "candidate-inventory.jsonl", rows)
    write_csv(OUTPUT / "candidate-inventory.csv", [summarize_row(r) for r in rows])
    v1_held = [r for r in legacy if r["v1_exclusion_reasons"]]
    phase1.require(len(v1_held) == 203, "Excluded V1 reassessment count drift")
    write_csv(OUTPUT / "v1-exclusion-reassessment.csv", [summarize_row(r) for r in v1_held + archive + leads])
    write_csv(OUTPUT / "remaining-exclusions.csv", [summarize_row(r) for r in rows
              if r["disposition"] not in {SELECTED, "retained_v1", "selected_structured"}])
    if args.audit:
        workbook_counts = workbook_selection(workbooks, fresh, args.audit, baseline_shas)
    else:
        workbook_plan = read_json(FROZEN_REVISION / "pharma-workbook-selection.json")
        phase1.write_json(OUTPUT / "pharma-workbook-selection.json", mark_workbook_authorization(workbook_plan))
        workbook_counts = read_json(FROZEN_REVISION / "coverage.json")["workbooks"]
    manifest, path, validation = create_manifest(rows, selected, old_inventory, baseline_shas)

    baseline_keys = {(r["collection"], r["record_id"], r["asset_path"]) for r in final["eligible_assets"]}
    v1 = [r for r in legacy if (r["collection"], r["record_id"], r["asset_path"]) in baseline_keys]
    pending = [r for r in rows if r["disposition"] == RESTRICTED]
    phase1.require(len({r["sha256"] for r in selected + pending}) == len(selected + pending),
                   "Repeated PDF in the projected shortlist")
    coverage = {
        "V1": metrics(v1),
        "Phase_1": metrics([r for r in fresh if r["prior_phase1"] == "eligible_pdf_delta"]),
        "Phase_1B": metrics([r for r in fresh if r["prior_phase1b"] == "eligible_pdf_delta"]),
        "V2_manifest": metrics(selected),
        "V2_conditional_permission_cohort": metrics(pending),
        "V2_academic_pdf_shortlist": metrics(selected + pending),
        "projected_baseline_plus_V2_manifest": metrics(v1 + selected),
        "potential_baseline_plus_permission_cohort": metrics(v1 + selected + pending),
        "inventory_by_cohort": dict(Counter(r["cohort"] for r in rows)),
        "inventory_by_disposition": dict(Counter(r["disposition"] for r in rows)),
        "V1_exclusion_reassessment": metrics(v1_held),
        "workbooks": workbook_counts,
    }
    baseline_counts = read_json(DATA / "phase10/db_verification.json")["table_counts"]
    mean_density = baseline_counts["chunks"] / baseline_counts["extracted_pages"]
    coverage["database_projection"] = {
        "verified_baseline": baseline_counts,
        "asset_count_after_manifest": len(v1) + len(selected),
        "document_versions_after_manifest_if_each_rendition_is_stored_separately": baseline_counts["document_versions"] + len(selected),
        "distinct_research_work_groups_added": len({r.get("work_group") or r["candidate_id"] for r in selected}),
        "estimated_new_chunks_and_vectors_at_v1_density": round(mean_density * coverage["V2_manifest"]["physical_pages"]),
        "estimated_final_chunks_and_vectors_at_v1_density": round(baseline_counts["chunks"] + mean_density * coverage["V2_manifest"]["physical_pages"]),
        "estimated_new_chunks_and_vectors_at_v1_density_with_permission_cohort": round(mean_density * coverage["V2_academic_pdf_shortlist"]["physical_pages"]),
        "retrieval_release_authorized": False,
    }
    phase1.write_json(OUTPUT / "coverage.json", coverage)
    transfer = hpc_plan(manifest, path, rows, coverage)
    phase1.write_json(OUTPUT / "validation.json", {
        "manifest": validation, "frozen_v1_manifest_sha256": phase1.digest(final_path),
        "prior_cross_root_reconciliation_sha256": phase1.digest(PREVIOUS / "cross-root-reconciliation.jsonl"),
        "v1_inventory_input_hashes_verified": len(baseline_inputs), "v1_delta_byte_collisions": 0,
        "v1_registry_identity_title_uri_conflicts": 0, "v1_frozen_baseline_assets": len(baseline_shas),
        "candidate_rows": len(rows), "workbook_hashes_verified": workbook_counts["workbooks"],
        "hpc_rebase_and_runner_contract_verified": True, "hpc_transfer_authorized": transfer["transfer_authorized"],
        "full_extraction_embedding_and_database_ingestion_performed": False,
    })


if __name__ == "__main__":
    main()
