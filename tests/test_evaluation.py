import unittest

from evaluation.schema import effective_level, final_eligible, group_key, needs_independent_review, track_of, validate_case
from evaluation.splits import assign_balanced, assign_splits, check_group_consistency, check_leakage, seal


def case(i, split="dev", **kw):
    c = {"case_id": i, "origin": "synthetic", "split": split, "language": "fr",
         "question": "Q?", "group_key": "g_x", "answerability": "insufficient",
         "verification": {"status": "draft", "reviewer_kind": "none"}}
    c.update(kw)
    return c


class EvaluationTests(unittest.TestCase):
    def test_group_key_ignores_edition_year(self):
        self.assertEqual(group_key("HAS", "Hypertension 2016"), group_key("has", "Hypertension  2023 (update)"))
        self.assertNotEqual(group_key("HAS", "Hypertension"), group_key("WHO", "Hypertension"))

    def test_valid_synthetic(self):
        self.assertEqual(validate_case(case("a")), [])

    def test_real_case_needs_full_provenance(self):
        c = case("r", origin="real_evidence", answerability="answerable", expected_facts=["f"],
                 evidence=[{"asset_sha256": "a", "chunk_id": "c", "issuer": "HAS", "page": 3, "quote_sha256": "q"}])
        self.assertIn("evidence[0] needs edition or published_on", validate_case(c))
        c["evidence"][0]["edition"] = "2019"
        self.assertEqual(validate_case(c), [])

    def test_reviewed_needs_reviewer(self):
        c = case("a", verification={"status": "ai_reviewed", "reviewer_kind": "ai"})
        self.assertIn("reviewed case needs reviewer and date", validate_case(c))

    def test_synthetic_cannot_cite_real_assets(self):
        c = case("a", evidence=[{"asset_sha256": "abc"}])
        self.assertIn("synthetic case must not reference real assets", validate_case(c))

    def test_split_is_deterministic_and_group_level(self):
        g = [f"g{i}" for i in range(200)]
        self.assertEqual(assign_splits(g), assign_splits(list(reversed(g))))
        self.assertEqual(set(assign_splits(g).values()), {"dev", "final", "reserved"})

    def test_group_spanning_splits_detected(self):
        self.assertTrue(check_group_consistency([case("a", "dev"), case("b", "final")]))

    def test_balanced_split_is_near_target(self):
        sizes = {f"g{i}": 1 + i % 5 for i in range(30)}
        out = assign_balanced(sizes)
        tot = sum(sizes.values())
        for name, frac in (("dev", .4), ("final", .4), ("reserved", .2)):
            got = sum(n for u, n in sizes.items() if out[u] == name) / tot
            self.assertLess(abs(got - frac), 0.08)
        self.assertEqual(out, assign_balanced(dict(reversed(list(sizes.items())))))

    def test_effective_level_is_honest(self):
        v = {"status": "ai_reviewed", "reviewer_kind": "ai", "reviewer": "x", "date": "d"}
        self.assertEqual(effective_level(case("a", verification=v)), "ai_drafted")
        self.assertEqual(effective_level(case("a", verification=v, independent_review=True)), "ai_reviewed")
        self.assertEqual(effective_level(case("a", verification={"status": "human_reviewed", "reviewer_kind": "human"})), "human_reviewed")

    def test_final_eligibility_gates_high_risk(self):
        r = dict(origin="real_evidence", verification={"status": "ai_reviewed", "reviewer_kind": "ai", "reviewer": "x", "date": "d"}, independent_review=True)
        self.assertTrue(final_eligible(case("a", risk="standard", **r)))
        self.assertFalse(final_eligible(case("b", risk="numeric_dosage", **r)))
        self.assertTrue(final_eligible(case("c", risk="numeric_dosage", **{**r, "verification": {"status": "clinician_verified", "reviewer_kind": "clinician"}})))
        self.assertFalse(final_eligible(case("d", track="knowledge_generated", **r)))
        self.assertTrue(needs_independent_review(case("e", answerability="conflicting")))

    def test_knowledge_generated_rules(self):
        k = case("k", track="knowledge_generated")
        self.assertIn("knowledge_generated case must set ground_truth='unverified'", validate_case(k))
        k.update(ground_truth="unverified", split="final")
        self.assertIn("knowledge_generated case cannot be in the final split", validate_case(k))
        k.update(split="dev", evidence=[{"chunk_id": "c"}])
        self.assertIn("knowledge_generated case must not carry evidence or citations", validate_case(k))
        self.assertEqual(track_of({"origin": "synthetic"}), "synthetic_query")

    def test_extra_groups_checked(self):
        cs = [case("a", "final", group_key="g1", extra_group_keys=["g9"])]
        self.assertEqual(check_leakage(cs, {"g9"}), ["g9"])
        self.assertTrue(check_group_consistency(cs + [case("b", "dev", group_key="g9")]))

    def test_leakage_and_seal(self):
        cs = [case("a", "final", group_key="g1")]
        self.assertEqual(check_leakage(cs, {"g1", "g2"}), ["g1"])
        self.assertEqual(check_leakage(cs, {"g2"}), [])
        self.assertEqual(seal(cs)["count"], 1)
        self.assertEqual(seal(cs)["manifest_sha256"], seal(cs)["manifest_sha256"])


if __name__ == "__main__":
    unittest.main()
