"""Unit tests for the conservative query-processing public contract."""

import json
import unittest

from query_processing import ProcessedQuery, Turn, process_query


class QueryProcessingTests(unittest.TestCase):
    def test_fr_stub_preserves_original_and_serializes(self) -> None:
        query = "Quelle est la dose de Metformine 500 mg ?"

        result = process_query(query)

        self.assertIsInstance(result, ProcessedQuery)
        self.assertEqual(result.original, query)
        self.assertEqual(result.normalized, query)
        self.assertEqual(result.language, "fr")
        self.assertEqual(result.intent, "other")
        self.assertEqual(result.intent_confidence, 0.0)
        self.assertEqual(result.search_queries[0].text, query)
        self.assertEqual(result.search_queries[0].kind, "original")
        self.assertEqual(result.filters.country, "DZ")
        self.assertFalse(result.needs_clarification)
        self.assertEqual(result.pipeline_version, "0.1.0-stub")

        payload = result.to_dict()
        self.assertEqual(payload["original"], query)
        self.assertEqual(json.loads(result.to_json(indent=2))["original"], query)

    def test_ar_stub_preserves_drug_number_unit_and_negation(self) -> None:
        query = "هل يمكن إعطاء أملوديبين 5 mg لمن ليس لديه ارتفاع ضغط الدم؟"

        result = process_query(query)

        self.assertEqual(result.language, "ar")
        self.assertEqual(result.normalized, query)
        self.assertEqual(result.original, query)
        self.assertEqual(result.search_queries[0].text, query)
        self.assertEqual(result.entities, [])

    def test_mixed_stub_does_not_resolve_from_history(self) -> None:
        history = [
            Turn(role="user", text="Patient hypertendu"),
            Turn(role="assistant", text="La mesure est confirmée."),
        ]
        query = "What dose of Metformine chez cette femme?"

        result = process_query(query, history)

        self.assertEqual(result.language, "mixed")
        self.assertTrue(result.is_followup)
        self.assertFalse(result.resolved_from_history)
        self.assertEqual(result.normalized, query)

    def test_history_must_contain_turn_objects(self) -> None:
        with self.assertRaises(TypeError):
            process_query("Quel est le traitement ?", history=["bad"])


if __name__ == "__main__":
    unittest.main()
