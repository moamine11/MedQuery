"""Unit tests for the conservative query-processing public contract."""

import json
import unittest
from query_processing.language import detect_language
from query_processing.normalize import find_protected_terms, normalize_query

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
        self.assertEqual(result.pipeline_version, "0.2.0")

        payload = result.to_dict()
        self.assertEqual(payload["original"], query)
        self.assertEqual(json.loads(result.to_json(indent=2))["original"], query)

    def test_ar_stub_preserves_drug_number_unit_and_negation(self) -> None:
        query = "هل يمكن إعطاء أملوديبين 5 mg لمن ليس لديه ارتفاع ضغط الدم؟"

        result = process_query(query)

        self.assertEqual(result.language, "ar")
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

    def test_mixed_fr_ar_language_segments(self) -> None:
        language, segments, confidence = detect_language(
            "Quelle dose for this patient؟ وما الجرعة؟"
        )

        self.assertEqual(language, "mixed")
        self.assertGreater(confidence, 0.0)
        languages = {segment.language for segment in segments}
        self.assertIn("fr", languages)
        self.assertIn("ar", languages)
        self.assertTrue(all(segment.confidence >= 0.0 for segment in segments))

    def test_arabic_diacritics_and_digits_are_normalized(self) -> None:
        normalized, protected, negations = normalize_query(
            "مُعَالَجَة بلا ٥٠٠ mg"
        )

        self.assertEqual(normalized, "معالجة بلا 500 mg")
        self.assertIn("٥٠٠", [term.text for term in protected])

    def test_latin_medical_typo_is_corrected_but_protected_is_unchanged(self) -> None:
        original = "Metformine 500mg sans grossese"
        result = process_query(original)

        self.assertEqual(result.original, original)
        self.assertIn("Metformine", [term.text for term in result.protected_terms])
        self.assertIn("500", [term.text for term in result.protected_terms])
        self.assertIn("mg", [term.text for term in result.protected_terms])
        self.assertIn("grossesse", result.normalized)
        self.assertIn("Metformine", result.normalized)
        self.assertIn("500mg", result.normalized)
        negation_terms = [item.term for item in result.negations]
        self.assertIn("sans", negation_terms)

    def test_500mg_and_500_mg_remain_unmodified(self) -> None:
        for query in ("500mg", "500 mg", "dose 500 mg/kg"):
            normalized, protected, _ = normalize_query(query)
            self.assertEqual(normalized, query)
            kinds = [term.kind for term in protected]
            self.assertIn("number", kinds)
            self.assertIn("unit", kinds)

    def test_decimals_are_not_altered(self) -> None:
        for query in ("2,5 mg", "0.75 ml", "1/3 dose"):
            normalized, protected, _ = normalize_query(query)
            self.assertEqual(normalized, query)
            self.assertTrue(any(term.kind == "number" for term in protected))


if __name__ == "__main__":
    unittest.main()
