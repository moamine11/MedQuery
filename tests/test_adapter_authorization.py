"""Regression tests for provenance-aware adapter authorization, authority, and restriction materialization."""

import csv
from functools import partial
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from ingestion.academic_policy import (
    OUTCOME_ELIGIBLE,
    OUTCOME_REVIEW,
    OWNER_DECLARATION,
    processing_decision,
)
from ingestion.adapters import ADAPTERS, canonical, generic_csv, tg_asset, tg_record
from ingestion.metadata import classify, validate
from ingestion.pipeline import intake
from ingestion.treatment_protocols import TIER12_OVERRIDES, treatment_protocols
from tests.test_ingestion import pdf_bytes

PDFINFO = shutil.which("pdfinfo")


@unittest.skipUnless(PDFINFO, "Poppler pdfinfo must be installed")
class AdapterAuthorizationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def _write_pdf(self, base: Path, rel_path: str, mark: str = "p") -> Path:
        target = base / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(pdf_bytes(mark))
        return target

    def test_therapeutic_guidelines_external_and_unverified_rows_are_not_auto_authorized(self):
        tg_root = self.root / "tg_ext"
        (tg_root / "metadata").mkdir(parents=True)
        rows = [
            ("EXT-SCRAPE", "external_unverified_scrape", "", ""),
            ("EXT-CRAWL", "web_crawl_unsolicited", "", ""),
            ("EXT-THIRD", "third_party_unverified", "", ""),
            ("EXT-MISSING", "", "", ""),
            ("EXT-DENIED-FLAG", "publisher_discovery", "false", ""),
            ("EXT-AUTH-FALSE", "owner_supplied", "", "false"),
        ]
        csv_rows = [[
            "document_id", "title", "issuing_organization", "language",
            "relative_path", "role", "origin", "owner_supplied", "authorized",
        ]]
        for doc_id, origin, owner_supplied, authorized in rows:
            rel = f"pdfs/{doc_id.lower()}.pdf"
            self._write_pdf(tg_root, rel, doc_id)
            csv_rows.append([
                doc_id, f"Guideline {doc_id}", "European Society of Cardiology", "en",
                rel, "guideline", origin, owner_supplied, authorized,
            ])
        with (tg_root / "metadata/documents.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            csv.writer(stream).writerows(csv_rows)

        raw_records = dict(ADAPTERS["therapeutic-guidelines"](tg_root, None, "therapeutic_guidelines"))
        self.assertEqual(len(raw_records), len(rows))
        for raw in raw_records.values():
            doc_id = raw["record_id"]
            with self.subTest(document_id=doc_id):
                self.assertNotIn("academic_authorization", raw)
                self.assertNotIn("academic_authorization", raw["assets"][0])
                self.assertIn("processing_restrictions", raw["assets"][0])
                self.assertEqual(raw["assets"][0]["processing_restrictions"], [])
                decision = processing_decision(raw, raw["assets"][0])
                self.assertFalse(decision.authorized)
                self.assertFalse(decision.eligible)
                self.assertEqual(decision.outcome, OUTCOME_REVIEW)
                self.assertEqual(decision.hold_reasons, ["authorization_review_required"])

        res = intake(tg_root, "therapeutic_guidelines", ADAPTERS["therapeutic-guidelines"], None, PDFINFO, workers=1)
        self.assertEqual(res["summary"]["valid_records"], len(rows))
        for entry in res["inventory"]:
            meta = entry["metadata"]
            dec = processing_decision(meta, meta["assets"][0])
            self.assertFalse(dec.eligible)
            self.assertEqual(dec.outcome, OUTCOME_REVIEW)

    def test_therapeutic_guidelines_owner_curated_and_supervisor_provenance(self):
        tg_root = self.root / "tg_auth"
        (tg_root / "metadata").mkdir(parents=True)
        cases = [
            ("OWN-SUP", "owner_supplied", "PROJECT_OWNER_DECLARATION"),
            ("OWN-DES", "owner_designated", "PROJECT_OWNER_DECLARATION"),
            ("CUR-PUB", "publisher_discovery", "PROJECT_OWNER_DECLARATION"),
            ("CUR-MAN", "manual_download", "PROJECT_OWNER_DECLARATION"),
            ("CUR-LOC", "supplied_local", "PROJECT_OWNER_DECLARATION"),
            ("SUP-DIR", "supervisor_supplied", "SUPERVISOR_AUTHORIZATION"),
            ("SUP-PROF", "professor_supplied", "SUPERVISOR_AUTHORIZATION"),
        ]
        csv_rows = [["document_id", "title", "issuing_organization", "language", "relative_path", "role", "origin"]]
        for doc_id, origin, _ in cases:
            rel = f"pdfs/{doc_id.lower()}.pdf"
            self._write_pdf(tg_root, rel, doc_id)
            csv_rows.append([doc_id, f"Guide {doc_id}", "World Health Organization", "en", rel, "guideline", origin])
        with (tg_root / "metadata/documents.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            csv.writer(stream).writerows(csv_rows)

        res = intake(tg_root, "therapeutic_guidelines", ADAPTERS["therapeutic-guidelines"], None, PDFINFO, workers=1)
        by_id = {e["metadata"]["record_id"]: e["metadata"] for e in res["inventory"]}
        for doc_id, _, expected_basis in cases:
            with self.subTest(document_id=doc_id):
                meta = by_id[doc_id]
                asset = meta["assets"][0]
                self.assertEqual(meta["academic_authorization"]["authorization_basis"], expected_basis)
                self.assertEqual(asset["academic_authorization"]["authorization_basis"], expected_basis)
                dec = processing_decision(meta, asset)
                self.assertTrue(dec.authorized)
                self.assertTrue(dec.eligible)
                self.assertEqual(dec.outcome, OUTCOME_ELIGIBLE)

    def test_algerian_professional_society_classification_is_distinct(self):
        tg_root = self.root / "tg_dz"
        (tg_root / "metadata").mkdir(parents=True)
        rows = [
            ("DZ-MIN", "Guide HTA Algérie", "Ministère de la Santé (Algérie), DGPPS", "fr", "guideline"),
            ("DZ-SAP", "BPCO Algérie", "Société Algérienne de Pneumophtisiologie", "fr", "guideline"),
            ("INT-ESC", "ESC Heart Failure", "European Society of Cardiology", "en", "guideline"),
            ("UNK-CREAK", "PNDS HAE", "Centre de référence des angioedèmes (CREAK)", "fr", "guideline"),
        ]
        csv_rows = [["document_id", "title", "issuing_organization", "language", "relative_path", "role", "origin"]]
        for doc_id, title, issuer, lang, role in rows:
            rel = f"pdfs/{doc_id.lower()}.pdf"
            self._write_pdf(tg_root, rel, doc_id)
            csv_rows.append([doc_id, title, issuer, lang, rel, role, "owner_supplied"])
        with (tg_root / "metadata/documents.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            csv.writer(stream).writerows(csv_rows)

        res = intake(tg_root, "therapeutic_guidelines", ADAPTERS["therapeutic-guidelines"], None, PDFINFO, workers=1)
        by_id = {e["metadata"]["record_id"]: e for e in res["inventory"]}

        sap = by_id["DZ-SAP"]
        self.assertEqual(sap["metadata"]["issuer"], {
            "name": "Société Algérienne de Pneumophtisiologie",
            "kind": "professional_body",
            "country": "DZ",
        })
        self.assertEqual(sap["metadata"]["authority"], "national_professional_society")
        self.assertNotEqual(sap["metadata"]["authority"], "official_national")
        self.assertEqual(sap["classification"], "national_professional_clinical_candidate")

        ministry = by_id["DZ-MIN"]
        self.assertEqual(ministry["metadata"]["authority"], "official_national")
        self.assertEqual(ministry["classification"], "official_algerian_clinical_candidate")

        esc = by_id["INT-ESC"]
        self.assertEqual(esc["metadata"]["authority"], "international_reference")
        self.assertEqual(esc["classification"], "international_clinical_candidate")

        creak = by_id["UNK-CREAK"]
        self.assertEqual(creak["metadata"]["authority"], "unknown")
        self.assertEqual(creak["classification"], "unresolved")

    def test_unseen_treatment_protocols_receive_provenance_authorization_without_filename_fabrication(self):
        tp_root = self.root / "tp_unseen"
        unseen_dz = "1_official_algeria/cardiology/DZ_cardio_hta-protocol-2026_fr.pdf"
        unseen_int = "2_international/who/WHO_asthma-guideline_2026_en.pdf"
        self.assertNotIn(unseen_dz, TIER12_OVERRIDES)
        self.assertNotIn(unseen_int, TIER12_OVERRIDES)
        self._write_pdf(tp_root, unseen_dz, "dz2026")
        self._write_pdf(tp_root, unseen_int, "who2026")

        res = intake(tp_root, "treatment_protocols", ADAPTERS["treatment-protocols"], None, PDFINFO, workers=1)
        self.assertEqual(res["summary"]["valid_records"], 2)
        for entry in res["inventory"]:
            meta = entry["metadata"]
            asset = meta["assets"][0]
            with self.subTest(path=asset["path"]):
                # Authorized via owner-supplied Collection 2 provenance without TIER12_OVERRIDES membership.
                self.assertEqual(meta["academic_authorization"], OWNER_DECLARATION)
                self.assertEqual(asset["academic_authorization"], OWNER_DECLARATION)
                dec = processing_decision(meta, asset)
                self.assertTrue(dec.authorized)
                self.assertTrue(dec.eligible)
                self.assertEqual(dec.outcome, OUTCOME_ELIGIBLE)
                # Filename and directory placement never fabricate language, authority, issuer, or clinical readiness.
                self.assertEqual(meta["language"], "und")
                self.assertEqual(meta["authority"], "unknown")
                self.assertEqual(meta["document_type"], "unknown")
                self.assertEqual(meta["issuer"]["kind"], "unknown")
                self.assertNotIn("country", meta["issuer"])
                self.assertEqual(meta["intake_review"], "pending")
                self.assertEqual(entry["classification"], "unresolved")
                self.assertFalse(entry["treatment_guidance_eligible"])
                self.assertEqual(entry["clinical_review"], "not_assessed")

        # Supervisor provenance propagates SUPERVISOR_AUTHORIZATION; external provenance withholds authorization
        # even for a path listed in TIER12_OVERRIDES.
        sup_records = dict(treatment_protocols(tp_root, None, "treatment_protocols", provenance="supervisor_supplied"))
        for rec in sup_records.values():
            self.assertEqual(rec["academic_authorization"]["authorization_basis"], "SUPERVISOR_AUTHORIZATION")

        ext_root = self.root / "tp_ext"
        known_override_path = "1_official_algeria/oncology/DZ_onco_colon-cancer-manual_na_fr.pdf"
        self.assertIn(known_override_path, TIER12_OVERRIDES)
        self._write_pdf(ext_root, known_override_path, "override_ext")
        self._write_pdf(ext_root, unseen_dz, "unseen_ext")
        ext_adapter = partial(treatment_protocols, provenance="external_unverified_scrape")
        ext_res = intake(ext_root, "treatment_protocols", ext_adapter, None, PDFINFO, workers=1)
        self.assertEqual(ext_res["summary"]["valid_records"], 2)
        for entry in ext_res["inventory"]:
            meta = entry["metadata"]
            self.assertNotIn("academic_authorization", meta)
            self.assertNotIn("academic_authorization", meta["assets"][0])
            dec = processing_decision(meta, meta["assets"][0])
            self.assertFalse(dec.eligible)
            self.assertEqual(dec.outcome, OUTCOME_REVIEW)

    def test_professor_supplied_statistical_yearbook_is_contextual_and_eligible(self):
        col_root = self.root / "yearbook_col"
        col_root.mkdir()
        self._write_pdf(col_root, "sante_en_chiffres_2025.pdf", "yb2025")
        csv_path = col_root / "metadata.csv"
        with csv_path.open("w", encoding="utf-8", newline="") as stream:
            csv.writer(stream).writerows([
                [
                    "record_id", "path", "title", "issuer", "issuer_kind", "issuer_country",
                    "language", "document_type", "authority", "publication_date", "origin",
                ],
                [
                    "MQ-CTX-SANTE-CHIFFRES-2025", "sante_en_chiffres_2025.pdf", "Santé en chiffres 2025",
                    "Ministère de la Santé (Algérie)", "government", "DZ",
                    "fr", "statistical_yearbook", "contextual", "2025", "supervisor_supplied",
                ],
            ])

        csv_res = intake(
            col_root, "clinical_protocols_ministry_directives", generic_csv, csv_path, PDFINFO, workers=1
        )
        self.assertEqual(csv_res["summary"]["valid_records"], 1)
        entry = csv_res["inventory"][0]
        meta = entry["metadata"]
        self.assertEqual(entry["classification"], "contextual")
        self.assertFalse(entry["treatment_guidance_eligible"])
        self.assertEqual(meta["academic_authorization"]["authorization_basis"], "SUPERVISOR_AUTHORIZATION")
        self.assertEqual(meta["processing_restrictions"], [])
        dec = processing_decision(meta, meta["assets"][0])
        self.assertTrue(dec.eligible)
        self.assertEqual(dec.outcome, OUTCOME_ELIGIBLE)

        # Canonical JSONL preserves identical behavior for the same professor-supplied contextual yearbook.
        manifest = col_root / "manifest.jsonl"
        canonical_rec = {
            "schema_version": 1,
            "record_id": "MQ-CTX-SANTE-CHIFFRES-2025-CANON",
            "categories": ["clinical_protocols_ministry_directives"],
            "title": "Santé en chiffres 2025",
            "language": "fr",
            "issuer": {"name": "Ministère de la Santé (Algérie)", "kind": "government", "country": "DZ"},
            "document_type": "other",
            "authority": "contextual",
            "publication_date": "2025",
            "academic_authorization": {**OWNER_DECLARATION, "authorization_basis": "SUPERVISOR_AUTHORIZATION"},
            "assets": [{"path": "sante_en_chiffres_2025.pdf", "role": "primary"}],
        }
        manifest.write_text(json.dumps(canonical_rec) + "\n", encoding="utf-8")
        can_res = intake(
            col_root, "clinical_protocols_ministry_directives", canonical, manifest, PDFINFO, workers=1
        )
        can_entry = can_res["inventory"][0]
        self.assertEqual(can_entry["classification"], "contextual")
        self.assertFalse(can_entry["treatment_guidance_eligible"])
        self.assertTrue(processing_decision(can_entry["metadata"], can_entry["metadata"]["assets"][0]).eligible)

    def test_original_csv_row_nodes_always_materialize_processing_restrictions(self):
        # 1. Direct tg_asset / tg_record outputs (before validate()) have materialized processing_restrictions.
        plain_row = {
            "document_id": "TG-PLAIN",
            "relative_path": "pdfs/plain.pdf",
            "title": "Plain Guideline",
            "issuing_organization": "World Health Organization",
            "language": "en",
            "role": "guideline",
            "origin": "publisher_discovery",
        }
        plain_asset = tg_asset(plain_row, "primary", [])
        plain_rec = tg_record(plain_row, [plain_asset], [], "therapeutic_guidelines")
        self.assertIn("original_csv_row", plain_asset["adapter_context"])
        self.assertIn("processing_restrictions", plain_asset)
        self.assertEqual(plain_asset["processing_restrictions"], [])
        plain_dec = processing_decision(plain_rec, plain_asset)
        self.assertNotIn("restriction_materialization_required", plain_dec.blockers)
        self.assertTrue(plain_dec.eligible)

        restricted_row = {
            **plain_row,
            "document_id": "MQ-TG-NICE-ASTHMA",
            "ai_reuse_condition": "AI and international use require NICE approval.",
            "rights_evidence_url": "https://www.nice.org.uk/terms-and-conditions",
        }
        restr_asset = tg_asset(restricted_row, "primary", [])
        restr_rec = tg_record(restricted_row, [restr_asset], [], "therapeutic_guidelines")
        self.assertEqual(len(restr_asset["processing_restrictions"]), 1)
        normalized, issues = validate(restr_rec)
        self.assertIsNotNone(normalized, f"Unexpected schema errors: {issues}")
        self.assertFalse(any(i["severity"] == "error" for i in issues))
        restr_dec = processing_decision(restr_rec, restr_asset)
        self.assertNotIn("restriction_materialization_required", restr_dec.blockers)
        self.assertIn("restriction_applicability_review", restr_dec.blockers)
        self.assertFalse(restr_dec.eligible)
        self.assertEqual(restr_dec.outcome, OUTCOME_REVIEW)

        # 2. Direct generic_csv raw outputs also materialize processing_restrictions on the record node.
        csv_root = self.root / "csv_mat"
        csv_root.mkdir()
        self._write_pdf(csv_root, "doc.pdf", "d")
        csv_path = csv_root / "meta.csv"
        with csv_path.open("w", encoding="utf-8", newline="") as stream:
            csv.writer(stream).writerows([
                ["record_id", "path", "title", "issuer", "origin"],
                ["CSV-1", "doc.pdf", "CSV Doc", "WHO", "owner_supplied"],
            ])
        _, raw_csv_rec = next(generic_csv(csv_root, csv_path, "who_guidelines"))
        self.assertIn("original_csv_row", raw_csv_rec["adapter_context"])
        self.assertIn("processing_restrictions", raw_csv_rec)
        self.assertEqual(raw_csv_rec["processing_restrictions"], [])
        self.assertEqual(classify(raw_csv_rec), "unresolved")
        csv_dec = processing_decision(raw_csv_rec, raw_csv_rec["assets"][0])
        self.assertNotIn("restriction_materialization_required", csv_dec.blockers)
        self.assertTrue(csv_dec.eligible)


if __name__ == "__main__":
    unittest.main()
