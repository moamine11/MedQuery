"""Rebuild Phase 1B selection and rights reports from read-only Phase 1 inputs."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import resolve_v2_candidates as phase1
from ingestion.academic_policy import OWNER_DECLARATION
from ingestion.extraction.selection import rebase_selection_manifest

FROZEN = Path("data/ingestion/v2/phase1")
OUTPUT = FROZEN.with_name("phase1b")
SOURCE_EVIDENCE = Path(__file__).with_name("v2_phase1b_sources.json")
PROF = phase1.PROF
PHARMA = phase1.PHARMA
CC_BY_ND = "https://creativecommons.org/licenses/by-nc-nd/4.0/legalcode.en"
MINISTRY_INDEX = "https://www.miph.gov.dz/fr/nomenclature-nationale-des-produits-pharmaceutiques/"
MINISTRY_GUIDE = "https://www.miph.gov.dz/fr/lignes-directrices/"
ANPP_STATUS_GUIDE = (
    "https://anpp.dz/download/304/guidelines/21839/"
    "ligne-directrice-relative-au-refus-retrait-temporaire-et-retrait-definitif-de-la-decision-denregistrement.pdf"
)
ORDINANCE = "https://www.joradp.dz/FTP/jo-francais/2003/F2003044.pdf"
SAB = "https://www.idsociety.org/practice-guideline/staphylococcus-aureus-bacteremia/"
KDIGO = "https://kdigo.org/guidelines/acute-kidney-injury/"

TOPICS = {
    "ACR_RHEUM": ("Rheumatology", "ACR_RHEUM", "Check exact ACR/Wiley licence and use the current final version for the correct population. The 2026 summary reserves rights."),
    "AASLD": ("Hepatology", None, "Use date- and jurisdiction-specific vaccination evidence. The archived US vaccine guidance needs current clinical and publisher review."),
    "ATS": ("Pediatrics", None, "November 2023 US vaccine communication. Confirm current product, population, schedule and issuer rights before any use."),
    "ESH": ("Cardiology", "ESH pediatric hypertension", "Verify the exact version and rights. The 2016 pediatric guideline has related implementation chapters. The 2018 adult slide deck is historical contextual material."),
    "GINA": ("Pulmonology", "GINA", "Publisher rules restrict copying, modification and distribution. Archived and tracked-change versions give no current clinical coverage. Obtain an authorized compatible rendition for any relevant current edition."),
    "GOLD": ("Pulmonology", "GOLD", "Publisher applies copying and distribution restrictions. Review permission for the exact current version. Keep historical reports and translations held and keep encrypted PDFs untouched."),
    "IDSA": ("Infectious diseases", None, "SAB statements, executive summary and supplements require prior written permission for software incorporation and redistribution. Keep the numbered statements and evidence linked."),
    "KDIGO": ("Nephrology", "KDIGO AKI", "Verify exact KDIGO/journal rights and translation grants. The 2012 AKI guideline is the older final source, with the 2027 public-review draft held. 2026 anemia main text already exists in V1."),
    "SIGN": ("Neurology", None, "The source notices and CC BY-NC-ND terms limit sharing adaptations. Private processing and ENSIA artifact handoff need separate assessment. Keep quick references dependent on their full guideline."),
}
FAMILY_EVIDENCE = {
    "GINA": ["https://ginasthma.org/legal-policy/", "https://ginasthma.org/copyright-requests/copyright-request-form/"],
    "GOLD": ["https://goldcopd.org/Copyright%20Requests/", "https://goldcopd.org/2027-gold-report-and-pocket-guide/"],
    "IDSA": [SAB],
    "KDIGO": [KDIGO, "https://kdigo.org/guidelines/anemia-in-ckd/", "https://kdigo.org/faqs/"],
    "SIGN": [CC_BY_ND],
    "ESH": ["https://www.eshonline.org/new-european-guidelines/"],
    "ACR_RHEUM": ["https://rheumatology.org/axial-spondyloarthritis-guideline"],
    "AASLD": ["https://www.aasld.org/policy-communications", "https://www.aasld.org/practice-guidelines"],
}

WORKBOOK_EVIDENCE = {
    "nomenclature_2026_10": "October 2026 local masthead and four audited sheets. Latest indexed 2026 edition observed was August. No exact October XLSX, release record or reuse terms verified.",
    "standalone_status": "The Ministry index confirms subject and series publication, including legacy non-renewal and withdrawal lists. Exact August 2025 status files, byte identity and reuse terms remain unverified.",
    "historical_registry": "Ministry index identifies multiple historical editions through August 2026. Verify this exact edition, its embedded status sheets and its file digest. Historical snapshots require dated query semantics.",
    "annual_registration": "Ministry publication hub provides a series lead. Verify the exact annual edition and rights for compiled reuse.",
    "availability": "The availability observatory is a separate series. Global and specialty tabs offer alternate citations for overlapping facts. Deferred pending exact source and rights clearance.",
}

PENDING_RIGHTS = "unresolved"
SCOPE_EXCLUDED = "excluded_from_v2_scope"
DEPLOYMENT_GATE = "pending_ENSIA_access_storage_and_return_verification"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def workbook_evidence(path):
    if path.endswith("DZ-NOM-2026-10.xlsx"):
        return WORKBOOK_EVIDENCE["nomenclature_2026_10"]
    if path.endswith(("DZ-NOM-NONRENOUV.xlsx", "DZ-NOM-RETRAIT.xlsx")):
        return WORKBOOK_EVIDENCE["standalone_status"]
    if "/history/" in path:
        return WORKBOOK_EVIDENCE["historical_registry"]
    if "/registrations_by_year/" in path:
        return WORKBOOK_EVIDENCE["annual_registration"]
    return WORKBOOK_EVIDENCE["availability"]


def priority_review(row, audit, alternatives):
    line = row["evidence"]["audit_csv_line"]
    group = audit["source_group"]
    path = row["relative_path"]
    specialty, topic, note = TOPICS[group]
    if group == "ESH" and line != 176:
        topic = None
    if group == "SIGN":
        topic = "SIGN 159" if line in (317, 324) else "SIGN 155"
    if group == "KDIGO" and ("Anemia" in row["title"] or line in (303, 304)):
        topic = None
    if group == "IDSA" and not 256 <= line <= 272:
        note = "Identify the exact item and publisher-specific permission independently of the SAB package."
    reasons = row["reasons"]
    classification = "permission_unresolved"
    findings = []
    if group in ("GINA", "GOLD") or group == "IDSA" and 256 <= line <= 272:
        classification = "explicit_restriction"
    elif line in (76, 294, 317, 318, 324, 325):
        classification = "rights_reserved" if line == 76 else "no_derivatives_conditions"
    if "source_or_edition_unverified" in reasons:
        findings.append("Exact source, edition or translation evidence is incomplete.")
    if "historical_edition" in reasons:
        findings.append("Held as a dated edition or source communication.")
    if row["technical_state"] == "encrypted":
        findings.append("Encrypted acquisition held under existing intake policy.")
    if row["technical_state"] == "corrupt":
        findings.append("Acquisition is HTML rather than a usable PDF.")
    if row["baseline_matches"]:
        findings.append("Phase 1 baseline matches retained, including exact bytes where recorded.")
    if row["relationships"]:
        findings.append("Companion, translation, duplicate or version relationship retained from Phase 1.")
    if line == 181:
        findings.append("Phase 1 byte match identifies the ESH-hosted 2018 slide deck. Licence to repurpose slide content remains unresolved.")
    return {
        "specialty": specialty,
        "rights_finding": classification,
        "review": " ".join([note, *findings]),
        "decision_reasons": reasons,
        "alternative_dois": [a["doi"] for a in alternatives if a["topic"] == topic],
        "evidence_urls": list(dict.fromkeys([*row["rights"]["evidence_urls"],
            *FAMILY_EVIDENCE.get(group, []),
            *[u for u in (row["source"]["official_url"], row["source"]["acquisition_url"]) if u]])),
    }


def new_candidate(spec):
    path = phase1.ROOTS[PROF] / spec["path"]
    phase1.require(path.stat().st_size == spec["bytes"] and phase1.digest(path) == spec["sha256"],
                   f"New acquisition differs from reviewed bytes: {path}")
    key = phase1.candidate_id("prof_resources", spec["path"])
    cc = spec["license"]
    license_url = f"https://creativecommons.org/licenses/{cc.lower()}/4.0/"
    local = "allowed_private_noncommercial" if cc == "BY-NC" else "allowed_with_attribution"
    distribute = "conditional_noncommercial_with_attribution" if cc == "BY-NC" else "conditional_with_attribution"
    rights = {
        "local_extraction": local, "local_embedding": local, "external_embedding": SCOPE_EXCLUDED,
        "rag_retrieval": "hold_pending_audience_rights_and_clinical_review",
        "team_source_distribution": distribute + "_and_third_party_review",
        "team_derivatives_distribution": distribute + "_change_notice_and_third_party_review",
        "basis": f"Version of record licensed CC {cc} 4.0. Apply credit, licence link, change notices and third-party exclusions as applicable.",
        "license_code": f"CC-{cc}-4.0", "license_url": license_url,
        "evidence_urls": [spec["rights_url"], spec["official_url"], license_url],
    }
    return {
        "candidate_id": key, "category": PROF, "collection_folder": "prof_resources",
        "file_type": "pdf", "relative_path": spec["path"], "sha256": spec["sha256"],
        "bytes": spec["bytes"], "physical_pages": spec["pages"], "title": spec["title"],
        "title_state": "publisher_version_of_record", "language": spec["language"],
        "language_state": "publisher_record", "technical_state": "readable",
        "clinical_relevance": "clinical topical alternative", "content_type": "direct_guideline_candidate",
        "disposition": "eligible_pdf_delta", "clinical_review": "not_assessed",
        "retrieval_eligible": False, "treatment_guidance_eligible": False,
        "rights": rights, "baseline_matches": [], "relationships": [], "reasons": [],
        "evidence": {"source": "Phase 1B publisher review", "doi": spec["doi"],
                     "rights_url": spec["rights_url"], "audit_csv_line": None},
        "source": {"issuer": spec["issuer"], "official_url": spec["official_url"],
                   "acquisition_url": spec["acquisition_url"], "publication_date": spec["date"],
                   "applicability": spec["scope"], "geography": spec["geography"],
                   "publisher_status": "issued",
                   "evidence_level": "licensed_publisher_rendition_from_society_copy"
                       if spec["topic"] == "SIGN 155" else "publisher_or_nlm_version_of_record"},
        "phase1b_specialty": spec["specialty"],
        "phase1b_source_category": "professional society guideline or consensus",
        "phase1b_topic": spec["topic"],
        "pilot": {"pages": [1, 2], "checks": ["Verify Spanish accents and reading order. Match the DOI, headings and table or figure callouts to physical pages."]}
                 if spec["language"] == "es" else None,
    }


def new_inventory(row, spec):
    rights = {key: row["rights"][key] for key in ("license_code", "license_url")}
    rights.update(use_status="unknown", external_embedding_status="restricted",
                  evidence_note=row["rights"]["basis"], evidence_url=spec["rights_url"])
    observed = dict(sha256=row["sha256"], bytes=row["bytes"], pages=row["physical_pages"], media_type="application/pdf")
    geography = spec["geography"]
    applicability = {"geography": "unknown", "scope_text": spec["scope"]}
    if geography == "global":
        applicability["geography"] = "global"
    elif geography and len(geography) == 2:
        applicability.update(geography="country_list", countries=[geography])
    meta = {
        "schema_version": 1, "record_id": row["candidate_id"], "title": row["title"],
        "categories": [PROF], "language": row["language"], "publisher_status": "issued",
        "issuer": {"name": spec["issuer"], "kind": "professional_body"},
        "document_type": spec["document_type"], "publication_date": spec["date"],
        "official_url": spec["official_url"], "authority": "international_reference",
        "applicability": applicability, "reuse": rights, "intake_review": "pending",
        "identifiers": [{"scheme": "doi", "scope": "revision", "value": spec["doi"],
                         "verified": True, "evidence": spec["official_url"]}],
        "assets": [{"path": row["relative_path"], "role": "primary", "observed": observed,
                    "reuse": rights, "acquisition": {"requested_url": spec["acquisition_url"]}}],
        "evidence": [{"field": "publisher", "locator": spec["official_url"], "note": spec["scope"]},
                     {"field": "rights", "locator": spec["rights_url"]}],
        "adapter_context": {"phase": "V2 Phase 1B", "use_permissions": row["rights"],
                            "topic": spec["topic"], "specialty": spec["specialty"]},
    }
    normalized, diagnostics = phase1.validate(meta)
    phase1.require(normalized is not None and not any(d["severity"] == "error" for d in diagnostics), str(diagnostics))
    identity = phase1.identity(normalized)
    return {"collection": PROF, "metadata": normalized, "original_metadata": meta,
            "source": f"v2:{phase1.ROOTS[PROF] / row['relative_path']}", "validation_state": "valid",
            "classification": phase1.classify(normalized), "identity_key": identity,
            "revision_key": phase1.revision(normalized, identity),
            "observations": {row["relative_path"]: observed}, "clinical_review": "not_assessed",
            "treatment_guidance_eligible": False}


def rights_matrix(row):
    rights = row["rights"]
    delta = row["disposition"] == "eligible_pdf_delta"
    row_rights = row.get("phase1b_review", {})
    explicit = row_rights.get("rights_finding") == "explicit_restriction"
    if delta:
        source = "conditional_source_rights"
        if row["evidence"]["audit_csv_line"] in (34, 35):
            source = "conditional_WHO_owned_material_and_scope_confirmation"
        storage = DEPLOYMENT_GATE
        processing = "conditional_private_academic"
        model = "conditional_local_noncommercial_E5"
    elif row["file_type"] == "xlsx":
        source = storage = processing = model = "outside_HPC_workbook_lane"
    elif explicit:
        source = storage = processing = model = "held_source_restriction"
    else:
        source = storage = processing = model = "held_not_in_delta"
    return {
        "candidate_id": row["candidate_id"], "asset": row["relative_path"], "disposition": row["disposition"],
        "private_local_processing": rights["local_extraction"], "private_local_embedding": rights["local_embedding"],
        "hpc_transfer_source_rights": source, "hpc_storage_and_access": storage,
        "private_academic_hpc_processing": processing, "local_open_source_model_on_hpc": model,
        "external_commercial_embedding_api": SCOPE_EXCLUDED,
        "source_external_embedding_rights": rights["external_embedding"],
        "original_distribution": rights["team_source_distribution"],
        "generated_artifact_distribution": rights["team_derivatives_distribution"],
        "hpc_return_of_artifacts": DEPLOYMENT_GATE if delta else processing,
        "rag_retrieval": rights["rag_retrieval"], "transfer_ready": False, "release_eligible": False,
        "rights_evidence": " | ".join(dict.fromkeys([
            *rights["evidence_urls"], *row_rights.get("evidence_urls", []),
        ])),
    }


def build_selection(label, original_plan, by_id, inventories, pilot=False):
    plan = OUTPUT / f"{label}-plan.json"
    path = OUTPUT / f"{label}-selection.json"
    for item in original_plan["assets"]:
        row = by_id[item["record_id"]]
        eligible = bool(row["pilot"]) if pilot else row["disposition"] == "eligible_pdf_delta"
        item["technical_extraction_eligible"] = eligible
        item["exclusion_or_hold_reason"] = "|".join(row["reasons"]) or "outside_pilot_sample"
    selected = [item for item in original_plan["assets"] if item["technical_extraction_eligible"]]
    original_plan["summary"] = {"technical_extraction_eligible": len(selected),
                                "technical_extraction_eligible_pages": sum(item["pages"] for item in selected)}
    phase1.write_json(plan, original_plan)
    manifest = phase1.build_selection_manifest(plan, inventories, root=Path.cwd())
    manifest.update(v2_phase="1B", v2_load_authorized=False, v2_hpc_transfer_authorized=False,
                    v2_scope="future_private_noncommercial_V2_pilot" if pilot else "future_private_academic_V2_delta")
    filters = []
    for item in manifest["eligible_assets"]:
        row = by_id[item["record_id"]]
        item.update(v2_rights=row["rights"], v2_pilot_only=row["disposition"] == "pilot_only",
                    v2_evidence_group=row["source"].get("evidence_group") or item["record_id"],
                    v2_hpc=rights_matrix(row), retrieval_eligible=False, treatment_guidance_eligible=False)
        if pilot:
            item["v2_sample"] = row["pilot"]
            filters.append(f'{item["asset_key"]}:{",".join(map(str, row["pilot"]["pages"]))}')
    if pilot:
        manifest["v2_extract_args"] = ["--selection-manifest", str(path),
            *[arg for spec in filters for arg in ("--pages", spec)], "--output", str(OUTPUT.parent / "phase2/pdf-pilot")]
    phase1.require({item["record_id"] for item in manifest["eligible_assets"]} ==
                   {item["record_id"] for item in selected}, f"Selection drift: {label}")
    phase1.require(len(manifest["eligible_assets"] + manifest["excluded_assets"]) == len(original_plan["assets"]),
                   f"Candidate coverage mismatch: {label}")
    phase1.write_json(path, manifest)
    report = phase1.verify_manifest_assets(path, root=Path.cwd())
    targets, _, _ = phase1.select_from_manifest(path, [], filters, root=Path.cwd())
    phase1.require(report["ok"] and len(targets) == len(selected), str(report))
    for target in targets:
        row = by_id[target.record_id]
        expected = row["pilot"]["pages"] if pilot else range(1, row["physical_pages"] + 1)
        phase1.require(list(target.selected_pages) == list(expected), f"Page selection drift: {target.record_id}")
    phase1.check_inventory_bundle(manifest["eligible_assets"], inventories)
    return {**report, "physical_pages_selected": sum(len(a.selected_pages) for a in targets)}


def coverage(rows, key):
    counts = Counter((row[key], row["disposition"]) for row in rows)
    return {k: {state: n for (value, state), n in sorted(counts.items()) if value == k}
            for k in sorted({value for value, _ in counts})}


def check_hpc_paths():
    source = OUTPUT / "pdf-delta-selection.json"
    roots = {collection: f"raw/{collection}" for collection in phase1.ROOTS}
    with TemporaryDirectory() as scratch:
        rebased = rebase_selection_manifest(source, Path(scratch) / "metadata-only.json", roots, inventories={})
    assets = rebased["eligible_assets"]
    keys = ("asset_key", "record_id", "sha256", "bytes", "pages")
    original = read_json(source)["eligible_assets"]
    phase1.require([tuple(a[key] for key in keys) for a in assets] ==
                   [tuple(a[key] for key in keys) for a in original], "HPC rebase changed asset identity")
    phase1.require(all(a["collection_root"] == roots[a["collection"]] for a in assets),
                   "HPC rebase failed to set a portable root")
    return {"assets_rebased": len(assets), "identities_preserved": True, "transfer_authorized": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", type=Path, required=True)
    args = parser.parse_args()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    existing = phase1.read_jsonl(FROZEN / "candidate-disposition.jsonl")
    originals = {row["candidate_id"]: row["disposition"] for row in existing}
    audit = phase1.read_csv(args.audit / "file-inventory.csv")
    specs = read_json(SOURCE_EVIDENCE)
    priority = []
    for row in existing:
        line = row["evidence"]["audit_csv_line"]
        entry = audit[line - 2]
        phase1.require((entry["sha256"], entry["relative_path"]) == (row["sha256"], row["relative_path"]),
                       f"Frozen audit mismatch: {line}")
        group = entry["source_group"]
        is_priority = group in TOPICS and entry["v2_relevance"].startswith(("clinical candidate", "older international guideline"))
        if is_priority:
            row["phase1b_review"] = priority_review(row, entry, specs)
            priority.append(row)
        elif group in TOPICS and (
            row["content_type"] in ("clinical_support_or_annex", "tracked_changes", "clinical_draft_or_proposal")
            or group == "IDSA" and 256 <= line <= 272
        ):
            row["phase1b_review"] = priority_review(row, entry, specs)
        if line in (31, 32, 33, 36):
            row["phase1b_review"] = {
                "rights_finding": "explicit_restriction" if line != 36 else "rights_reserved",
                "review": row["rights"]["basis"],
                "evidence_urls": row["rights"]["evidence_urls"],
            }
        if row["technical_state"] == "corrupt" and group == "SPILF":
            row["phase1b_review"] = {
                "rights_finding": "permission_unresolved",
                "review": "The travel recommendations path contains HTML. Obtain the authorized current document from the publisher and verify scope and rights before selection.",
                "evidence_urls": [entry["manifest_url"]] if entry["manifest_url"] else [],
            }
        row["phase1b_specialty"] = TOPICS[group][0] if group in TOPICS else "Other or unclassified"
        row["phase1b_source_category"] = f"Professional harvest: {group}" if row["category"] == PROF and group else row["category"]
        if row["category"] == PHARMA:
            row["phase1b_specialty"] = "Pharmaceutical formulary and regulation"
            row["phase1b_source_category"] = "WHO publication" if row["relative_path"].startswith("international/who/") else (
                "Algerian government source" if group == "algeria" else "Other pharmaceutical source")
        if line == 35:
            row["phase1b_specialty"] = "Pediatrics"
        if line == 194:
            row.update(disposition="eligible_pdf_delta", reasons=[],
                       phase1b_source_category="professional society guideline or consensus",
                       phase1b_scope="Full four-page diagnostic-definition consensus, contextual; associated 2024 management statement stays separate.")
        if row["file_type"] == "xlsx":
            row["phase1b_review"] = {
                "rights_finding": "unresolved_compilation_and_edition",
                "review": workbook_evidence(row["relative_path"]),
                "evidence_urls": list(dict.fromkeys([
                    MINISTRY_INDEX, MINISTRY_GUIDE, ANPP_STATUS_GUIDE, ORDINANCE,
                    *row["rights"]["evidence_urls"],
                ])),
            }
    phase1.require(len(priority) == 81, "Priority cohort count differs from frozen audit")

    additions = [new_candidate(spec) for spec in specs]
    for row, spec in zip(additions, specs, strict=True):
        related = [r["candidate_id"] for r in priority if spec["doi"] in r["phase1b_review"]["alternative_dois"]]
        row["phase1b_related_topic_candidates"] = related
    pdf_rows = [row for row in existing + additions if row["file_type"] == "pdf"]
    by_id = {row["candidate_id"]: row for row in pdf_rows}
    phase1.require(len(by_id) == len(pdf_rows), "Duplicate candidate IDs")
    initial_hashes = {row["sha256"] for row in existing}
    baseline_hashes, _, _, v1_entries, verified_ids, uris = phase1.baseline_index(OUTPUT)
    phase1.require(all(r["sha256"] not in baseline_hashes and r["sha256"] not in initial_hashes for r in additions),
                   "New source duplicates baseline or audit bytes")

    entries = []
    inventories = {}
    for col in (PHARMA, PROF):
        path = OUTPUT / f"{col}.inventory.jsonl"
        rows = phase1.read_jsonl(FROZEN / path.name)
        for inventory in rows:
            row = by_id[inventory["metadata"]["record_id"]]
            if row.get("phase1b_scope"):
                for key in ("metadata", "original_metadata"):
                    inventory[key]["applicability"]["scope_text"] = row["phase1b_scope"]
                    inventory[key]["adapter_context"]["phase"] = "V2 Phase 1B"
                    inventory[key]["adapter_context"]["disposition"] = row["disposition"]
        if col == PROF:
            rows.extend(new_inventory(row, spec) for row, spec in zip(additions, specs, strict=True))
        phase1.write_jsonl(path, rows)
        phase1.write_jsonl(OUTPUT / f"{col}.canonical.jsonl", [r["original_metadata"] for r in rows])
        inventories[col] = path
        entries.extend(rows)

    plan = read_json(FROZEN / "pdf-delta-plan.json")
    for row in additions:
        plan["assets"].append(dict(collection=PROF, record_id=row["candidate_id"], asset_path=row["relative_path"],
            asset_role="primary", sha256=row["sha256"], bytes=row["bytes"], pages=row["physical_pages"],
            language=row["language"], v1_scope_bucket="v2_private_extraction"))
    delta_verification = build_selection("pdf-delta", plan, by_id, inventories)
    pilot_verification = build_selection("pdf-pilot", plan, by_id, inventories, pilot=True)
    for name in ("baseline-sources.jsonl", "baseline-registry.json"):
        (OUTPUT / name).write_bytes((FROZEN / name).read_bytes())
    reconcile = phase1.validate_reconciliation(OUTPUT, entries, v1_entries, verified_ids, uris)

    workbooks = phase1.read_jsonl(FROZEN / "pharma-workbook-inventory.jsonl")
    all_rows = {r["candidate_id"]: r for r in existing + additions}
    workbook_selection = read_json(FROZEN / "pharma-workbook-selection.json")
    for row in workbooks:
        row["phase1b_review"] = all_rows[row["candidate_id"]]["phase1b_review"]
        row["academic_authorization"] = OWNER_DECLARATION
    for row in workbook_selection["planned_pilot_workbooks"]:
        row["phase1b_review"] = all_rows[row["candidate_id"]]["phase1b_review"]
        row["previous_status"] = row["status"]
        row["status"] = "selected_for_local_staging"
    workbook_selection.update(
        v2_phase="1B", processing_location="private_local_academic_staging",
        academic_authorization=OWNER_DECLARATION,
        executable_workbooks=[row["candidate_id"] for row in workbooks
                              if not all_rows[row["candidate_id"]].get("concrete_processing_restriction")],
        excluded_or_deferred=[row["candidate_id"] for row in workbooks
                             if all_rows[row["candidate_id"]].get("concrete_processing_restriction")],
        required_evidence=["Exact workbook identity, worksheet headers and observation provenance"],
    )
    phase1.write_json(OUTPUT / "pharma-workbook-selection.json", workbook_selection)
    phase1.write_jsonl(OUTPUT / "pharma-workbook-inventory.jsonl", workbooks)

    phase1.write_jsonl(OUTPUT / "candidate-disposition.jsonl", existing + additions)
    phase1.write_jsonl(OUTPUT / "priority-clinical-review.jsonl", priority)
    write_csv(OUTPUT / "priority-clinical-review.csv", [{
        "audit_line": row["evidence"]["audit_csv_line"], "asset": row["relative_path"], "title": row["title"],
        "specialty": row["phase1b_specialty"], "language": row["language"], "pages": row["physical_pages"],
        "rights_finding": row["phase1b_review"]["rights_finding"],
        "phase1_reasons": " | ".join(row["reasons"]), "review": row["phase1b_review"]["review"],
        "alternative_dois": " | ".join(row["phase1b_review"]["alternative_dois"]),
        "evidence_urls": " | ".join(row["phase1b_review"]["evidence_urls"]),
    } for row in priority])
    matrix = [rights_matrix(row) for row in existing + additions]
    write_csv(OUTPUT / "hpc-eligibility-matrix.csv", matrix)
    provisional = [row for row in matrix if row["private_academic_hpc_processing"] == "conditional_private_academic"]
    phase1.write_json(OUTPUT / "hpc-transfer-eligibility.json",
        {"phase": "1B", "transfer_authorized": False, "transfer_ready_assets": [],
         "pending_hpc_preflight": provisional, "source_selection": str(OUTPUT / "pdf-delta-selection.json")})
    selected = [r for r in pdf_rows if r["disposition"] == "eligible_pdf_delta"]
    baseline = [r for r in existing if originals[r["candidate_id"]] == "eligible_pdf_delta"]
    phase1.write_json(OUTPUT / "coverage.json", {
        "original_pdf_paths": len(pdf_rows) - len(additions), "newly_acquired_pdf_paths": len(additions),
        "pdf_paths_reviewed": len(pdf_rows), "phase1_delta": metrics(baseline), "phase1b_delta": metrics(selected),
        "priority_clinical_audit_cohort": metrics(priority),
        "priority_rights_findings": dict(Counter(r["phase1b_review"]["rights_finding"] for r in priority)),
        "priority_originals_selected": sum(r["disposition"] == "eligible_pdf_delta" for r in priority),
        "pdf_inventory_by_language_and_disposition": coverage(pdf_rows, "language"),
        "pdf_inventory_by_specialty_and_disposition": coverage(pdf_rows, "phase1b_specialty"),
        "pdf_inventory_by_source_and_disposition": coverage(pdf_rows, "phase1b_source_category"),
        "hpc_provisional_assets": len(provisional), "hpc_transfer_ready_assets": 0,
        "workbooks": {"audited": len(workbooks), "sheets": sum(len(r["sheets"]) for r in workbooks),
                      "record_like_rows": sum(s["counts"]["record_like_rows"] for r in workbooks for s in r["sheets"]),
                      "executable": len(workbook_selection["executable_workbooks"])},
    })
    phase1.write_json(OUTPUT / "validation.json", {
        "delta": delta_verification, "pilot": pilot_verification, "reconciliation": reconcile,
        "hpc_metadata_only_rebase": check_hpc_paths(),
        "independent_workbook_profiles_reused": len(workbooks), "priority_records_reviewed": len(priority),
        "transfer_authorized": False, "baseline_comparison": "frozen Phase 1 registry and V1 inventories",
    })


def metrics(rows):
    return {
        "assets": len(rows), "physical_pages": sum(r["physical_pages"] or 0 for r in rows),
        "by_specialty": dict(Counter(r["phase1b_specialty"] for r in rows)),
        "by_source_category": dict(Counter(r["phase1b_source_category"] for r in rows)),
        "by_repository_collection": dict(Counter(r["category"] for r in rows)),
        "by_language": dict(Counter(r["language"] for r in rows)),
    }


if __name__ == "__main__":
    main()
