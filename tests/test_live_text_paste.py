"""Live Text paste path: real iPhone-style transcripts of Japanese nutrition labels.

The fixtures are VisionKit (Live Text "copy all") transcripts of real product photos,
trimmed to the nutrition panel plus nearby package noise. They pin the three layouts
Live Text produces: one row per line, label/value on alternating lines, and all row
names followed by all values (column order).
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from label_ocr_runtime import (  # noqa: E402
    MAX_PASTED_LABEL_TEXT_CHARS,
    LabelOcrError,
    capture_label_text,
)
from nutrition_label_parser import NUTRITION_LABEL_PARSER_VERSION, parse_nutrition_label_text  # noqa: E402


CHOCOLATE_BOX = """FSC
FSC° C081641
栄養成分表示 1箱（63g）当たり
エネルギー 345kcal
たんぱく質 4.9g
脂質
（推定值）
20.5g
炭水化物
35.0g
食塩相量
0.3g
"""

PROTEIN_DRINK_COLUMNS = """パク質です。脂
100mlのもの栄養成分表示
エネルギー
たんぱく質
脂
質
炭水化物
- 糖類
食塩相当量
カルシウム
ビタミンB1
ビタミンB6
ビタミンD
たんぱく質中の
リジ
ン
肪0とは脂質0.5g未満
です（食品表示基）
1本（240mlあたり
138kca
2
25.0g
0g
9.6g
7.4g
0.31g
744mg
"""

TEA_BOTTLE_ALTERNATING = """エネルギー
43kcal
たんぱく質
0.8g
脂質
0~1g
炭水化物
8.9g
食塩相当量
0.08g
栄養成分表示
（製品100ml当たり）
HOT用
"""


def _core(text: str) -> tuple[dict, set[str]]:
    parsed = parse_nutrition_label_text(text)
    nutrition = parsed["nutrition"]
    core = {key: nutrition[key] for key in ("basis", "calories_kcal", "protein_g", "fat_g", "carbs_g")}
    return core, {warning["code"] for warning in parsed["warnings"]}


class LiveTextTranscriptTests(unittest.TestCase):
    def test_parser_version(self) -> None:
        self.assertEqual(NUTRITION_LABEL_PARSER_VERSION, "1.5")

    def test_row_layout_with_note_between_label_and_value(self) -> None:
        core, _ = _core(CHOCOLATE_BOX)
        self.assertEqual(
            core,
            {"basis": "per_package", "calories_kcal": 345.0, "protein_g": 4.9, "fat_g": 20.5, "carbs_g": 35.0},
        )

    def test_column_layout_is_paired_and_review_required(self) -> None:
        core, codes = _core(PROTEIN_DRINK_COLUMNS)
        self.assertEqual(
            core,
            {"basis": "per_package", "calories_kcal": 138.0, "protein_g": 25.0, "fat_g": 0.0, "carbs_g": 9.6},
        )
        self.assertIn("column_layout_paired", codes)
        self.assertIn("ocr_energy_unit_truncated", codes)
        self.assertNotIn("multiple_values", codes)

    def test_alternating_layout_with_range_value(self) -> None:
        core, codes = _core(TEA_BOTTLE_ALTERNATING)
        self.assertEqual(
            core,
            {"basis": "per_100ml", "calories_kcal": 43.0, "protein_g": 0.8, "fat_g": 1.0, "carbs_g": 8.9},
        )
        self.assertIn("range_value_upper_bound", codes)


class ParserRuleTests(unittest.TestCase):
    def test_threshold_claim_is_not_a_value(self) -> None:
        core, codes = _core("脂肪0とは脂質0.5g未満\n脂質 0g\nエネルギー 5kcal以下\nエネルギー 20kcal")
        self.assertEqual(core["fat_g"], 0.0)
        self.assertEqual(core["calories_kcal"], 20.0)
        self.assertNotIn("multiple_values", codes)

    def test_truncated_kcal_requires_energy_label(self) -> None:
        self.assertEqual(_core("エネルギー 138kca")[0]["calories_kcal"], 138.0)
        self.assertIsNone(_core("内容 138kca")[0]["calories_kcal"])

    def test_wave_dash_range(self) -> None:
        self.assertEqual(_core("脂質 0〜1.5g")[0]["fat_g"], 1.5)

    def test_counter_basis_with_size_note(self) -> None:
        cases = {
            "1本(240ml)あたり": "per_package",
            "1本（240mlあたり": "per_package",
            "1箱（63g）当たり": "per_package",
            "1袋(100g)当たり": "per_package",
            "1杯(200ml)当たり": "per_serving",
            "1枚当たり": "per_item",
            "11本当たり": "unknown",
        }
        for text, basis in cases.items():
            with self.subTest(text=text):
                self.assertEqual(_core(text)[0]["basis"], basis)

    def test_column_pairing_stops_at_unknown_row(self) -> None:
        text = "エネルギー\nたんぱく質\n脂質\nカルシウム\n炭水化物\n100kcal\n5.0g\n3.0g\n200mg\n10.0g"
        core, codes = _core(text)
        self.assertEqual(core["calories_kcal"], 100.0)
        self.assertEqual(core["protein_g"], 5.0)
        self.assertEqual(core["fat_g"], 3.0)
        self.assertIsNone(core["carbs_g"])
        self.assertIn("column_layout_paired", codes)

    def test_column_pairing_rejects_unit_mismatch(self) -> None:
        # A dropped row name would shift values; the mg value breaks pairing there.
        text = "エネルギー\nたんぱく質\nナトリウム\n脂質\n100kcal\n5.0g\n3.0g\n120mg"
        core, _ = _core(text)
        self.assertEqual(core["protein_g"], 5.0)
        self.assertIsNone(core["fat_g"])

    def test_bare_digit_with_lost_unit_stops_pairing_instead_of_shifting(self) -> None:
        core, _ = _core("エネルギー\nたんぱく質\n脂質\n炭水化物\n100kcal\n5g\n3\n20g")
        self.assertEqual(core["protein_g"], 5.0)
        self.assertNotEqual(core["fat_g"], 20.0)
        self.assertIsNone(core["carbs_g"])

    def test_parenthesized_per_100_basis_still_detected(self) -> None:
        self.assertEqual(_core("栄養成分表示（100g当たり）\n脂質 3g")[0]["basis"], "per_100g")
        self.assertEqual(_core("栄養成分表示(100ml当たり)\n脂質 3g")[0]["basis"], "per_100ml")

    def test_threshold_check_does_not_cross_lines_or_match_unrelated_words(self) -> None:
        self.assertEqual(_core("脂質 3g\n未開封で保存")[0]["fat_g"], 3.0)
        self.assertEqual(_core("脂質 3g\n以下の点にご注意")[0]["fat_g"], 3.0)

    def test_no_pairing_for_short_label_runs(self) -> None:
        _, codes = _core("エネルギー\nたんぱく質\n100kcal\n5.0g")
        self.assertNotIn("column_layout_paired", codes)


class PastedTextProviderTests(unittest.TestCase):
    def test_capture_label_text_builds_label_ocr_candidate_without_image(self) -> None:
        result = capture_label_text(TEA_BOTTLE_ALTERNATING, suggested_name="お茶")
        metadata = result["candidate"]["capture_metadata"]
        self.assertEqual(metadata["capture_channel"], "label_ocr")
        self.assertEqual(metadata["provider"], "device_live_text")
        self.assertIsNone(metadata["image_sha256"])
        self.assertEqual(result["metrics"]["candidate_fields"], 4)
        self.assertNotIn("raw_text", result["metrics"])

    def test_empty_and_oversized_text_are_rejected(self) -> None:
        with self.assertRaises(LabelOcrError):
            capture_label_text("   ")
        with self.assertRaises(LabelOcrError):
            capture_label_text("あ" * (MAX_PASTED_LABEL_TEXT_CHARS + 1))

    def test_unrelated_text_yields_no_values(self) -> None:
        result = capture_label_text("今日はいい天気です")
        self.assertEqual(result["metrics"]["candidate_fields"], 0)
        codes = {warning["code"] for warning in result["observation"]["warnings"]}
        self.assertIn("nutrition_not_detected", codes)


if __name__ == "__main__":
    unittest.main()
