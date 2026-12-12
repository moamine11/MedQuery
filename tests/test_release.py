import unittest
from ingestion.academic_policy import OWNER_DECLARATION
from ingestion.extraction.worker import effective_dpi
from scripts.assemble import classify
from scripts.build_release import policy, reasons
from scripts.pharma_release import fields


class ReleaseTests(unittest.TestCase):
    def test_positive_authorization(self):
        doc = dict(
            asset={},
            version={},
            asset_status="unknown",
            version_status="unknown",
            batch=None,
        )
        self.assertFalse(policy(doc))
        doc["batch"] = OWNER_DECLARATION
        self.assertTrue(policy(doc))
        doc["asset"] = {
            "academic_authorization": {"academic_processing_allowed": False}
        }
        self.assertFalse(policy(doc))

    def test_resolution(self):
        self.assertEqual(
            classify(["language_out", "quantity_or_dose"], True), "excluded"
        )
        self.assertEqual(classify(["normalization"], True), "review")
        self.assertEqual(classify([], True), "alias")
        self.assertEqual(classify([], False), "research")

    def test_mixed_page(self):
        text = "A synthetic paragraph."
        span = dict(
            physical_page=1, char_start=0, char_end=len(text), source_anchor="a"
        )
        c = dict(language_tag="en", retrieval_text=text, spans=[span])
        block = dict(
            block_key="a",
            status="extracted",
            kind="paragraph",
            continuity_group=1,
            char_start=0,
            char_end=len(text),
            normalized_range=[0, len(text)],
        )
        page = dict(
            status="needs_review",
            language="en",
            selected_candidate="native",
            normalized_text=text,
            _held={"b"},
            _blocks={"a": block},
            _map={
                "a": [
                    dict(
                        mode="identity",
                        source_start=0,
                        source_end=len(text),
                        normalized_start=0,
                        normalized_end=len(text),
                    )
                ]
            },
        )

        def check():
            return reasons(
                c, {1: page}, dict(evidence_role="supporting", role="primary")
            )

        self.assertEqual(check(), [])
        page["_held"].add("a")
        self.assertIn("block_review", check())
        page["_held"].clear()
        c["retrieval_text"] = "10 mg"
        self.assertTrue({"quantity_or_dose", "normalization"} <= set(check()))

    def test_adaptive(self):
        self.assertEqual(effective_dpi(72, 72, 200, 50000), 200)
        self.assertLess(effective_dpi(72, 72, 288, 50000), 288)
        with self.assertRaises(ValueError):
            effective_dpi(7200, 7200, 288, 50000)

    def test_strength(self):
        row = dict(
            strength_original="2,50 mg/ml",
            dci_name=" Sample ",
            brand_name=None,
            form=None,
            issues=[],
            concept_id=None,
            dci_key="sample",
            brand_key=None,
            form_key=None,
            strength_key="2.5 mg/ml",
        )
        result = fields(row)
        self.assertEqual(result["search"]["strength"], "2.5 mg/ml")
        self.assertFalse(result["verified"])
        self.assertIn(
            "unparsed_strength", fields(dict(row, strength_original="2/3 ?"))["flags"]
        )

    def test_reference_context(self):
        from scripts.assemble import context_flags

        self.assertEqual(
            context_flags(
                dict(heading="Références", retrieval_text="Sample publication.")
            ),
            ["reference_section"],
        )
        self.assertEqual(
            context_flags(dict(retrieval_text="1. Introduction")), ["fragment"]
        )
        self.assertEqual(
            context_flags(dict(retrieval_text="Sample complete sentence.")), []
        )
