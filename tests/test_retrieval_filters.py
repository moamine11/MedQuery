import unittest

from retrieval.filters import RetrievalFilters, filter_passages, jurisdiction_relation


class FilterTests(unittest.TestCase):
    def setUp(self):
        self.docs = [
            {"chunk_id": 1, "language_tag": "fr", "jurisdiction_codes": ["DZ"], "geographic_scope": "country_list", "specialties": ["Cardiology"], "document_type": "clinical_guideline", "authority": "official"},
            {"chunk_id": 2, "language_tag": "en", "jurisdiction_codes": [], "geographic_scope": "global", "specialties": ["Cardiology"], "document_type": "guideline", "authority": "international"},
        ]

    def test_country_filter_includes_global_by_default(self):
        rows = filter_passages(self.docs, RetrievalFilters(country_codes=("DZ",)))
        self.assertEqual({row["chunk_id"] for row in rows}, {1, 2})

    def test_country_filter_can_exclude_global(self):
        rows = filter_passages(self.docs, RetrievalFilters(country_codes=("DZ",), include_global=False))
        self.assertEqual([row["chunk_id"] for row in rows], [1])

    def test_specialty_filter(self):
        rows = filter_passages(self.docs, RetrievalFilters(specialties=("cardiology",)))
        self.assertEqual(len(rows), 2)

    def test_version_status_filter(self):
        docs = [
            {"chunk_id": 1, "version_status": "staged"},
            {"chunk_id": 2, "version_status": "current"},
        ]
        rows = filter_passages(docs, RetrievalFilters(version_statuses=("current",)))
        self.assertEqual([row["chunk_id"] for row in rows], [2])

    def test_jurisdiction_does_not_infer_from_issuer(self):
        row = {"jurisdiction_codes": [], "geographic_scope": "unknown", "issuer_country_code": "DZ"}
        self.assertEqual(jurisdiction_relation(row), "unknown")


if __name__ == "__main__":
    unittest.main()
