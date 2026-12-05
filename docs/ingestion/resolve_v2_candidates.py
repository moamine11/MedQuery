"""Create Phase 1 manifests from the frozen audit and reviewed publisher evidence."""

import argparse
from collections import Counter, defaultdict
import csv
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re

from ingestion.academic_policy import OWNER_DECLARATION, valid_restriction
from ingestion.extraction.selection import (
    build_selection_manifest,
    read_jsonl,
    select_from_manifest,
    verify_manifest_assets,
)
from ingestion.intake import asset_parts, open_local
from ingestion.metadata import classify, text_key, validate
from ingestion.reconciliation import identity, reconcile, revision, verified_ids
from ingestion.storage import (
    _derive_identity_key,
    _derive_revision_key,
    _derive_source_key,
    _portable_uri,
    load_inventory_records,
)

RAW = Path("data/raw")
V1 = Path("data/ingestion")
PHARMA_ROOT = "4.Pharmaceutical Formularies & National Drug Formularies"
PHARMA = "pharmaceutical_formularies"
PROF = "therapeutic_guidelines"
ROOTS = {PHARMA: RAW / PHARMA_ROOT, PROF: RAW / "prof_resources"}
REVIEW_DATE = "2026-12-01"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def write_json(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_jsonl(path, rows):
    with path.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def candidate_id(folder, path):
    key = sha256(f"{folder}\0{path}".encode()).hexdigest()
    return f"MQ-V2-{key}"


def baseline_index(out):
    """Use all historical inventory views, including the same-category V1 root."""
    inventory_files = sorted(
        p for p in V1.rglob("inventory.jsonl") if {"setup", "v2"}.isdisjoint(p.parts)
    )
    selection_files = sorted(
        p for p in V1.rglob("extraction_selection_manifest.json") if "v2" not in p.parts
    )
    file_inventories = sorted(
        p for p in V1.rglob("files.jsonl") if {"setup", "v2"}.isdisjoint(p.parts)
    )
    asset_inventories = [
        V1 / "current_state_audit/document_inventory.csv",
        V1 / "integration/excluded_held_inventory.csv",
        V1 / "phase9/transfer/transfer_inventory.csv",
        V1 / "phase10/private_sharing_inventory.csv",
    ]
    canonical_inputs = sorted((V1 / "integration").glob("collection*_manifest.jsonl"))
    require(inventory_files and selection_files and canonical_inputs, "Missing baseline inputs")
    hashes = defaultdict(set)
    ids = set()
    entries = {}
    manifest_uris = set()
    verified_identifiers = set()

    def add_hash(sha, source, path, record_id=""):
        if sha:
            hashes[sha].add((str(source), path, record_id))

    def register_ids(meta):
        record_id = meta.get("record_id", "")
        if record_id:
            ids.add(record_id)
        if meta.get("issuer") and meta.get("assets"):
            verified_identifiers.update(verified_ids(meta, include_primary_asset=True))
        return record_id

    for path in inventory_files:
        for item in read_jsonl(path):
            meta = item.get("metadata") or item.get("original_metadata") or item
            record_id = register_ids(meta)
            for name, obs in item.get("observations", {}).items():
                add_hash(obs.get("sha256"), path, name, record_id)
            for asset in meta.get("assets", []):
                add_hash(asset.get("observed", {}).get("sha256"), path, asset.get("path"), record_id)
            if item.get("metadata") and meta.get("issuer"):
                key = (item["collection"], record_id, json.dumps(meta, sort_keys=True))
                entries.setdefault(key, {**item, "source": str(path)})

    for path in canonical_inputs:
        for meta in read_jsonl(path):
            record_id = register_ids(meta)
            for asset in meta.get("assets", []):
                add_hash(asset.get("observed", {}).get("sha256"), path, asset["path"], record_id)

    for path in file_inventories:
        for item in read_jsonl(path):
            add_hash(item.get("observed", {}).get("sha256"), path, item["path"])

    for path in asset_inventories:
        for row in read_csv(path):
            record_id = row.get("record_id") or row.get("record_id_or_key") or ""
            add_hash(row.get("sha256"), path, row.get("asset_path") or row["rel_path"], record_id)
            if record_id:
                ids.add(record_id)

    finalized = V1 / "phase9/results/manifests/extraction_selection_manifest.json"
    selected = {}
    for path in selection_files:
        manifest = json.loads(path.read_text())
        for key in ("eligible_assets", "excluded_assets"):
            for row in manifest[key]:
                ids.add(row["record_id"])
                add_hash(row["sha256"], path, row["asset_path"], row["record_id"])
                manifest_uris.add(_portable_uri(row["collection"], row["asset_path"]))
                if path == finalized and key == "eligible_assets":
                    selected[row["sha256"]] = row["record_id"]
    require(len(selected) == 98, "Finalized V1 selection changed")

    legacy_files = []
    for root in sorted(set(RAW.iterdir()) - set(ROOTS.values())):
        for path in sorted(root.rglob("*")):
            if path.is_file() and path.suffix.casefold() in {".pdf", ".xlsx", ".xls", ".html"}:
                sha = digest(path)
                add_hash(sha, "legacy_raw", str(path))
                legacy_files.append((str(path), sha))
    immutable_inputs = inventory_files + selection_files + canonical_inputs + file_inventories + asset_inventories
    write_json(out / "baseline-inputs.json", {
        "inputs": {str(path): digest(path) for path in immutable_inputs},
        "finalized_selected_assets": len(selected),
        "legacy_raw_files": dict(legacy_files),
        "distinct_asset_hashes": len(hashes),
        "distinct_record_ids": len(ids),
        "distinct_metadata_snapshots": len(entries),
    })
    return hashes, selected, ids, entries.values(), verified_identifiers, manifest_uris


TYPES = {
    "direct_guideline_candidate": "clinical_guideline",
    "clinical_support_or_annex": "supplement",
    "clinical_draft_or_proposal": "other",
    "patient_or_education": "educational_material",
    "national_essential_medicines_list": "regulatory_text",
    "who_model_essential_medicines_list": "formulary",
    "who_model_paediatric_formulary": "formulary",
    "international_formulary": "formulary",
    "regulatory_policy_or_cnas_context": "administrative_text",
    "administration_publicity_methodology": "administrative_text",
    "collection_audit": "administrative_text",
    "identity_review": "unknown",
}


def language_hint(row):
    name = row["relative_path"].rsplit("/", 1)[-1]
    for marker, tag in (
        ("french", "fr"), ("spanish", "es"), ("turkish", "tr"), ("vietnamese", "vi"),
        ("korean", "ko"), ("mandarin", "zh"), ("chinese", "zh"), ("romanian", "ro"),
        ("russian", "ru"), ("arabic", "ar"), ("english", "en"),
        ("-fr.pdf", "fr"), ("-ar.pdf", "ar"), ("-en.pdf", "en"), ("descargar", "es"),
    ):
        if marker in name.casefold():
            return tag
    if name.startswith("Клинические"):
        return "ru"
    if re.search("[ぁ-ヿ]", name):
        return "ja"
    if re.search("[一-鿿]", name):
        return "zh"
    if name.startswith("LINEE GUIDA"):
        return "it"
    if row["source_group"] in {"HAS", "SPILF"} or row["file_type"] == "xlsx":
        return "fr"
    sample = row["content_evidence"].casefold()
    if re.search(r"\b(the|and|with|guideline|copyright)\b", sample):
        return "en"
    return "und"


def dispositions(out, rows, review, hashes, selected, baseline_ids):
    endpoints = json.loads((out / "acquisition-endpoints.json").read_text())
    publisher_bytes = json.loads((out / "publisher-byte-checks.json").read_text())
    by_path = {f'{r["collection_folder"]}/{r["relative_path"]}': r for r in rows}
    require(len(by_path) == len(rows) == 356, "Frozen audit coverage changed")
    observed_paths = {
        path.relative_to(RAW).as_posix()
        for root in ROOTS.values() for path in root.rglob("*") if path.is_file()
    }
    require(observed_paths == set(by_path), "New source roots differ from the frozen audit file list")
    require(set(review["assets"]) <= set(by_path), "Publisher evidence has an unknown file")
    new_hashes = defaultdict(list)
    for path, row in by_path.items():
        new_hashes[row["sha256"]].append(path)

    result = []
    for line, row in enumerate(rows, start=2):
        folder, path = row["collection_folder"], row["relative_path"]
        collection = PHARMA if folder == PHARMA_ROOT else PROF
        qualified = f"{folder}/{path}"
        source = RAW / qualified
        parts = asset_parts(path)
        with open_local(RAW / folder, parts) as stream:
            size = stream.seek(0, 2)
            stream.seek(0)
            sha = file_digest(stream, "sha256").hexdigest()
        require((size, sha) == (int(row["bytes"]), row["sha256"]), f"Audit hash or size mismatch: {source}")
        rid = candidate_id(folder, path)
        require(rid not in baseline_ids, f"V1 record ID collision: {rid}")
        local_kind = row["content_type"]
        override = review["assets"].get(qualified, {})
        family = review["families"].get(row["source_group"], {})
        source_info = {
            "issuer": family.get("issuer"),
            "authority": "unverified_asset" if family else "unresolved",
            "publisher_reference": family.get("publisher_reference"),
            "official_url": None,
            "publication_date": None,
            "issue_date": None,
            "publisher_status": "unknown",
            "currency": row["edition_triage"],
            "geography": family.get("geography", "unknown"),
            "applicability": family.get("applicability", "Algerian applicability unverified"),
            "evidence_level": "acquisition_lead" if row["manifest_url"] else "local_audit",
            "acquisition_url": row["manifest_url"] or None,
            "acquisition_probe": endpoints.get(row["manifest_url"]),
            "acquisition_byte_check": publisher_bytes.get(row["manifest_url"]),
            **override.get("source", {}),
        }
        require(not row["manifest_url"] or source_info["acquisition_probe"],
                f"No acquisition URL check recorded: {source}")
        language = override.get("language", language_hint(row))
        rights = {
            "local_extraction": "unresolved",
            "local_embedding": "unresolved",
            "external_embedding": "unresolved",
            "rag_retrieval": "unresolved",
            "team_source_distribution": "unresolved",
            "team_derivatives_distribution": "unresolved",
            "basis": row["rights_notice_cue"] or "No purpose-specific grant established in audit evidence.",
            "evidence_urls": [],
            **family.get("rights", {}),
            **override.get("rights", {}),
        }
        role = override.get("content_type", local_kind)
        group = sorted(new_hashes[sha])
        baseline_match = sorted(hashes.get(sha, ()))
        reasons = []
        if row["technical_state"] == "corrupt":
            reasons.append("invalid_pdf_signature")
        if row["technical_state"] == "encrypted_readable":
            reasons.append("encrypted_pdf")
        if baseline_match:
            reasons.append("v1_selected_exact_bytes" if sha in selected else "v1_inventory_or_raw_exact_bytes")
        if qualified != group[0]:
            reasons.append("duplicate_new_bytes")
        if role in {"clinical_draft_or_proposal", "tracked_changes"}:
            reasons.append("draft_or_tracked_changes")
        if role == "identity_review":
            reasons.append("unresolved_identity")
        if row["file_type"] == "xlsx":
            reasons.append("structured_workbook_lane")
        if role in {"unrelated_textbook", "administration_publicity_methodology", "collection_audit",
                    "collection_manifest", "patient_or_education", "regulatory_policy_or_cnas_context"}:
            reasons.append("outside_clinical_delta_scope")
        if role in {"clinical_support_or_annex", "summary_of_baseline"}:
            reasons.append("companion_or_overlapping_evidence")
        if override.get("historical") or (
            row["source_group"] in {"GOLD", "GINA"} and "older" in row["edition_triage"]
        ):
            reasons.append("historical_edition")
        if row["technical_state"] == "readable_warning" and not override.get("delta"):
            reasons.append("structure_warning_requires_review")
        restriction = rights.get("processing_restriction")
        concrete_restriction = valid_restriction(restriction)
        if concrete_restriction:
            reasons.append("rights_restricted")
        if source_info["evidence_level"] not in {"official_record_matches", "official_asset_hash_matches"}:
            reasons.append("source_or_edition_unverified")
        reasons.extend(override.get("reasons", []))

        delta, pilot = bool(override.get("delta")), override.get("pilot")
        if delta or pilot:
            allow = {"parallel_language_evidence", "pilot_reference_only"} if pilot and not delta else set()
            require(set(reasons) <= allow and row["technical_state"] == "readable",
                    f"Ineligible executable candidate {source}: {reasons}")
            require(not concrete_restriction, f"Concrete local processing restriction: {source}")
            require(language != "und" and source_info["official_url"] and source_info["authority"],
                    f"Missing verified metadata: {source}")
            require(source_info["evidence_level"] != "official_asset_hash_matches" or
                    (source_info["acquisition_byte_check"] or {}).get("matches_local_sha256"),
                    f"Missing publisher byte evidence: {source}")
        disposition = "eligible_pdf_delta" if delta else ("pilot_only" if pilot else "excluded_or_held")
        if row["file_type"] == "xlsx":
            disposition = "structured_pilot_selected" if override.get("structured_pilot") else "structured_selected"
        elif not reasons and not (delta or pilot):
            reasons.append("not_in_reviewed_clinical_delta")

        relations = []
        for relation in override.get("relations", []):
            target = relation["target"]
            require(target in by_path or target.startswith("v1:") or target.startswith("publisher:"),
                    f"Unknown relationship endpoint: {target}")
            relations.append({
                **relation,
                "target_id": candidate_id(*target.split("/", 1)) if target in by_path else target,
            })
        if baseline_match:
            for target in sorted({m[2] for m in baseline_match if m[2] and m[2] in baseline_ids}):
                relations.append({"type": "exact_bytes", "target_id": f"v1:{target}",
                                  "evidence": "Verified local SHA-256 equals indexed V1 digest."})
        for peer in group:
            if peer != qualified:
                relations.append({"type": "exact_bytes", "target_id": candidate_id(*peer.split("/", 1)),
                                  "evidence": "Verified local SHA-256 equals peer digest."})
        result.append({
            "candidate_id": rid, "category": collection, "collection_folder": folder,
            "relative_path": path, "file_type": row["file_type"], "sha256": sha, "bytes": size,
            "physical_pages": int(row["pages"]) if row["pages"] else None,
            "technical_state": row["technical_state"], "quality_evidence": {
                k: row[k] for k in ("probe_detail", "encryption_detail", "sample_text_chars", "file_format_evidence")
            },
            "title": override.get("title") or row["manifest_title"] or Path(path).stem,
            "title_state": "reviewed" if override.get("title") else "acquisition_label",
            "language": language, "language_state": override.get("language_state", "audit_hint" if language != "und" else "unknown"),
            "content_type": role, "clinical_relevance": override.get("scope", row["v2_relevance"]),
            "source": source_info, "rights": rights, "disposition": disposition, "reasons": reasons,
            "academic_authorization": OWNER_DECLARATION, "concrete_processing_restriction": concrete_restriction,
            "clinical_review": "not_assessed", "treatment_guidance_eligible": False, "retrieval_eligible": False,
            "baseline_matches": [
                {"inventory": r[0], "asset_path": r[1], "record_id": r[2]} for r in baseline_match
            ],
            "relationships": relations,
            "evidence": {
                "audit_csv_line": line, "local_cover_summary": row["content_evidence"][:300],
                "audit_relationship_lead": row["relationship_candidate"],
                "audit_rights_notice": row["rights_notice_cue"],
                "audit_rights_evidence_excerpt": row["rights_evidence_sample"][:220],
                "audit_edition": row["edition_triage"], "professional_csv_record": row["prof_csv_record"],
                "review_note": override.get("note"),
            },
            "pilot": pilot, "structured_pilot": override.get("structured_pilot"),
        })
    require(len({r["candidate_id"] for r in result}) == len(result), "V2 candidate ID collision")
    return result


def canonical(candidate, valid_pdf_targets=()):
    source = candidate["source"]
    verified = source["evidence_level"] in {"official_record_matches", "official_asset_hash_matches"}
    issuer = source["issuer"] or {"name": "Unresolved issuer", "kind": "unknown"}
    use = candidate["rights"]
    allowed = candidate["disposition"] in {"eligible_pdf_delta", "pilot_only"}
    rights = {
        "use_status": "restricted" if candidate.get("concrete_processing_restriction") else "unknown",
        "external_embedding_status": "restricted" if allowed or use["external_embedding"] == "permission_required" else "unknown",
        "evidence_note": use["basis"],
    }
    if use["evidence_urls"]:
        rights["evidence_url"] = use["evidence_urls"][0]
    for key in ("license_code", "license_url"):
        if use.get(key):
            rights[key] = use[key]
    applicability = {"geography": "unknown", "scope_text": source["applicability"]}
    if verified and source["geography"] == "global":
        applicability["geography"] = "global"
    if verified and len(source["geography"]) == 2:
        applicability.update(geography="country_list", countries=[source["geography"]])
    if source.get("population"):
        applicability.update(population="restricted", rules=[
            {"effect": "include", "population_label": source["population"]}
        ])
    observed = {"sha256": candidate["sha256"], "bytes": candidate["bytes"]}
    if candidate["physical_pages"]:
        observed["pages"] = candidate["physical_pages"]
    observed["media_type"] = (
        "text/html" if candidate["technical_state"] == "corrupt" else
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        if candidate["file_type"] == "xlsx" else "application/pdf"
    )
    asset = {"path": candidate["relative_path"], "role": "primary", "observed": observed, "reuse": rights}
    if valid_restriction(use.get("processing_restriction")):
        asset["processing_restrictions"] = [use["processing_restriction"]]
    if authorization := candidate.get("academic_authorization"):
        asset["academic_authorization"] = authorization
    if source["acquisition_url"]:
        asset["acquisition"] = {"requested_url": source["acquisition_url"],
                                "evidence_note": "Frozen acquisition CSV URL. See disposition for endpoint result."}
    relations = []
    canonical_relation_types = {"translation_of", "replaces", "supplement_to", "correction_of",
                                "summary_of", "co_publication_of", "adaptation_of", "related_to"}
    for relation in candidate["relationships"]:
        target = relation["target_id"]
        if relation["type"] not in canonical_relation_types or target.startswith("publisher:"):
            continue
        valid_target = target in valid_pdf_targets or target.startswith("v1:")
        if target.startswith("v1:"):
            target = f"{PROF}:{target.removeprefix('v1:')}"
        relations.append({
            "type": relation["type"], "target": target, "note": relation["evidence"],
            "state": ("verified" if valid_target and relation.get("status") == "verified"
                      and candidate["technical_state"] in {"readable", "readable_warning"}
                      else "candidate"),
        })
    record = {
        "schema_version": 1, "record_id": candidate["candidate_id"], "categories": [candidate["category"]],
        "title": candidate["title"], "language": candidate["language"], "issuer": issuer,
        "document_type": source.get("document_type") or TYPES.get(candidate["content_type"], "other"),
        "authority": source["authority"] if verified else "unknown",
        "publisher_status": source["publisher_status"], "applicability": applicability,
        "reuse": rights, "intake_review": "pending" if allowed else "hold", "assets": [asset],
        "evidence": [{"field": "audit", "locator": f'file-inventory.csv line {candidate["evidence"]["audit_csv_line"]}'}],
        "adapter_context": {"phase": "V2 Phase 1", "disposition": candidate["disposition"],
                            "use_permissions": use, "relationships": candidate["relationships"]},
    }
    if authorization:
        record["academic_authorization"] = authorization
    if relations:
        record["relations"] = relations
    for key in ("official_url", "publication_date", "edition", "identifiers", "content_languages"):
        if source.get(key):
            record[key] = source[key]
    if verified:
        for field, value in (("identity", source.get("work")), ("revision", source.get("edition"))):
            if value and issuer.get("key"):
                record[f"{field}_key"] = value
                record[f"{field}_evidence"] = source["evidence"]
        record["evidence"].append({"field": "publisher", "locator": source["official_url"],
                                   "note": source["evidence"]})
    elif source.get("publisher_reference"):
        record["evidence"].append({"field": "source_lead", "locator": source["publisher_reference"],
                                   "note": source.get("evidence", "Publisher-family reference. Verify exact asset.")})
    valid, diagnostics = validate(record)
    require(valid is not None and not any(x["severity"] == "error" for x in diagnostics),
            f'Invalid canonical metadata {candidate["relative_path"]}: {diagnostics}')
    return record, valid


def build_pdf_outputs(out, candidates):
    pdf = [r for r in candidates if r["file_type"] == "pdf"]
    valid_targets = {
        r["candidate_id"] for r in pdf if r["technical_state"] in {"readable", "readable_warning"}
    }
    inventories = {}
    entries = []
    for col, root in ROOTS.items():
        meta, validated = [], []
        for r in pdf:
            if r["category"] != col:
                continue
            canonical_record, normalized = canonical(r, valid_targets)
            meta.append(canonical_record)
            work = identity(normalized)
            validated.append({
                "collection": col, "metadata": normalized, "original_metadata": canonical_record,
                "source": f"v2:{root}/{r['relative_path']}",
                "validation_state": "valid" if r["technical_state"] in {"readable", "readable_warning"} else "invalid",
                "classification": classify(normalized), "identity_key": work,
                "revision_key": revision(normalized, work),
                "observations": {r["relative_path"]: normalized["assets"][0]["observed"]},
                "clinical_review": "not_assessed", "treatment_guidance_eligible": False,
            })
        write_jsonl(out / f"{col}.canonical.jsonl", meta)
        inventories[col] = out / f"{col}.inventory.jsonl"
        write_jsonl(inventories[col], validated)
        entries.extend(validated)

    for is_pilot in (False, True):
        label = "pdf-pilot" if is_pilot else "pdf-delta"
        plan_rows = []
        for r in pdf:
            eligible = bool(r["pilot"]) if is_pilot else r["disposition"] == "eligible_pdf_delta"
            plan_rows.append({
                "collection": r["category"], "record_id": r["candidate_id"], "asset_path": r["relative_path"],
                "asset_role": "primary", "sha256": r["sha256"], "bytes": r["bytes"], "pages": r["physical_pages"] or 0,
                "language": r["language"], "technical_extraction_eligible": eligible,
                "v1_scope_bucket": "v2_private_extraction",
                "exclusion_or_hold_reason": "|".join(r["reasons"]) or "outside_pilot_sample",
            })
        plan = out / f"{label}-plan.json"
        path = out / f"{label}-selection.json"
        write_json(plan, {"collection_roots": {k: str(v) for k, v in ROOTS.items()}, "assets": plan_rows,
                          "summary": {"technical_extraction_eligible": sum(x["technical_extraction_eligible"] for x in plan_rows),
                                      "technical_extraction_eligible_pages": sum(x["pages"] for x in plan_rows if x["technical_extraction_eligible"])}})
        selection = build_selection_manifest(plan, inventories, root=Path.cwd())
        selection["v2_scope"] = "private_noncommercial_local_extraction_and_local_embedding"
        selection["v2_load_authorized"] = False
        by_id = {r["candidate_id"]: r for r in pdf}
        executable = selection["eligible_assets"]
        require({i["record_id"] for i in executable} ==
                {r["record_id"] for r in plan_rows if r["technical_extraction_eligible"]},
                f"Pipeline selection dropped an expected asset: {label}")
        all_assets = executable + selection["excluded_assets"]
        require(len(all_assets) == len(pdf) and len({i["record_id"] for i in all_assets}) == len(pdf),
                f"Incorrect PDF coverage: {label}")
        for item in all_assets:
            candidate = by_id[item["record_id"]]
            require((item["sha256"], item["bytes"], item["pages"]) ==
                    (candidate["sha256"], candidate["bytes"], candidate["physical_pages"] or 0),
                    f"Selection observations disagree: {item['record_id']}")
        for item in executable:
            r = by_id[item["record_id"]]
            item["v2_rights"] = r["rights"]
            item["v2_evidence_group"] = r["source"].get("evidence_group") or item["record_id"]
            item["v2_pilot_only"] = r["disposition"] == "pilot_only"
            if is_pilot:
                item["v2_sample"] = r["pilot"]
        filters = ([f'{i["asset_key"]}:{",".join(map(str, i["v2_sample"]["pages"]))}' for i in executable]
                   if is_pilot else [])
        if is_pilot:
            selection["v2_extract_args"] = [
                "--selection-manifest", str(path),
                *[arg for spec in filters for arg in ("--pages", spec)],
                "--output", str(out.parent / "phase2" / "pdf-pilot"),
            ]
        write_json(path, selection)
        verification = verify_manifest_assets(path, root=Path.cwd())
        require(verification["ok"], f"PDF validation failed: {verification}")
        targets, _, _ = select_from_manifest(path, [], filters, root=Path.cwd())
        for target in targets:
            expected = (by_id[target.record_id]["pilot"]["pages"] if is_pilot else
                        list(range(1, by_id[target.record_id]["physical_pages"] + 1)))
            require(list(target.selected_pages) == expected, f"Physical page mismatch: {target.record_id}")
        check_inventory_bundle(executable, inventories)
        write_json(out / f"{label}-verification.json",
                   {**verification, "physical_pages_selected": sum(len(a.selected_pages) for a in targets)})
    return entries


def check_inventory_bundle(executable, inventories):
    by_record = load_inventory_records(inventories.values())
    keys = {r["asset_key"] for r in executable}
    groups = [r["v2_evidence_group"] for r in executable if not r["v2_pilot_only"]]
    require(len(keys) == len(executable), "Duplicate eligible asset key")
    require(len(groups) == len(set(groups)), "Duplicate evidence group in executable delta")
    for asset in executable:
        record = by_record[(asset["collection"], asset["record_id"])]
        require(record["validation_state"] == "valid", "Invalid executable inventory record")
        require({asset["primary_asset_key"], *asset["annex_asset_keys"]} <= keys,
                f"Incomplete required bundle: {asset['asset_key']}")


def build_workbooks(out, audit, candidates):
    profiles = defaultdict(list)
    for row in json.loads((audit / "pharma-workbook-profile.json").read_text(encoding="utf-8")):
        profiles[row["workbook"]].append(row)
    workbooks = [r for r in candidates if r["file_type"] == "xlsx"]
    require(set(profiles) == {r["relative_path"] for r in workbooks}, "Workbook profile coverage mismatch")
    by_path = {r["relative_path"]: r["candidate_id"] for r in workbooks}
    relationship_rows = read_csv(audit / "pharma-sheet-relationships.csv")
    inventory, planned = [], []
    for r in workbooks:
        path = r["relative_path"]
        canonical_record, _ = canonical(r)
        sheets = []
        for p in profiles[path]:
            name = p["sheet"]
            lower = name.casefold()
            role = ("temporary_suspension" if "suspension" in lower else
                    "non_renewal" if "renouvel" in lower else "withdrawal" if "retra" in lower else
                    "registration_activity" if "/registrations_by_year/" in path else
                    "availability_observation" if "/availability_observatory/" in path else "main_registry")
            sheets.append({
                "name": name, "state": p["sheet_state"], "role": role, "header_row": p["header_row"],
                "source_headers": [{"column": c["column"], "header": c["header"], "types": c["types"]}
                                   for c in p["columns"]],
                "last_nonempty_row": p["last_nonempty_row"],
                "masthead_evidence": p["pre_header_rows"],
                "counts": {k: v for k, v in p["row_identity_profile"].items() if not k.startswith("sample_")},
            })
        inventory.append({
            "metadata": canonical_record, "candidate_id": r["candidate_id"], "sha256": r["sha256"],
            "bytes": r["bytes"], "relative_path": path, "source": r["source"], "rights": r["rights"],
            "sheets": sheets, "disposition": r["disposition"],
            "relationships": [{**rel, "comparison_candidate_id": by_path[rel["comparison_workbook"]]}
                              for rel in relationship_rows if rel["source_workbook"] == path
                              and rel["comparison_workbook"] in by_path],
        })
        if r["structured_pilot"]:
            planned.append({
                "candidate_id": r["candidate_id"], "relative_path": path, "sha256": r["sha256"], "bytes": r["bytes"],
                "pilot_role": r["structured_pilot"], "status": "selected_for_local_staging", "reasons": r["reasons"],
                "sheets": [{"name": s["name"], "role": s["role"], "header_row": s["header_row"],
                            "expected_record_like_rows": s["counts"]["record_like_rows"]} for s in sheets],
            })
    require(len(inventory) == 22 and sum(len(x["sheets"]) for x in inventory) == 74, "Workbook count mismatch")
    require(sum(s["counts"]["record_like_rows"] for x in inventory for s in x["sheets"]) == 141367,
            "Workbook profile row count mismatch")
    require(len(planned) == 5 and sum(len(x["sheets"]) for x in planned) == 10, "Structured pilot coverage mismatch")
    for rel in relationship_rows:
        for prefix in ("source", "comparison"):
            workbook = rel[f"{prefix}_workbook"]
            sheet = rel[f"{prefix}_sheet"]
            require(any(p["sheet"] == sheet for p in profiles[workbook]),
                    f"Workbook relationship target missing: {workbook}/{sheet}")
    write_jsonl(out / "pharma-workbook-inventory.jsonl", inventory)
    write_json(out / "pharma-workbook-selection.json", {
        "schema_version": 1, "collection_root": str(ROOTS[PHARMA]),
        "academic_authorization": OWNER_DECLARATION,
        "executable_workbooks": [r["candidate_id"] for r in workbooks if not r["concrete_processing_restriction"]],
        "planned_pilot_workbooks": planned,
        "excluded_or_deferred": [r["candidate_id"] for r in workbooks if r["concrete_processing_restriction"]],
        "source_format": "xlsx", "citation_locator": ["sha256", "sheet_name", "physical_row", "column"],
        "release_eligible": False,
    })
    return inventory


def validate_reconciliation(out, pdf_entries, v1_entries, ids, uris):
    candidate_ids = {r["metadata"]["record_id"] for r in pdf_entries}
    review = [row for row in reconcile([*v1_entries, *pdf_entries])
              if any(item["record_id"] in candidate_ids for item in row["members"])]
    selection = json.loads((out / "pdf-delta-selection.json").read_text())["eligible_assets"]
    pilot_selection = json.loads((out / "pdf-pilot-selection.json").read_text())["eligible_assets"]
    executable = {row["record_id"] for row in selection + pilot_selection}
    matches = [row for row in review if any(x["record_id"] in executable for x in row["members"])]
    require(not any(x["kind"] in {"exact_bytes", "conflicting_identity_claims", "alternate_rendition_candidate",
                                   "bibliographic_match", "similar_bibliography"}
                    and any(m["record_id"] not in candidate_ids for m in x["members"]) for x in matches),
            f"Executable selection has an unexplained V1 bibliographic overlap: {matches}")
    unresolved = [x for x in review if x["members"][0]["record_id"] in candidate_ids
                  and x["kind"] in {"unresolved_verified_relationship", "relationship_cycle",
                                    "conflicting_relationship_targets"}]
    require(not unresolved, f"Unresolved verified relationship target: {unresolved}")
    write_jsonl(out / "cross-root-reconciliation.jsonl", review)

    sources = {r["source_key"]: r for r in read_jsonl(out / "baseline-sources.jsonl")}
    registry = json.loads((out / "baseline-registry.json").read_text())
    live_docs = {tuple(row[:3]) for row in registry["documents"]}
    live_versions = {tuple(row) for row in registry["versions"]}
    live_ids = {tuple(row) for row in registry["identifiers"]}
    documents, versions, new_identifiers = set(), set(), set()
    for entry in pdf_entries:
        meta = entry["metadata"]
        rid = meta["record_id"]
        if rid not in executable:
            continue
        issuer = meta["issuer"]
        key = _derive_source_key(issuer)
        if key in sources:
            existing = sources[key]
            require((issuer["name"], issuer["kind"]) == (existing["name"], existing["kind"]) and
                    issuer.get("homepage", existing["homepage_url"]) == existing["homepage_url"] and
                    issuer.get("country", existing["country_code"]) == existing["country_code"],
                    f"Upload would change V1 issuer metadata: {key}")
        col = entry["collection"]
        document = (key, _derive_identity_key(entry, col, rid), meta["language"])
        asset = meta["assets"][0]
        version = (*document, _derive_revision_key(entry, rid, asset["observed"]["sha256"]))
        require(document not in live_docs | documents and version not in live_versions | versions,
                f"V1 or V2 document/version collision: {rid}")
        require(_portable_uri(col, asset["path"]) not in uris, f"V1 asset URI collision: {rid}")
        for namespace, scheme, value, scope in verified_ids(meta, include_primary_asset=True):
            identifier = (namespace, scheme, value, scope)
            require(identifier not in ids and identifier not in new_identifiers and
                    (namespace, scheme, value) not in live_ids, f"Identifier collision: {identifier}")
            new_identifiers.add(identifier)
        documents.add(document)
        versions.add(version)
    return {"reconciliation_findings": dict(Counter(x["kind"] for x in review)),
            "registry_documents_checked": len(documents), "registry_versions_checked": len(versions),
            "registry_identifiers_checked": len(new_identifiers)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    out, audit = args.output, args.audit
    review = json.loads((out / "publisher-decisions.json").read_text())
    rows = read_csv(audit / "file-inventory.csv")
    hashes, selected, baseline_ids, v1_entries, identifiers, uris = baseline_index(out)
    candidates = dispositions(out, rows, review, hashes, selected, baseline_ids)
    write_jsonl(out / "candidate-disposition.jsonl", candidates)
    entries = build_pdf_outputs(out, candidates)
    workbooks = build_workbooks(out, audit, candidates)
    checks = validate_reconciliation(out, entries, v1_entries, identifiers, uris)
    write_json(out / "validation.json", {
        "as_of": REVIEW_DATE, "candidates_verified_against_local_bytes": len(candidates),
        "pdf_metadata_records": len(entries), "workbook_metadata_records": len(workbooks),
        "disposition_counts": dict(Counter(r["disposition"] for r in candidates)),
        "technical_state_counts": dict(Counter(r["technical_state"] for r in candidates)),
        "primary_reason_counts": dict(Counter(r["reasons"][0] for r in candidates if r["reasons"])),
        "exact_new_duplicate_groups": sum(n > 1 for n in Counter(r["sha256"] for r in candidates).values()),
        "candidate_assets_with_v1_digest_matches": sum(bool(r["baseline_matches"]) for r in candidates),
        "acquisition_urls_checked": sum(bool(r["source"]["acquisition_probe"]) for r in candidates),
        "acquisition_byte_matches": sum(
            (r["source"]["acquisition_byte_check"] or {}).get("matches_local_sha256", False)
            for r in candidates
        ),
        "input_audit_sha256": {p.name: digest(p) for p in sorted(audit.iterdir()) if p.is_file()},
        **checks,
    })


if __name__ == "__main__":
    main()
