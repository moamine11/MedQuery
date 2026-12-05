from hashlib import sha256
import json
from pathlib import Path
from random import Random
import string
import importlib
import sys
import tempfile
import unittest

import pymupdf

from ingestion.academic_policy import OWNER_DECLARATION, documented_restriction
from ingestion.adapters import tg_asset, tg_record
from ingestion.extraction.selection import build_selection_manifest, select, select_from_manifest, verify_manifest_assets
from ingestion.metadata import validate
from ingestion.pharma.__main__ import MAPPINGS, owner_authorized_plans
from ingestion.transfer import build_transfer_inventory


class AcademicPolicyTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.inventory = self.root / "inventory.jsonl"
        self.plan = self.root / "plan.json"
        self.manifest_path = self.root / "selection.json"
        self.collection = "therapeutic_guidelines"

    def candidate(self, identifier="TEST", **overrides):
        row = {
            "document_id": identifier, "relative_path": identifier + ".pdf",
            "title": "Clinical guidance", "role": "clinical_guideline", "language": "en",
            "issuing_organization": "National Institute for Health and Care Excellence",
            "reuse_status": "unknown", "rag_review_state": "permission_required", "origin": "owner_supplied",
        }
        row.update(overrides)
        asset = tg_asset(row, "primary", [])
        record = tg_record(row, [asset], [], self.collection)
        record["document_type"] = "clinical_guideline"
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((72, 72), row["title"])
            pdf.save(self.root / asset["path"])
        payload = (self.root / asset["path"]).read_bytes()
        observed = {"bytes": len(payload), "pages": 1, "sha256": sha256(payload).hexdigest()}
        entry = {"metadata": record, "collection": self.collection, "validation_state": "valid",
                 "classification": "international_clinical_candidate", "observations": {asset["path"]: observed}}
        plan_row = {"record_id": identifier, "collection": self.collection, "asset_path": asset["path"],
                    "asset_role": "primary", "technical_extraction_eligible": True, **observed}
        return entry, plan_row

    def build(self, pairs):
        self.inventory.write_text("".join(json.dumps(entry) + "\n" for entry, _ in pairs))
        self.plan.write_text(json.dumps({"collection_roots": {self.collection: str(self.root)},
                                         "assets": [row for _, row in pairs]}))
        manifest = build_selection_manifest(self.plan, {self.collection: self.inventory}, root=self.root)
        self.manifest_path.write_text(json.dumps(manifest))
        return manifest

    def test_authorized_source_and_license_variants_are_fully_eligible(self):
        variants = [
            {"reuse_status": "unknown"}, {"license": "No Creative Commons notice"},
            {"origin": "supplied_local"}, {"issuing_organization": "Ministère de la santé (Algérie), DGPPS"},
            {"license": "Copyright 2026; all rights reserved"}, {"license": "Public redistribution excluded"},
        ]
        pairs = [self.candidate(f"TEST-{i}", title=f"Clinical guidance {i}", **variant)
                 for i, variant in enumerate(variants)]
        for node in (pairs[2][0]["metadata"], pairs[2][0]["metadata"]["assets"][0]):
            node["academic_authorization"]["authorization_basis"] = "SUPERVISOR_AUTHORIZATION"
        manifest = self.build(pairs)
        self.assertEqual(len(manifest["eligible_assets"]), len(variants))
        selected, _, _ = select_from_manifest(self.manifest_path, [], [], root=self.root)
        self.assertEqual([asset.selected_pages for asset in selected], [(1,)] * len(variants))
        self.assertTrue(verify_manifest_assets(self.manifest_path, root=self.root)["ok"])
        inventory = build_transfer_inventory(self.manifest_path, root=self.root, hpc_policy="strict_explicit_license_only")
        self.assertEqual(inventory["summary"]["local_fallback_assets"], 0)

    def test_legacy_license_only_rejection_is_reconciled(self):
        for reason in ("local_rights_unresolved", "UNKNOWN_LICENSE", "NO_EXPLICIT_LICENSE", "authorization_unverified"):
            with self.subTest(reason=reason):
                pair = self.candidate(reason)
                pair[1].update(technical_extraction_eligible=False, exclusion_or_hold_reason=reason)
                self.assertEqual(len(self.build([pair])["eligible_assets"]), 1)

    def test_specific_relevance_currency_duplicate_corruption_and_scope_decisions(self):
        current = self.candidate("current")
        duplicate = self.candidate("duplicate")
        duplicate[1].update({k: current[1][k] for k in ("sha256", "bytes")})
        duplicate[0]["observations"]["duplicate.pdf"] = current[0]["observations"]["current.pdf"]
        older = self.candidate("older", title="Historical guidance")
        older[1].update(technical_extraction_eligible=False, exclusion_or_hold_reason="superseded_current_lane")
        unrelated = self.candidate("unrelated", title="Non-medical administrative notice")
        unrelated[1].update(technical_extraction_eligible=False, exclusion_or_hold_reason="outside_medical_scope")
        corrupt = self.candidate("corrupt")
        (self.root / "corrupt.pdf").write_text("bad download")
        corrupt[0]["validation_state"] = "invalid"
        corrupt[1].update(technical_extraction_eligible=False, exclusion_or_hold_reason="invalid_pdf_signature")
        restricted = self.candidate("MQ-TG-NICE-TEST", title="Restricted input",
                                    ai_reuse_condition="Project AI and international use require NICE approval and licence.",
                                    rights_evidence_url="https://www.nice.org.uk/terms-and-conditions")
        manifest = self.build([current, duplicate, older, unrelated, corrupt, restricted])
        self.assertEqual([item["record_id"] for item in manifest["eligible_assets"]], ["current"])
        reasons = {item["record_id"]: item["exclusion_reasons"] for item in manifest["excluded_assets"]}
        self.assertEqual(reasons["duplicate"], ["duplicate_sha256"])
        self.assertIn("superseded_current_lane", reasons["older"])
        self.assertIn("outside_medical_scope", reasons["unrelated"])
        self.assertIn("invalid_pdf_signature", reasons["corrupt"])
        self.assertIn("restriction_applicability_review", reasons["MQ-TG-NICE-TEST"])
        self.assertEqual(restricted[0]["metadata"]["assets"][0]["reuse"]["use_status"], "restricted")

    def test_validator_detects_license_only_restriction_and_reports_corrupt_bytes(self):
        entry, row = self.candidate()
        self.build([(entry, row)])
        (self.root / "TEST.pdf").write_text("not a PDF")
        report = verify_manifest_assets(self.manifest_path, root=self.root)
        self.assertFalse(report["ok"])
        self.assertIn("invalid_pdf", {issue["reason"] for issue in report["issues"]})
        entry["metadata"]["reuse"] = {"use_status": "restricted", "evidence_note": "License unverified"}
        _, issues = validate(entry["metadata"])
        self.assertIn("missing_concrete_restriction", {issue["code"] for issue in issues})

    def test_arbitrary_legacy_license_holds_advance_through_both_selectors(self):
        notes = [None, "Unknown", "Publisher license could not be verified.",
                 "Publisher did not publish an open license.", "Copyright 2026; all rights reserved.",
                 "License unverified.", "Usage ledger has no entry for this unpublished imprint."]
        for i, note in enumerate(notes):
            with self.subTest(note=note):
                entry, row = self.candidate(f"NEW-{i}", license=note)
                entry["metadata"]["intake_review"] = "hold"
                entry["metadata"]["intake_review_reason"] = "licensing_provenance"
                row.update(technical_extraction_eligible=False, exclusion_or_hold_reason=note,
                           exclusion_codes=["licensing_provenance"], exclusion_category="licensing_provenance")
                self.assertEqual(len(self.build([(entry, row)])["eligible_assets"]), 1)
                self.assertEqual(len(select(self.inventory, None, [f"NEW-{i}"], [])[0]), 1)
                self.assertEqual(len(select_from_manifest(self.manifest_path, [], [])[0]), 1)

    def test_generic_copyright_evidence_does_not_validate_a_restriction(self):
        entry, row = self.candidate()
        reuse = {"use_status": "restricted", "evidence_note": "Copyright 2026; all rights reserved."}
        entry["metadata"]["assets"][0]["reuse"] = reuse
        normalized, issues = validate(entry["metadata"])
        self.assertIn("missing_concrete_restriction", {issue["code"] for issue in issues})
        self.assertFalse(any(issue["severity"] == "error" for issue in issues))
        self.assertEqual(normalized["assets"][0]["reuse"], {**reuse, "external_embedding_status": "unknown"})
        self.assertEqual(len(self.build([(entry, row)])["eligible_assets"]), 1)

    def test_new_authorized_candidate_is_reassessed_without_registry_entry(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "docs/ingestion"))
        try:
            revision = importlib.import_module("revise_v2_academic")
        finally:
            sys.path.pop(0)
        row = {"candidate_id": "NEW-PUBLISHER-952", "catalog_only": False, "disposition": revision.PENDING,
               "academic_authorization": dict(OWNER_DECLARATION), "cohort": "new_collections",
               "decision": "The unusual imprint cites its own copyright legend.",
               "evidence": {"audit_csv_line": 31},
               "rights": {"basis": "© Unverified imprint", "evidence_urls": ["https://example.invalid/new"]}}
        revision.apply_academic_policy(row)
        self.assertNotIn(row["disposition"], {revision.PENDING, revision.RESTRICTED})
        self.assertEqual(row["processing_scope"], "authorized_private_local_academic")

    def test_licensing_provenance_is_invariant_under_arbitrary_descriptions(self):
        rng = Random(1971)
        entry, row = self.candidate(issuing_organization="Uncatalogued editorial consortium")
        record = entry["metadata"]
        record.update(issuer={"name": "Uncatalogued editorial consortium", "kind": "academic"},
                      authority="international_reference", intake_review="hold", intake_review_reason="licensing_provenance")
        asset = record["assets"][0]
        for index in range(32):
            description = "".join(rng.choices(string.ascii_letters + "  /.,!©", k=index + 10))
            record["academic_authorization"]["license_status"] = description
            asset["reuse"] = {
                "publisher_license_status": description,
                "public_redistribution_status": "prohibited",
                "commercial_reuse_status": "restricted",
                "use_status": ["unknown", "restricted", "prohibited", "allowed"][index % 4],
                "license_note": description,
            }
            with self.subTest(index=index):
                self.assertEqual(len(self.build([(entry, row)])["eligible_assets"]), 1)
                self.assertEqual(len(select(self.inventory, None, ["TEST"], [])[0]), 1)

    def test_ambiguous_hold_is_reported_and_documented_independent_holds_are_enforced(self):
        entry, row = self.candidate()
        entry["metadata"]["intake_review"] = "hold"
        entry["metadata"]["assets"][0].pop("adapter_context")
        manifest = self.build([(entry, row)])
        self.assertEqual(manifest["eligible_assets"], [])
        self.assertIn("intake_hold_needs_reconciliation", manifest["excluded_assets"][0]["exclusion_reasons"])
        entry["metadata"]["intake_review"] = "pending"
        for code in ("clinical_safety", "clinical_currency", "confidentiality",
                     "technical_integrity", "relevance", "access_control"):
            restriction = documented_restriction(code, f"Reviewer verified the {code} issue at the cited location.",
                                                  "Review decision 08, physical page 1")
            entry["metadata"]["processing_restrictions"] = [restriction]
            with self.subTest(code=code):
                manifest = self.build([(entry, row)])
                self.assertEqual(manifest["excluded_assets"][0]["exclusion_reasons"], [code])
                self.assertEqual(select(self.inventory, None, ["TEST"], [])[1][0]["reason"], code)

    def test_structured_pilot_uses_standing_declaration_bound_to_mapping(self):
        plans = owner_authorized_plans(MAPPINGS.read_bytes(), "pilot")
        self.assertEqual(len(plans), 5)
        self.assertTrue(all(plan["authorization"]["authorization_basis"] == OWNER_DECLARATION["authorization_basis"]
                            and len(plan["sha256"]) == 64 for plan in plans.values()))
