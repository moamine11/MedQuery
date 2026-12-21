import unittest

from scripts.targeted_text_improvements import edit, fold, language, original_range, validate_spans


class TargetedTests(unittest.TestCase):
    def test_preserve_non_letters_and_units(self):
        suffix = " ١٢٫٥–10² µg/mL, ½ mg؛ ㎎ % −٠٫٥ (±) ﷼"
        text, changes = fold("ﺍﻟﻻ"+suffix)
        self.assertEqual(text, "اللا"+suffix)
        self.assertEqual(changes, [[2, 3, 2, 4]])
        self.assertEqual(fold(text), (text, []))

    def test_ligatures_and_boundaries(self):
        old = "xﻻyﻻz"
        new, changes = fold(old)
        self.assertEqual(new, "xلاyلاz")
        for i, j, expected in [(1, 2, (1, 2)), (2, 3, (1, 2)), (3, 4, (2, 3)),
                               (4, 6, (3, 4)), (6, 7, (4, 5)), (0, 7, (0, 5))]:
            self.assertEqual(original_range(i, j, changes), expected)

    def test_tags(self):
        fr = "les formes et les produits pour une voie sans poudre " * 8
        en = "the names of items that are on this list and in the appendix " * 8
        self.assertEqual(language("ar", fr), ("fr", None))
        self.assertEqual(language("ar", en), ("en", None))
        self.assertEqual(language("ar", fr+"باب"), ("ar", "mixed_script"))
        self.assertEqual(language("ar", "abc "*100), ("ar", "uncertain_language"))
        self.assertEqual(language("fr", "الباب "*60), ("ar", None))
        self.assertNotIn("language", edit(fr, "ar", True, {"broken_font_mapping"}))
        self.assertNotIn("language", edit(fr, "ar", True, set(), fr+"باب"))
        self.assertEqual(language("ar", "abc", True), ("ar", "insufficient_letters"))

    def test_two_span_reconstruction(self):
        p = dict(normalized_text="xﻻy", _map={"b": [dict(source_start=0, source_end=3, mode="identity",
                                                        normalized_start=0, normalized_end=3)]})
        c = dict(retrieval_text="xﻻ y", spans=[dict(span_no=i, source_anchor="b", physical_page=1,
            char_start=a, char_end=b) for i, a, b in [(1, 0, 2), (2, 2, 3)]])
        patch = edit(c["retrieval_text"], "ar", False, set())
        self.assertEqual(validate_spans(c, {1: p}, patch), [[1, 0, 3], [2, 4, 5]])
        with self.assertRaises(ValueError):
            validate_spans(c, {1: p}, dict(patch, text="xx y"))
