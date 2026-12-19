import unittest

import text_quality_checks as checks

SENTENCE = "المراقبة الصحية في المدرسة تشمل الوقاية الدائمة من السمنة لدى الأطفال والمراهقين"


class TextQualityChecks(unittest.TestCase):
    def test_folds_glyphs_and_keeps_dose_characters(self):
        self.assertEqual(checks.fold_presentation_forms("\ufe8d\ufedf 10² µg"), "ال 10² µg")

    def test_reversed_arabic_is_detected(self):
        self.assertFalse(checks.is_reversed_arabic(SENTENCE))
        self.assertTrue(checks.is_reversed_arabic(SENTENCE[::-1]))

    def test_wrong_language_tag(self):
        french = "Poudre pour solution injectable " * 10
        self.assertTrue(checks.has_wrong_language_tag("ar", french))
        self.assertFalse(checks.has_wrong_language_tag("fr", french))
        self.assertFalse(checks.has_wrong_language_tag("ar", "court"))

    def test_broken_font_mapping(self):
        page = {"source_text": "\u01fc\u0623\u0646", "language": "ar"}
        self.assertIn("broken_font_mapping", checks.page_flags(page))


if __name__ == "__main__":
    unittest.main()
