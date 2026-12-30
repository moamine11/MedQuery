import unittest

from retrieval.fusion import reciprocal_rank_fusion


class FusionTests(unittest.TestCase):
    def test_fuses_and_deduplicates(self):
        bm25 = [{"chunk_id": "A"}, {"chunk_id": "B"}]
        dense = [{"chunk_id": "B"}, {"chunk_id": "C"}]
        results = reciprocal_rank_fusion({"bm25": bm25, "dense": dense}, k=60, top_k=3)
        self.assertEqual(results[0]["chunk_id"], "B")
        self.assertEqual(len({row["chunk_id"] for row in results}), 3)
        self.assertEqual(results[0]["retrieval_methods"], ["bm25", "dense"])

    def test_requires_chunk_id(self):
        with self.assertRaises(ValueError):
            reciprocal_rank_fusion({"bm25": [{"retrieval_text": "no id"}]})


if __name__ == "__main__":
    unittest.main()
