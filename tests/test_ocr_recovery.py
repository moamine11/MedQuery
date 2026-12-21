"""Focused unit and private integration checks after scripts.ocr_recovery."""
import unittest
from scripts import ocr_recovery as o


class Recovery(unittest.TestCase):
    def test_identity(self):
        a = dict(asset_sha256="a", physical_page="7")
        b = dict(asset_sha256="b", physical_page=7)
        self.assertEqual(len(o.unique([a,b],o.page)),2)
        with self.assertRaises(ValueError):
            o.unique([a,dict(a,physical_page=7)],o.page)

    def test_numbers(self):
        for t in ("5 10", "10 5 5", "10.5", "10 ٥", "10 -5"):
            self.assertNotEqual(o.numbers("10 5"),o.numbers(t))

    def test_frozen(self):
        i = o.pilot.Similarity()
        text = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda"
        i.add(0,o.pilot.shingles(text))
        self.assertTrue(o.frozen_match(text+" extra",set(),i))
        self.assertTrue(o.frozen_match(" A  B ",{"a b"},i))

    def test_mixed(self):
        p = dict(language="ar",source_text="the with in of by for and "*20+"ع")
        s = dict(original_tag="ar",suggested_tag="en",confidence="high")
        self.assertEqual(o.tag(p,{},s),("mixed_script","ar"))

    @unittest.skipUnless((o.BASE/"candidate-v1/register.jsonl").is_file(), "private register unavailable")
    def test_register(self):
        data = list(o.rows(o.BASE/"candidate-v1/register.jsonl"))
        self.assertEqual(len(o.unique(data,lambda r:r["grid"])),1043)
        self.assertEqual(sum(bool(r["verified_strength"]) for r in data),68)
        self.assertEqual(sum(len(r["reviews"]) for r in data),70)
        self.assertFalse(any(r["full_row_verified"] or r["retrieval"] or r["training"] for r in data))
        fix, = [r for r in data if r["correction"]]
        self.assertEqual(fix["verified_strength"],fix["correction"]["value"])
        self.assertNotEqual(fix["verified_strength"],fix["reviews"][0]["strength"])
        pg = [r for r in data if "accepted_pg" in r["flags"]]
        self.assertEqual(len(pg),2)
        self.assertEqual(sum(r["verified_strength"] is None for r in pg),1)
        self.assertTrue(all("PG" not in (r["verified_strength"] or "") for r in pg))

    @unittest.skipUnless((o.BASE/"candidate-v1/arabic.jsonl").is_file(), "private overlay unavailable")
    def test_pages(self):
        data = list(o.rows(o.BASE/"candidate-v1/arabic.jsonl"))
        self.assertEqual(len(o.unique(data,lambda r:(r["asset"],r["page"]))),351)
        for r in data:
            self.assertEqual(o.page(r["proposal"]),(r["asset"],r["page"]))
            self.assertFalse(r["training"] or r["retrieval"] or r["split"])
            self.assertNotIn("vector",r)
            if r["requires_reembedding"]:
                self.assertIn("unmapped_ocr",r["flags"])
                self.assertEqual("numbers_changed" in r["flags"],
                                 o.numbers(r["source_text"]) != o.numbers(r["proposal"]["text"]))
            for c in r["original_refs"]:
                spans = [s for s in c["spans"] if s["physical_page"] == r["page"]]
                self.assertTrue(spans)
                for s in spans:
                    self.assertTrue(0 <= s["char_start"] < s["char_end"] <= len(r["source_text"]))
