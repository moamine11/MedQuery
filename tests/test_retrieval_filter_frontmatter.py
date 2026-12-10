import unittest

from retrieval.filters import (
    RetrievalFilters,
    filter_passages,
    is_reference_section,
    is_title_only_front_matter,
)


class RetrievalFrontMatterFilterTests(unittest.TestCase):
    def test_arabic_bibliography_detected_from_citation_with_no_heading(self):
        row = {
            "chunk_id": "24058",
            "heading": None,
            "section_label": None,
            "spans": [
                {"cited_text": "المراجع"},
                {"cited_text": "iv"},
                {"cited_text": "مبادئ توجيهيّة بشأن العلاج الدوائي"},
            ],
        }
        self.assertTrue(is_reference_section(row))
        self.assertEqual(filter_passages([row]), [])

    def test_reference_detected_from_first_retrieval_text_line(self):
        row = {
            "chunk_id": 1,
            "heading": None,
            "section_label": None,
            "retrieval_text": "Références bibliographiques\n\nSmith et al. (2020)",
        }
        self.assertEqual(filter_passages([row]), [])

    def test_reference_word_in_ordinary_body_prose_is_not_excluded(self):
        row = {
            "chunk_id": 1,
            "heading": "Treatment recommendations",
            "retrieval_text": "This section references several clinical trials and summarizes their findings.",
        }
        self.assertEqual([item["chunk_id"] for item in filter_passages([row])], [1])

    def test_title_only_arabic_front_page_is_excluded(self):
        row = {
            "chunk_id": "24052",
            "heading": None,
            "section_label": None,
            "title_as_published": "مبادئ توجيهيّة بشأن العلاج الدوائي لفرط ضغط الدم لدى البالغين",
            "retrieval_text": (
                "مبادئ توجيهيّة\n\nبشأن العالج\n\nالدوائي لفرط\n\nضغط الدم\n\n"
                "لدى البالغين\n\nمبادئ توجيهيّة بشأن العلاج الدوائي لفرط ضغط الدم لدى البالغين "
                "[Guideline for the pharmacological treatment of hypertension in adults]"
            ),
        }
        self.assertTrue(is_title_only_front_matter(row))
        self.assertEqual(filter_passages([row]), [])

    def test_short_clinical_passage_is_not_mistaken_for_title_page(self):
        row = {
            "chunk_id": 2,
            "heading": None,
            "section_label": None,
            "title_as_published": "Guideline for the pharmacological treatment of hypertension in adults",
            "retrieval_text": (
                "Guideline for the pharmacological treatment of hypertension in adults. "
                "For adults with confirmed hypertension, initiate pharmacological "
                "treatment based on cardiovascular risk and measured blood pressure."
            ),
        }
        self.assertFalse(is_title_only_front_matter(row))
        self.assertEqual([item["chunk_id"] for item in filter_passages([row])], [2])

    def test_clinical_recommendation_after_title_is_retained_even_when_short(self):
        row = {
            "chunk_id": 3,
            "heading": None,
            "section_label": None,
            "title_as_published": "Guideline for the pharmacological treatment of hypertension in adults",
            "retrieval_text": (
                "Guideline for the pharmacological treatment of hypertension in adults. "
                "Start treatment at 140/90 mmHg."
            ),
        }
        self.assertFalse(is_title_only_front_matter(row))
        self.assertEqual([item["chunk_id"] for item in filter_passages([row])], [3])

    def test_title_only_filter_can_be_disabled(self):
        row = {
            "chunk_id": 1,
            "title_as_published": "Clinical guideline",
            "retrieval_text": "Clinical guideline",
        }
        filters = RetrievalFilters(exclude_title_only_front_matter=False)
        self.assertEqual(len(filter_passages([row], filters)), 1)


if __name__ == "__main__":
    unittest.main()
