import unittest

from retrieval.evaluation import calibrate_threshold, precision_at_k, recall_at_k, reciprocal_rank


class EvaluationTests(unittest.TestCase):
    def test_metrics(self):
        results = [{"chunk_id": "a"}, {"chunk_id": "x"}, {"chunk_id": "b"}]
        relevant = {"a", "b"}
        self.assertAlmostEqual(precision_at_k(results, relevant, 2), 0.5)
        self.assertAlmostEqual(recall_at_k(results, relevant, 2), 0.5)
        self.assertAlmostEqual(reciprocal_rank(results, relevant), 1.0)

    def test_mrr_uses_first_relevant(self):
        results = [{"chunk_id": "x"}, {"chunk_id": "a"}]
        self.assertAlmostEqual(reciprocal_rank(results, {"a"}), 0.5)

    def test_threshold_calibration_meets_precision_target(self):
        result = calibrate_threshold([(0.9, True), (0.8, True), (0.7, False)], minimum_precision=0.9)
        self.assertEqual(result["threshold"], 0.8)
        self.assertEqual(result["development_precision"], 1.0)


if __name__ == "__main__":
    unittest.main()
