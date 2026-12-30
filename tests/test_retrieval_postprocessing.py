import unittest

from retrieval.postprocessing import apply_evidence_threshold, deduplicate_passages, expand_adjacent_accepted


class PostprocessingTests(unittest.TestCase):
    def test_deduplicates_by_chunk_id(self):
        rows = [{"chunk_id": 1, "rank": 1}, {"chunk_id": 1, "rank": 2}, {"chunk_id": 2, "rank": 3}]
        self.assertEqual([row["chunk_id"] for row in deduplicate_passages(rows)], [1, 2])

    def test_threshold_returns_insufficient_when_no_passage_accepted(self):
        accepted, insufficient = apply_evidence_threshold(
            [{"chunk_id": 1, "reranker_score": -0.2}], minimum_score=0.0
        )
        self.assertEqual(accepted, [])
        self.assertTrue(insufficient)

    def test_adjacent_context_requires_independent_acceptance(self):
        selected = [{"chunk_id": 2, "extraction_id": 10, "ordinal": 2}]
        pool = [
            {"chunk_id": 1, "extraction_id": 10, "ordinal": 1},
            {"chunk_id": 3, "extraction_id": 10, "ordinal": 3},
            {"chunk_id": 4, "extraction_id": 10, "ordinal": 4},
        ]
        rows = expand_adjacent_accepted(
            selected, pool, max_neighbors=1, acceptance=lambda item: item["chunk_id"] == 3
        )
        self.assertEqual([row["chunk_id"] for row in rows], [2, 3])
        self.assertTrue(rows[1]["context_only"])


if __name__ == "__main__":
    unittest.main()
