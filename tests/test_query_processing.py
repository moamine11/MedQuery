"""Unit tests for the conservative query-processing public contract."""

import json
import unittest
from query_processing.language import detect_language
from query_processing.normalize import find_protected_terms, normalize_query
from query_processing.entities import DictionaryEntityExtractor
from query_processing.intent import RuleIntentClassifier
from query_processing.negation import detect_negations
from query_processing.abbreviations import build_expanded_text, expand_abbreviations
from query_processing.rewrite import RuleBasedRewriter
from query_processing.filters import build_filters
from query_processing.eval.runner import load_dataset, run_evaluation

from query_processing import ProcessedQuery, Turn, process_query


class QueryProcessingTests(unittest.TestCase):
    def test_fr_stub_preserves_original_and_serializes(self) -> None:
        query = "Quelle est la dose de Metformine 500 mg ?"

        result = process_query(query)

        self.assertIsInstance(result, ProcessedQuery)
        self.assertEqual(result.original, query)
        self.assertEqual(result.normalized, query)
        self.assertEqual(result.language, "fr")
        self.assertEqual(result.intent, "dosage")
        self.assertGreater(result.intent_confidence, 0.0)
        self.assertEqual(result.search_queries[0].text, query)
        self.assertEqual(result.search_queries[0].kind, "original")
        self.assertEqual(result.filters.country, "DZ")
        self.assertFalse(result.needs_clarification)
        self.assertEqual(result.pipeline_version, "0.5.0")

        payload = result.to_dict()
        self.assertEqual(payload["original"], query)
        self.assertEqual(json.loads(result.to_json(indent=2))["original"], query)

    def test_ar_stub_preserves_drug_number_unit_and_negation(self) -> None:
        query = "هل يمكن إعطاء أملوديبين 5 mg لمن ليس لديه ارتفاع ضغط الدم؟"

        result = process_query(query)

        self.assertEqual(result.language, "ar")
        self.assertEqual(result.original, query)
        self.assertEqual(result.search_queries[0].text, query)
        self.assertGreater(len(result.entities), 0)

    def test_mixed_stub_does_not_resolve_from_history(self) -> None:
        history = [
            Turn(role="user", text="Patient hypertendu"),
            Turn(role="assistant", text="La mesure est confirmée."),
        ]
        query = "What dose of Metformine chez cette femme?"

        result = process_query(query, history)

        self.assertEqual(result.language, "mixed")
        self.assertFalse(result.is_followup)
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

    def test_entity_dictionary_fr_ar_en(self) -> None:
        extractor = DictionaryEntityExtractor()

        diseases = extractor.extract("Le patient DT2 prend Metformine")
        by_normalized = {entity.normalized for entity in diseases}
        self.assertIn("type 2 diabetes", by_normalized)
        self.assertIn("metformin", by_normalized)

        arabic = extractor.extract("مريض حامل يعاني من ارتفاع ضغط الدم")
        arabic_types = {entity.normalized for entity in arabic}
        self.assertIn("pregnancy", arabic_types)
        self.assertIn("hypertension", arabic_types)

    def test_entity_ner_interface_placeholder_is_replacable(self) -> None:
        class TestExtractor:
            def extract(self, text: str) -> list:
                return []

        self.assertEqual(TestExtractor().extract("anything"), [])

    def test_intent_classifier_all_categories(self) -> None:
        classifier = RuleIntentClassifier()
        cases = [
            ("Quel traitement pour le diabète ?", "treatment"),
            ("Quelle dose de metformine ?", "dosage"),
            ("Contre-indication chez la femme enceinte ?", "contraindication"),
            ("Quel suivi et monitoring ?", "monitoring"),
            ("Quel protocole officiel ?", "protocol_lookup"),
            ("ما الجرعة المناسبة؟", "dosage"),
            ("السلام عليكم", "other"),
        ]
        for query, expected in cases:
            intent, confidence = classifier.classify(query)
            self.assertEqual(intent, expected)
            if expected != "other":
                self.assertGreater(confidence, 0.0)

    def test_negation_scope_preserves_sans(self) -> None:
        query = "sans insuffisance rénale"
        negations = detect_negations(query)
        self.assertTrue(negations)
        self.assertIn("sans", negations[0].term)
        self.assertIn("insuffisance rénale", negations[0].scope)

        for cue in ("pas de diabète", "ne prends pas d'aspirine", "without asthma", "لا سكري", "عدم حمل"):
            detected = detect_negations(cue)
            self.assertTrue(detected)

        result = process_query("Metformine sans insuffisance rénale")
        self.assertTrue(result.negations)
        self.assertIn("sans insuffisance rénale", result.normalized)

    def test_unambiguous_abbreviation_expands_search_both_forms(self) -> None:
        expanded = build_expanded_text("Le patient HTA reçoit 500 mg")
        self.assertIn("HTA", expanded)
        self.assertIn("hypertension artérielle", expanded)

        _, ambiguities = expand_abbreviations("Le patient MS")
        self.assertEqual(len(ambiguities), 1)
        self.assertEqual(ambiguities[0].term, "MS")

        result = process_query("Le patient HTA prend Metformine")
        kinds = {search.kind for search in result.search_queries}
        self.assertIn("expanded", kinds)

    def test_fr_followup_keeps_drug_disease_and_adds_pregnancy(self) -> None:
        previous = process_query(
            "Dose de metformine chez le diabétique de type 2 ?"
        )
        history = [
            Turn(role="user", text="Dose de metformine chez le diabétique de type 2 ?", processed=previous)
        ]

        result = process_query("Et chez la femme enceinte ?", history)

        self.assertTrue(result.is_followup)
        self.assertTrue(result.resolved_from_history)
        self.assertFalse(result.needs_clarification)
        self.assertTrue(result.filters.population.pregnancy)
        normalized_entities = {entity.normalized for entity in result.entities}
        self.assertIn("metformin", normalized_entities)
        self.assertIn("type 2 diabetes", normalized_entities)
        self.assertIn("pregnancy", normalized_entities)

    def test_ar_followup_resolves_previous_context(self) -> None:
        previous = process_query("جرعة الأملوديبين عند مرضى الضغط")
        history = [
            Turn(role="user", text="جرعة الأملوديبين عند مرضى الضغط", processed=previous)
        ]

        result = process_query("وكذلك عند الحامل؟", history)

        self.assertTrue(result.is_followup)
        self.assertTrue(result.resolved_from_history)
        self.assertTrue(result.filters.population.pregnancy)
        normalized_entities = {entity.normalized for entity in result.entities}
        self.assertIn("amlodipine", normalized_entities)

    def test_ambiguous_followup_requests_clarification(self) -> None:
        previous = process_query("Metformine ou insuline chez le diabétique de type 2 ?")
        history = [
            Turn(role="user", text="Metformine ou insuline chez le diabétique de type 2 ?", processed=previous)
        ]

        result = process_query("Et chez la femme enceinte ?", history)

        self.assertTrue(result.is_followup)
        self.assertFalse(result.resolved_from_history)
        self.assertTrue(result.needs_clarification)
        self.assertTrue(result.ambiguities)

    def test_rewriter_always_keeps_original_and_normalized_and_caps_variants(self) -> None:
        rewriter = RuleBasedRewriter()
        result = process_query("HTA Metformine")
        variants = rewriter.rewrite(
            result.original,
            result.normalized,
            result.language,
            result.entities,
        )

        self.assertLessEqual(len(variants), 2)
        kinds = [search.kind for search in result.search_queries]
        self.assertIn("original", kinds)
        self.assertIn("normalized", kinds)

    def test_draft_evaluation_dataset_is_balanced_and_has_20_followups(self) -> None:
        rows = load_dataset()
        self.assertEqual(len(rows), 120)
        languages = {
            row["expected_language"]
            for row in rows
        }
        self.assertEqual(languages, {"fr", "ar", "en", "mixed"})
        counts = {
            language: sum(row["expected_language"] == language for row in rows)
            for language in languages
        }
        self.assertTrue(all(count == 30 for count in counts.values()))
        self.assertEqual(sum("history" in row for row in rows), 20)

    def test_offline_evaluation_runner_runs_without_database(self) -> None:
        metrics = run_evaluation()
        self.assertEqual(metrics["row_count"], 120)
        self.assertGreaterEqual(metrics["language_accuracy"], 0.0)
        self.assertLessEqual(metrics["language_accuracy"], 1.0)
        self.assertGreaterEqual(metrics["intent_macro_f1"], 0.0)
        self.assertLessEqual(metrics["intent_macro_f1"], 1.0)
        self.assertEqual(len(metrics["samples"]), 25)
        self.assertTrue(metrics["failures"] is not None)


