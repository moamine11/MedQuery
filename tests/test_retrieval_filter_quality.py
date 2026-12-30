import unittest

from retrieval.filters import RetrievalFilters, filter_passages, jurisdiction_relation


class RetrievalFilterQualityTests(unittest.TestCase):
    def test_reference_sections_excluded_by_default(self):
        rows = [
            {"chunk_id": 1, "heading": "TRAITEMENT PHARMACOLOGIQUE", "language_tag": "fr"},
            {"chunk_id": 2, "heading": "RÉFÉRENCES", "language_tag": "fr"},
            {"chunk_id": 3, "section_label": "Bibliographie", "language_tag": "fr"},
        ]
        self.assertEqual(
            [row["chunk_id"] for row in filter_passages(rows)],
            [1],
        )

    def test_reference_filter_can_be_disabled(self):
        rows = [{"chunk_id": 1, "heading": "Bibliographie"}]
        filters = RetrievalFilters(exclude_reference_sections=False)
        self.assertEqual(len(filter_passages(rows, filters)), 1)

    def test_nested_metadata_is_used_as_fallback(self):
        rows = [{
            "chunk_id": 1,
            "retrieval_text": "hypertension management",
            "source_metadata": {
                "document_type": "clinical_guideline",
                "phase2_classification": "clinical",
                "authority": "WHO",
            },
        }]
        filters = RetrievalFilters(
            document_types=("clinical_guideline",),
            authorities=("WHO",),
        )
        self.assertEqual(len(filter_passages(rows, filters)), 1)

    def test_scalar_country_code_is_not_split_into_characters(self):
        row = {
            "chunk_id": 1,
            "jurisdiction_codes": "DZ",
            "geographic_scope": "country_specific",
        }
        self.assertEqual(jurisdiction_relation(row), "applicable_country_specific")

    def test_explicit_held_status_is_excluded_but_unknown_is_allowed(self):
        rows = [
            {"chunk_id": 1, "use_status": "held"},
            {"chunk_id": 2, "use_status": "restricted"},
            {"chunk_id": 3, "use_status": "unknown"},
        ]
        self.assertEqual([row["chunk_id"] for row in filter_passages(rows)], [3])

    def test_french_accented_reference_label_is_detected(self):
        rows = [
            {"chunk_id": 1, "heading": "Références bibliographiques"},
            {"chunk_id": 2, "heading": "Traitement de l'hypertension"},
        ]
        self.assertEqual([row["chunk_id"] for row in filter_passages(rows)], [2])


if __name__ == "__main__":
    unittest.main()
