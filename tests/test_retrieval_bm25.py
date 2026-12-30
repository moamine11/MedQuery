import unittest

from retrieval.bm25 import BM25Index
from retrieval.filters import RetrievalFilters


class BM25Tests(unittest.TestCase):
    def setUp(self):
        self.docs = [
            {"chunk_id": 1, "retrieval_text": "metformin dosage and type 2 diabetes", "language_tag": "en", "source_metadata": {}},
            {"chunk_id": 2, "retrieval_text": "hypertension treatment guideline", "language_tag": "en", "source_metadata": {}},
            {"chunk_id": 3, "retrieval_text": "dosage recommandé de metformine", "language_tag": "fr", "source_metadata": {}},
        ]
        self.index = BM25Index(self.docs)

    def test_exact_terms_rank_expected_passage_first(self):
        results = self.index.search("metformin dosage", top_k=3)
        self.assertEqual(results[0]["chunk_id"], 1)
        self.assertGreater(results[0]["bm25_score"], 0)

    def test_language_filter(self):
        results = self.index.search("dosage", filters=RetrievalFilters(languages=("fr",)))
        self.assertEqual([row["chunk_id"] for row in results], [3])

    def test_empty_query_returns_empty(self):
        self.assertEqual(self.index.search("   "), [])

    def test_duplicate_chunk_ids_rejected(self):
        with self.assertRaises(ValueError):
            BM25Index([self.docs[0], self.docs[0]])


if __name__ == "__main__":
    unittest.main()
