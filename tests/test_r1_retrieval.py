import unittest

from retrieval.r1 import (
    R1BM25Retriever,
    R1HybridRetriever,
    build_verification_evidence,
    convert_c_labels_to_dalil,
    infer_country,
    map_dalil_categories,
    map_r1_row_to_passage,
    normalize_publisher,
)
from verification.verify import verify_response


class TestR1RetrievalAdapter(unittest.TestCase):
    def test_publisher_and_category_normalization(self):
        self.assertEqual(normalize_publisher("HAS"), "Haute Autorité de Santé (HAS)")
        self.assertEqual(normalize_publisher("Haute Autorité de Santé"), "Haute Autorité de Santé (HAS)")
        self.assertEqual(normalize_publisher("WHO"), "World Health Organization (WHO)")
        self.assertEqual(normalize_publisher("World Health Organization"), "World Health Organization (WHO)")
        self.assertEqual(normalize_publisher("Ministère de la Santé (Algérie), DGSSRH"), "Ministère de la Santé (Algérie)")
        self.assertEqual(normalize_publisher("unknown"), "Unknown")

        self.assertEqual(map_dalil_categories("therapeutic_guidelines", "World Health Organization (WHO)"), ["therapeutic", "who"])
        self.assertEqual(map_dalil_categories("clinical_protocols_ministry_directives", "Ministère de la Santé (Algérie)"), ["moh"])
        self.assertEqual(infer_country("Ministère de la Santé (Algérie)"), "DZ")
        self.assertEqual(infer_country("Haute Autorité de Santé (HAS)"), "FR")

    def test_row_mapping_and_bm25_to_verification_and_dalil(self):
        row = {
            "chunk_id": "abc1234567890def00001",
            "asset_sha256": "a" * 64,
            "digest": "d1",
            "language": "fr",
            "retrieval_text": "La metformine est le traitement de première intention du diabète de type 2 chez l'adulte sans insuffisance rénale sévère.",
            "document_key": "doc-t2d",
            "title": "Guide Diabète Type 2",
            "publisher": "Ministère de la Santé (Algérie), DGSSRH",
            "publisher_norm": "Ministère de la Santé (Algérie)",
            "evidence_role": "clinical_candidate",
            "currency": "unverified",
            "temporary": False,
            "spans": [{"physical_page": 12, "bbox": [10.0, 20.0, 300.0, 40.0], "char_start": 0, "char_end": 120}],
            "section_label": "3.2",
            "heading": "Première intention",
            "ordinal": 1,
            "source_path": "algeria/diabete.pdf",
            "edition_label": "2024",
            "published_on": "2024-05-01",
            "specialty": "endocrinology",
            "source_type": "therapeutic_guidelines",
        }
        passage = map_r1_row_to_passage(row)
        self.assertEqual(passage["issuer_country_code"], "DZ")
        self.assertEqual(passage["page"], 12)

        retriever = R1BM25Retriever([passage])
        hits = retriever.search(["metformine diabète type 2"], top_k=3)
        self.assertEqual(len(hits), 1)

        evidence = build_verification_evidence(hits)
        self.assertEqual(evidence[0]["citation_id"], "C1")

        answer_c = "La metformine est le traitement de première intention du diabète de type 2 chez l'adulte sans insuffisance rénale sévère [C1]."
        verdict = verify_response({
            "question": "Quel traitement de première intention pour le diabète de type 2 ?",
            "processed_query": {"language": "fr", "clarification_needed": False},
            "evidence": evidence,
            "response": {"answer": answer_c, "citations": ["C1"], "abstained": False, "language": "fr"},
        })
        self.assertEqual(verdict["verdict"], "supported")
        self.assertEqual(verdict["final_action"], "return_answer")

        converted, dalil_cites = convert_c_labels_to_dalil(answer_c, evidence, hits)
        self.assertIn("[1]", converted)
        self.assertNotIn("[C1]", converted)
        self.assertEqual(len(dalil_cites), 1)
        self.assertEqual(dalil_cites[0]["page"], 12)
        self.assertEqual(dalil_cites[0]["highlight"]["bbox"], [10.0, 20.0, 300.0, 40.0])

    def test_hybrid_rrf_fuses_dense_and_bm25_cross_language(self):
        p_fr = map_r1_row_to_passage({
            "chunk_id": "c-fr-hta",
            "asset_sha256": "b" * 64,
            "digest": "d2",
            "language": "fr",
            "retrieval_text": "Chez l'adulte hypertendu, les diurétiques thiazidiques ou IEC sont recommandés en première intention.",
            "title": "Protocole HTA Algérie",
            "publisher": "Ministère de la Santé (Algérie)",
            "evidence_role": "clinical_candidate",
            "spans": [{"physical_page": 5, "bbox": [0, 0, 100, 20]}],
            "source_type": "clinical_protocols_ministry_directives",
        })
        p_en = map_r1_row_to_passage({
            "chunk_id": "c-en-asthma",
            "asset_sha256": "c" * 64,
            "digest": "d3",
            "language": "en",
            "retrieval_text": "Inhaled corticosteroids are first-line controller therapy for persistent asthma.",
            "title": "GINA Asthma",
            "publisher": "GINA",
            "evidence_role": "clinical_candidate",
            "spans": [{"physical_page": 18, "bbox": [0, 0, 100, 20]}],
            "source_type": "therapeutic_guidelines",
        })

        class FakeDense:
            def search(self, query, *, top_k=30, filters=None):
                hit = dict(p_fr)
                hit["cosine_score"] = 0.89
                hit["score"] = 0.89
                return [hit]

        hybrid = R1HybridRetriever([p_fr, p_en], dense_retriever=FakeDense())
        self.assertEqual(hybrid.mode, "hybrid_e5_bm25")
        # Arabic query has 0 BM25 overlap with French text, yet Dense E5 rescues it!
        hits = hybrid.search(["ما هو علاج ارتفاع ضغط الدم؟"], original_query="ما هو علاج ارتفاع ضغط الدم؟", top_k=3)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["chunk_id"], "c-fr-hta")
        self.assertAlmostEqual(hits[0]["cosine_score"], 0.89)
        self.assertEqual(hits[0]["issuer_country_code"], "DZ")


if __name__ == "__main__":
    unittest.main()