class SafetyRegressionTests(unittest.TestCase):
    """Regression tests for meaning-changing defects found in the 0.4.0 review."""

    def _variants(self, query, history=None):
        return [v for v in process_query(query, history).search_queries if v.kind in ("rewritten", "expanded")]

    def test_negation_cue_stays_before_its_scope_in_every_variant(self):
        for query, cue, first in [
            ("Sans insuffisance rénale, puis-je donner l'amoxicilline 1 g ?", "Sans", "insuffisance"),
            ("Pas de méthotrexate chez la femme enceinte", "Pas de", "méthotrexate"),
            ("No aspirin after stroke", "No", "aspirin"),
        ]:
            for variant in self._variants(query):
                self.assertRegex(variant.text, rf"{cue}\s+{first}", f"{query!r} -> {variant.text!r}")

    def test_negation_scope_stops_at_clause_boundary(self):
        result = process_query("Sans insuffisance rénale, puis-je donner l'amoxicilline 1 g ?")
        self.assertEqual([(n.term, n.scope) for n in result.negations], [("Sans", "insuffisance rénale")])

    def test_cross_language_variant_never_drops_negation_or_dose(self):
        negated = process_query("Sans insuffisance rénale, puis-je donner l'amoxicilline 1 g ?")
        self.assertFalse([v for v in negated.search_queries if v.language == "ar"])
        dosed = process_query("Quelle est la dose de metformine 500 mg chez le diabétique de type 2 ?")
        arabic = [v for v in dosed.search_queries if v.language == "ar"]
        self.assertTrue(arabic and all("500 mg" in v.text for v in arabic))
        self.assertFalse([v for v in arabic if v.text.rstrip().endswith(" 2")])  # "type 2" is carried by the entity

    def test_elision_l_is_not_a_unit_and_drugs_are_not_respelled(self):
        result = process_query("Sans insuffisance rénale, puis-je donner l'amoxicilline 1 g ?")
        self.assertNotIn("l", [t.text for t in result.protected_terms if t.kind == "unit"])
        self.assertEqual(process_query("No aspirin after stroke").normalized, "No aspirin after stroke")
        paracetamol = process_query("Paracétamol 10 mg/kg chez l'enfant")
        self.assertIn("Paracétamol", [t.text for t in paracetamol.protected_terms if t.kind == "drug"])
        self.assertIn("10", [t.text for t in paracetamol.protected_terms])

    def test_arabic_negation_has_word_boundaries(self):
        self.assertEqual(process_query("هل يعطى الاسبرين عند الحساسية؟").negations, [])
        self.assertTrue(process_query("بدون قصور كلوى هل يعطى السيفترياكسون 1 g؟").negations)

    def test_followup_without_history_requests_clarification(self):
        for query in ("Et chez la femme enceinte ?", "Et après 65 ans ?", "ماذا عن المراهق؟"):
            result = process_query(query)
            self.assertTrue(result.is_followup, query)
            self.assertTrue(result.needs_clarification, query)
            self.assertFalse(result.resolved_from_history, query)

    def test_self_contained_question_is_not_a_followup(self):
        result = process_query("Et la metformine chez l'enfant ?")
        self.assertFalse(result.needs_clarification)
        self.assertFalse(process_query("Sans insuffisance rénale, puis-je donner l'amoxicilline 1 g ?").is_followup)

    def test_resolved_followup_keeps_its_negation(self):
        history = [Turn(role="user", text="Dose de metformine chez le diabétique de type 2 ?")]
        result = process_query("Et sans insuffisance rénale ?", history)
        self.assertTrue(result.resolved_from_history)
        self.assertIn("sans insuffisance rénale", result.normalized)

    def test_single_language_questions_are_not_mixed(self):
        self.assertEqual(process_query("Quel traitement contre l'HTA chez un patient hypertendu ?").language, "fr")
        self.assertEqual(process_query("What dose of metformin 500 mg in type 2 diabetes?").language, "en")
        self.assertEqual(process_query("Treatment du diabète DT2 with 10 mg metformine").language, "mixed")

    def test_intent_ignores_negated_contraindication_and_handles_safety(self):
        self.assertEqual(process_query("Dose de salbutamol dans l'asthme sans contre-indication ?").intent, "dosage")
        self.assertEqual(process_query("Is salbutamol safe in asthma during pregnancy?").intent, "contraindication")


if __name__ == "__main__":
    unittest.main()
