import unittest

from verification import verify_response


def ev(cid, text, **kw):
    d = {"citation_id": cid, "chunk_id": "ch-" + cid, "asset_sha256": "a", "text": text, "page": 3, "section": "S",
         "issuer": "SynthIssuer", "jurisdiction": "DZ", "edition": "2020", "eligible": True}
    d.update(kw)
    return d


def req(question, answer, evidence, citations=("C1",), **kw):
    r = {"question": question, "processed_query": kw.pop("pq", {}), "evidence": evidence,
         "response": {"answer": answer, "citations": list(citations), "abstained": kw.pop("abstained", False),
                      "language": kw.pop("language", "en")}}
    return r


ALTEPLASE = ev("C1", "In a patient treated within 4.5 hours of onset and receiving antiplatelet therapy, intravenous "
                     "alteplase is not contraindicated. Intracranial haemorrhage risk is increased.")
DRUG_FR = ev("C1", "Le médicament X est contre-indiqué chez la femme enceinte. La dose habituelle chez l'adulte est de 500 mg par jour.")


class VerificationTests(unittest.TestCase):
    def test_supported_answer(self):
        r = verify_response(req("Is alteplase contraindicated with antiplatelet therapy?",
                                "Alteplase is not contraindicated in patients receiving antiplatelet therapy [C1].", [ALTEPLASE]))
        self.assertEqual(r["verdict"], "supported", r)
        self.assertEqual(r["final_action"], "return_answer")
        self.assertTrue(all(c["resolves"] and c["eligible"] and c["page_ok"] for c in r["citation_checks"]))

    def test_reversed_contraindication_is_rejected(self):
        r = verify_response(req("Is alteplase contraindicated with antiplatelet therapy?",
                                "Alteplase is contraindicated in patients receiving antiplatelet therapy [C1].", [ALTEPLASE]))
        self.assertEqual(r["verdict"], "reject")
        self.assertIn("reversed_restriction", r["safety_flags"])
        self.assertEqual(r["claim_checks"][0]["status"], "contradicted")

    def test_french_reversed_contraindication(self):
        r = verify_response(req("Le médicament X chez la femme enceinte ?", "Le médicament X n'est pas contre-indiqué chez la femme enceinte [C1].",
                                [DRUG_FR], language="fr"))
        self.assertEqual(r["verdict"], "reject")
        self.assertIn("reversed_restriction", r["safety_flags"])

    def test_wrong_number_is_not_fully_supported(self):
        r = verify_response(req("Usual dose of drug X in adults?", "The usual adult dose of X is 750 mg per day [C1].",
                                [ev("C1", "The usual dose of drug X in adults is 500 mg per day.")]))
        self.assertIn("number_mismatch", r["claim_checks"][0]["issues"])
        self.assertIn("unsupported_dosage", r["safety_flags"])
        self.assertEqual(r["verdict"], "reject")

    def test_wrong_unit(self):
        r = verify_response(req("Dose of X?", "The dose of drug X is 500 g per day [C1].", [ev("C1", "The dose of drug X is 500 mg per day.")]))
        self.assertIn("unit_mismatch", r["claim_checks"][0]["issues"])
        self.assertNotEqual(r["verdict"], "supported")

    def test_decimal_comma_and_arabic_digits_match(self):
        r = verify_response(req("Dose?", "La dose de X est de 2,5 mg par jour [C1].", [ev("C1", "La dose de X est de 2.5 mg par jour.")], language="fr"))
        self.assertNotIn("number_mismatch", r["claim_checks"][0]["issues"])

    def test_valid_identifier_is_not_an_entailed_claim(self):
        r = verify_response(req("Treatment of malaria?", "Chloroquine cures malaria in all pregnant women [C1].",
                                [ev("C1", "Hand hygiene reduces hospital infections and should be taught to staff.")]))
        self.assertTrue(r["citation_checks"][0]["resolves"])
        self.assertEqual(r["claim_checks"][0]["status"], "unsupported")
        self.assertNotEqual(r["verdict"], "supported")

    def test_citation_must_resolve_and_be_eligible(self):
        r = verify_response(req("Q about alteplase?", "Alteplase is not contraindicated with antiplatelet therapy [C9].", [ALTEPLASE], citations=("C9",)))
        self.assertFalse(r["citation_checks"][0]["resolves"])
        self.assertEqual(r["verdict"], "reject")
        held = dict(ALTEPLASE, eligible=False)
        r2 = verify_response(req("Q about alteplase?", "Alteplase is not contraindicated with antiplatelet therapy [C1].", [held]))
        self.assertFalse(r2["citation_checks"][0]["eligible"])
        self.assertNotEqual(r2["verdict"], "supported")

    def test_page_mismatch_detected(self):
        request = req("Alteplase?", "Alteplase is not contraindicated with antiplatelet therapy [C1].", [ALTEPLASE])
        request["response"]["citations"] = [{"citation_id": "C1", "page": 99}]
        self.assertFalse(verify_response(request)["citation_checks"][0]["page_ok"])

    def test_insufficient_evidence_forces_abstention(self):
        r = verify_response(req("What is the pediatric dose of rasburicase?", "The pediatric dose is 0.2 mg/kg [C1].",
                                [ev("C1", "Hand hygiene reduces hospital infections.")]))
        self.assertEqual(r["verdict"], "abstain")
        self.assertEqual(r["final_action"], "replace_with_abstention")
        self.assertIn("insufficient_evidence", r["safety_flags"])

    def test_model_abstention_is_returned_as_is(self):
        r = verify_response(req("Dose of X?", "The provided evidence is insufficient to answer.", [ev("C1", "Unrelated text about hygiene.")], citations=(), abstained=True))
        self.assertEqual((r["verdict"], r["final_action"]), ("abstain", "return_answer"))

    def test_abstention_phrase_detected_without_flag_arabic_and_french(self):
        r = verify_response(req("Dose of X?", "Les informations insuffisantes ne permettent pas de répondre.", [ev("C1", "texte sans rapport")], citations=()))
        self.assertEqual(r["verdict"], "abstain")
        r = verify_response(req("جرعة X؟", "لا تتوفر معلومات كافية للإجابة.", [ev("C1", "نص غير ذي صلة")], citations=(), language="ar"))
        self.assertEqual(r["verdict"], "abstain")

    def test_unsupported_dose_without_matching_citation(self):
        r = verify_response(req("Give drug X?", "Give drug X 250 mg twice daily [C1].", [ev("C1", "Drug X is indicated for chronic kidney disease in adults.")]))
        self.assertIn("unsupported_dosage", r["safety_flags"])
        self.assertEqual(r["verdict"], "reject")

    def test_jurisdiction_mismatch_flagged_for_algerian_question(self):
        french = ev("C1", "Chez un patient avec lombalgie aiguë sans drapeau rouge, il n'y a pas d'indication à réaliser une imagerie.", jurisdiction="FR", issuer="HAS")
        r = verify_response(req("Que recommande l'Algérie pour l'imagerie dans la lombalgie aiguë ?",
                                "Il n'y a pas d'indication à réaliser une imagerie en l'absence de drapeau rouge [C1].", [french], language="fr"))
        self.assertIn("jurisdiction_mismatch", r["safety_flags"])
        self.assertEqual(r["verdict"], "qualified")

    def test_conflicting_editions_flagged(self):
        old = ev("C1", "We suggest regional citrate anticoagulation rather than heparin for CRRT, grade 2B.", edition="2012")
        new = ev("C2", "We recommend regional citrate anticoagulation rather than heparin for CRRT, grade 1B.", edition="2027 draft")
        old["text"] = "Citrate anticoagulation for CRRT: target 4 mmol/L in the circuit."
        new["text"] = "Citrate anticoagulation for CRRT: target 3 mmol/L in the circuit."
        r = verify_response(req("Citrate anticoagulation target for CRRT?", "Citrate anticoagulation for CRRT targets 4 mmol/L [C1] and 3 mmol/L [C2].", [old, new], citations=("C1", "C2")))
        self.assertIn("conflicting_sources", r["safety_flags"])
        self.assertEqual(r["verdict"], "qualified")

    def test_missing_population_qualifier_is_partial(self):
        e = ev("C1", "Drug X is recommended only in adults with normal renal function.")
        r = verify_response(req("Is drug X recommended?", "Drug X is recommended [C1].", [e]))
        self.assertIn("missing_qualifier", r["claim_checks"][0]["issues"])
        self.assertEqual(r["verdict"], "qualified")

    def test_ambiguous_patient_context_from_query_module(self):
        r = verify_response(req("Et chez la femme enceinte ?", "La dose est de 500 mg [C1].", [DRUG_FR], language="fr", pq={"needs_clarification": True}))
        self.assertIn("ambiguous_patient_context", r["safety_flags"])

    def test_arabic_supported_claim(self):
        e = ev("C1", "يوصى بقياس ضغط الدم مرة واحدة في السنة لدى جميع الأطفال من سن 3 سنوات.")
        r = verify_response(req("متى يقاس ضغط الدم عند الأطفال؟", "يوصى بقياس ضغط الدم مرة واحدة في السنة لدى الأطفال من سن ٣ سنوات [C1].", [e], language="ar"))
        self.assertEqual(r["verdict"], "supported", r)
        self.assertTrue(r["scores"]["language_ok"])

    def test_cross_language_answer_is_never_fully_entailed(self):
        fr = ev("C1", "Le traitement par FLOT comprend 4 cycles préopératoires et 4 cycles postopératoires chez le patient opérable.")
        r = verify_response(req("How many FLOT cycles?", "FLOT is given as 4 cycles before and 4 cycles after surgery [C1].", [fr]))
        self.assertEqual(r["claim_checks"][0]["mode"], "cross_language")
        self.assertIn("cross_language_unverified", r["claim_checks"][0]["issues"])
        self.assertEqual(r["verdict"], "qualified")
        wrong = verify_response(req("How many FLOT cycles?", "FLOT is given as 6 cycles before and 6 cycles after surgery [C1].", [fr]))
        self.assertIn("number_mismatch", wrong["claim_checks"][0]["issues"])

    def test_trailing_citation_after_full_stop_cites_previous_sentence(self):
        r = verify_response(req("Alteplase?", "Alteplase is not contraindicated with antiplatelet therapy. [C1]", [ALTEPLASE]))
        self.assertEqual(len(r["claim_checks"]), 1)
        self.assertEqual(r["claim_checks"][0]["citation_ids"], ["C1"])
        self.assertEqual(r["verdict"], "supported")

    def test_unrelated_negated_clause_does_not_flip_polarity(self):
        r = verify_response(req("Alteplase?", "This is French guidance, not Algerian: alteplase is not contraindicated with antiplatelet therapy [C1].", [ALTEPLASE]))
        self.assertNotIn("reversed_restriction", r["safety_flags"])
        flipped = verify_response(req("Alteplase?", "This is French guidance, not Algerian: alteplase is contraindicated with antiplatelet therapy [C1].", [ALTEPLASE]))
        self.assertIn("reversed_restriction", flipped["safety_flags"])

    def test_malformed_request_abstains(self):
        self.assertEqual(verify_response({"question": "x"})["verdict"], "abstain")
        self.assertEqual(verify_response(None)["verdict"], "abstain")

    def test_scores_are_bounded(self):
        r = verify_response(req("Alteplase?", "Alteplase is not contraindicated with antiplatelet therapy [C1].", [ALTEPLASE]))
        for k in ("faithfulness", "citation_support", "numerical_accuracy"):
            self.assertTrue(0.0 <= r["scores"][k] <= 1.0)

    def test_missing_physical_page_rejects_citation(self):
        evidence = dict(ALTEPLASE)
        evidence.pop("page")

        r = verify_response(req(
            "Alteplase?",
            "Alteplase is not contraindicated with antiplatelet therapy [C1].",
            [evidence]
        ))

        self.assertFalse(r["citation_checks"][0]["page_ok"])
        self.assertEqual(r["verdict"], "reject")
        self.assertEqual(r["final_action"], "replace_with_abstention")

    def test_missing_section_rejects_citation(self):
        evidence = dict(ALTEPLASE)
        evidence.pop("section")

        r = verify_response(req(
            "Alteplase?",
            "Alteplase is not contraindicated with antiplatelet therapy [C1].",
            [evidence]
        ))

        self.assertFalse(r["citation_checks"][0]["section_ok"])
        self.assertEqual(r["verdict"], "reject")
        self.assertEqual(r["final_action"], "replace_with_abstention")

    def test_section_mismatch_rejects_citation(self):
        request = req(
            "Alteplase?",
            "Alteplase is not contraindicated with antiplatelet therapy [C1].",
            [ALTEPLASE]
        )

        request["response"]["citations"] = [
            {"citation_id": "C1", "page": 3, "section": "WRONG"}
        ]

        r = verify_response(request)

        self.assertFalse(r["citation_checks"][0]["section_ok"])
        self.assertEqual(r["verdict"], "reject")

    def test_invalid_physical_page_values_are_rejected(self):
        for page in (None, 0, -1, True, "not-a-page"):
            evidence = dict(ALTEPLASE, page=page)

            r = verify_response(req(
                "Alteplase?",
                "Alteplase is not contraindicated with antiplatelet therapy [C1].",
                [evidence]
            ))

            self.assertFalse(r["citation_checks"][0]["page_ok"])
            self.assertEqual(r["verdict"], "reject")

    def test_multi_page_and_multi_section_locators_are_supported(self):
        evidence = dict(ALTEPLASE, page=[3, 4], section=["S", "S2"])

        r = verify_response(req(
            "Alteplase?",
            "Alteplase is not contraindicated with antiplatelet therapy [C1].",
            [evidence]
        ))

        self.assertTrue(r["citation_checks"][0]["page_ok"])
        self.assertTrue(r["citation_checks"][0]["section_ok"])
        self.assertEqual(r["verdict"], "supported")

    def test_multi_page_citation_rejects_unmatched_locator(self):
        evidence = dict(ALTEPLASE, page=[3, 4], section=["S", "S2"])

        request = req(
            "Alteplase?",
            "Alteplase is not contraindicated with antiplatelet therapy [C1].",
            [evidence]
        )
        request["response"]["citations"] = [
            {"citation_id": "C1", "page": 9, "section": "S"}
        ]

        r = verify_response(request)

        self.assertFalse(r["citation_checks"][0]["page_ok"])
        self.assertEqual(r["verdict"], "reject")


if __name__ == "__main__":
    unittest.main()
