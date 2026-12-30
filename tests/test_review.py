import csv, json, tempfile, unittest
from pathlib import Path

from evaluation import review
from evaluation.schema import effective_level, final_eligible


def mk(i, split="final", risk="numeric_dosage"):
    return {"case_id": i, "origin": "real_evidence", "split": split, "language": "fr", "question": "Q", "group_key": "g",
            "risk": risk, "answerability": "answerable", "expected_facts": ["f"],
            "evidence": [{"chunk_id": "c" + i, "issuer": "I", "edition": "E", "page": 1}],
            "verification": {"status": "ai_drafted", "reviewer_kind": "ai"}}


class ReviewTests(unittest.TestCase):
    def test_priority_and_export_apply_roundtrip(self):
        cases = [mk("a", "dev", "standard"), mk("b", "final"), mk("c", "final", "standard")]
        with tempfile.TemporaryDirectory() as d:
            sheet = Path(d) / "s.csv"
            n = review.export(cases, {"cb": "TEXT"}, sheet)
            rows = list(csv.DictReader(sheet.open(encoding="utf-8-sig")))
            self.assertEqual(n, 3)
            self.assertEqual([r["case_id"] for r in rows], ["b", "c", "a"])  # final high-risk first
            self.assertEqual(rows[0]["evidence_excerpt"], "TEXT")
            for r in rows:
                if r["case_id"] == "b":
                    r.update(decision="agree", reviewer_name="Dr X", reviewer_role="clinician", date="2026-12-22")
                if r["case_id"] == "c":
                    r.update(decision="agree", reviewer_name="Y", reviewer_role="human", date="2026-12-22")
                if r["case_id"] == "a":
                    r.update(decision="agree", reviewer_name="Z", reviewer_role="robot", date="2026-12-22")
            with sheet.open("w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=review.COLS); w.writeheader(); w.writerows(rows)
            new, probs = review.apply(cases, sheet)
            by = {c["case_id"]: c for c in new}
            self.assertEqual(effective_level(by["b"]), "clinician_verified")
            self.assertTrue(final_eligible(by["b"]))
            self.assertEqual(effective_level(by["c"]), "human_reviewed")
            self.assertEqual(effective_level(by["a"]), "ai_drafted")  # invalid role rejected
            self.assertEqual(len(probs), 1)
            self.assertEqual(cases[1]["verification"]["status"], "ai_drafted")  # input untouched


if __name__ == "__main__":
    unittest.main()
