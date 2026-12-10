import unittest

from retrieval.postprocessing import expand_adjacent_accepted


class AdjacentContextSafetyTests(unittest.TestCase):
    def test_missing_stream_metadata_is_not_treated_as_same_stream(self):
        selected = [{"chunk_id": 1, "extraction_id": None, "ordinal": 2, "section_id": 7}]
        pool = [{"chunk_id": 2, "extraction_id": None, "ordinal": 3, "section_id": 7}]
        rows = expand_adjacent_accepted(
            selected, pool, acceptance=lambda _row: True
        )
        self.assertEqual([row["chunk_id"] for row in rows], [1])

    def test_adjacent_passage_from_different_section_is_excluded(self):
        selected = [{"chunk_id": 1, "extraction_id": 9, "ordinal": 2, "section_id": 7}]
        pool = [{"chunk_id": 2, "extraction_id": 9, "ordinal": 3, "section_id": 8}]
        rows = expand_adjacent_accepted(
            selected, pool, acceptance=lambda _row: True
        )
        self.assertEqual([row["chunk_id"] for row in rows], [1])

    def test_accepted_neighbor_from_same_section_is_added(self):
        selected = [{"chunk_id": 1, "extraction_id": 9, "ordinal": 2, "section_id": 7}]
        pool = [{"chunk_id": 2, "extraction_id": 9, "ordinal": 3, "section_id": 7}]
        rows = expand_adjacent_accepted(
            selected, pool, acceptance=lambda _row: True
        )
        self.assertEqual([row["chunk_id"] for row in rows], [1, 2])
        self.assertTrue(rows[1]["context_only"])


if __name__ == "__main__":
    unittest.main()
