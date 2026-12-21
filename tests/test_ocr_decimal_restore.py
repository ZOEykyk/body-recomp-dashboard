import unittest

from nutrition_label_parser import parse_nutrition_label_text


def parse(text):
    parsed = parse_nutrition_label_text(text)
    return parsed["nutrition"], [w["code"] for w in parsed["warnings"]]


class OcrDecimalRestoreTest(unittest.TestCase):
    def test_protein_lost_decimal_restored_from_energy(self):
        # Real quick-camera read of 「たんぱく質 15.0g」 on a 103 kcal drink.
        n, codes = parse("1本(200ml)当たり\nエネルギー 103kcal\nたんぱく質 150g\n脂質 0g\n炭水化物 10.8g")
        self.assertEqual(n["protein_g"], 15.0)
        self.assertIn("ocr_decimal_point_restored", codes)

    def test_carbs_lost_decimal_restored_from_energy(self):
        # Real read of 「炭水化物36.7g」 on a 185 kcal rice ball.
        n, codes = parse("1包装当り 熱量 185kcal 蛋白質 5.5g 脂質 2.1g 炭水化物 367g")
        self.assertEqual(n["carbs_g"], 36.7)
        self.assertIn("ocr_decimal_point_restored", codes)

    def test_plausible_large_values_are_kept(self):
        n, codes = parse("1食分当たり エネルギー 780kcal たんぱく質 32g 脂質 20g 炭水化物 120g")
        self.assertEqual((n["protein_g"], n["fat_g"], n["carbs_g"]), (32.0, 20.0, 120.0))
        self.assertNotIn("ocr_decimal_point_restored", codes)

    def test_decimal_raw_values_are_never_rescaled(self):
        n, codes = parse("エネルギー 100kcal たんぱく質 55.5g")
        self.assertIsNone(n["protein_g"])
        self.assertIn("implausible_value_for_energy", codes)
        self.assertNotIn("ocr_decimal_point_restored", codes)

    def test_value_still_impossible_after_restore_is_rejected(self):
        n, codes = parse("エネルギー 20kcal たんぱく質 900g")
        self.assertIsNone(n["protein_g"])
        self.assertIn("implausible_value_for_energy", codes)

    def test_without_energy_only_large_protein_or_fat_is_restored(self):
        n, codes = parse("1本当たり たんぱく質 150g 脂質 12g 炭水化物 180g")
        self.assertEqual(n["protein_g"], 15.0)
        self.assertEqual(n["fat_g"], 12.0)
        self.assertEqual(n["carbs_g"], 180.0)
        self.assertEqual(codes.count("ocr_decimal_point_restored"), 1)

    def test_live_text_decimals_unaffected(self):
        n, codes = parse("1本当たり\nエネルギー 138kcal\nたんぱく質 25.0g\n脂質 0g\n炭水化物 9.6g")
        self.assertEqual((n["calories_kcal"], n["protein_g"], n["fat_g"], n["carbs_g"]), (138.0, 25.0, 0.0, 9.6))
        self.assertNotIn("ocr_decimal_point_restored", codes)


if __name__ == "__main__":
    unittest.main()
