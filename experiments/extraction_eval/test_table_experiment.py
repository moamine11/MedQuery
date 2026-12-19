import unittest

import table_experiment


class TableValidationTests(unittest.TestCase):
    def test_nearby_grid_lines_are_merged(self):
        self.assertEqual(
            table_experiment.merge_nearby_lines([90, 204, 1300, 1314], 18),
            [90, 204, 1307],
        )

    def test_gold_rows_align_by_code_when_ocr_row_number_is_wrong(self):
        prediction = table_experiment.validate_rows("sample:4", [{
            "row_number": "4",
            "code": "13 G 045",
            "dci": "PARACETAMOL",
            "form": "COMPRIME",
            "strength": "500MG",
        }], {"comprime"})[0]
        aligned = table_experiment.align_rows_by_identity([{
            "row_number": "43",
            "code": "13 G 045",
        }], [prediction])

        self.assertIs(aligned[0], prediction)

    def test_strength_pattern_accepts_expected_units_without_repairing_misreads(self):
        pattern = table_experiment.STRENGTH_PATTERN
        self.assertTrue(pattern.fullmatch("500MG"))
        self.assertTrue(pattern.fullmatch("250MG/5ML"))
        self.assertTrue(pattern.fullmatch("600 000 UI"))
        self.assertTrue(pattern.fullmatch("500 000UI/5ML"))
        self.assertTrue(pattern.fullmatch("1/8G. DE POUDRE"))
        self.assertTrue(pattern.fullmatch("100MG**/12,5MG**/ML"))
        self.assertTrue(pattern.fullmatch("3% (150MG/5ML)"))
        self.assertTrue(pattern.fullmatch("200MG/STICK"))
        self.assertTrue(pattern.fullmatch("1000MG/FL. DE POUDRE.**"))
        self.assertTrue(pattern.fullmatch("100MG/ML (1G/10ML - 5G/50ML)"))
        self.assertFalse(pattern.fullmatch("25�G/HEURE"))
        self.assertFalse(pattern.fullmatch("600000101"))
        self.assertFalse(pattern.fullmatch("250MG/SML"))

    def test_cells_keep_raw_text_and_fail_closed_when_rules_do_not_match(self):
        rows = table_experiment.validate_rows("sample:1", [{
            "row_number": "1",
            "code": "13 G 054",
            "dci": "PARACETAMOL",
            "form": "COMPRIME",
            "strength": "SO00MG",
        }], {"comprime"})

        strength = rows[0]["cells"]["strength"]
        self.assertEqual(strength["raw"], "SO00MG")
        self.assertTrue(strength["uncertain"])
        self.assertEqual(rows[0]["text"], "1 | 13 G 054 | PARACETAMOL | COMPRIME | SO00MG")

    def test_non_sequential_row_number_is_uncertain(self):
        rows = table_experiment.validate_rows("sample:2", [
            {
                "row_number": "1",
                "code": "13 G 054",
                "dci": "A",
                "form": "COMPRIME",
                "strength": "500MG",
            },
            {
                "row_number": "3",
                "code": "13 G 055",
                "dci": "B",
                "form": "SIROP",
                "strength": "250MG/5ML",
            },
        ], {"comprime", "sirop"})

        self.assertFalse(rows[0]["cells"]["row_number"]["uncertain"])
        self.assertTrue(rows[1]["cells"]["row_number"]["uncertain"])

    def test_unnumbered_section_does_not_break_next_row_sequence(self):
        rows = table_experiment.validate_rows("sample:3", [
            {
                "row_number": "1",
                "code": "13 G 054",
                "dci": "A",
                "form": "COMPRIME",
                "strength": "500MG",
            },
            {
                "row_number": "",
                "code": "",
                "dci": "ANTIINFLAMMATOIRES",
                "form": "",
                "strength": "",
            },
            {
                "row_number": "2",
                "code": "13 G 055",
                "dci": "B",
                "form": "SIROP",
                "strength": "250MG/5ML",
            },
        ], {"comprime", "sirop"})

        self.assertTrue(rows[1]["cells"]["row_number"]["uncertain"])
        self.assertFalse(rows[2]["cells"]["row_number"]["uncertain"])


if __name__ == "__main__":
    unittest.main()
