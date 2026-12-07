import re
import unittest
from pathlib import Path

from capture_warning_messages import (
    WARNING_MESSAGES_JA,
    format_capture_warning,
    format_capture_warnings,
)
from label_ocr_runtime import capture_label_text
from nutrition_label_parser import parse_nutrition_label_text

ROOT = Path(__file__).resolve().parents[1]


class CaptureWarningMessagesTest(unittest.TestCase):
    def test_every_emitted_warning_code_has_japanese_text(self):
        codes = set()
        for name in ("nutrition_label_parser.py", "label_ocr_runtime.py"):
            source = (ROOT / name).read_text(encoding="utf-8")
            codes |= set(re.findall(r'_warning\(\s*"([a-z0-9_]+)"', source))
            codes |= set(re.findall(r'"code":\s*"([a-z0-9_]+)"', source))
        self.assertTrue(codes)
        self.assertEqual(sorted(codes - set(WARNING_MESSAGES_JA)), [])

    def test_field_label_is_inserted(self):
        message = format_capture_warning({"code": "range_value_upper_bound", "field": "fat_g", "message": "x"})
        self.assertEqual(message, "脂質が幅のある値だったため、上限の値を入れました。確認してください。")

    def test_missing_field_reads_naturally(self):
        message = format_capture_warning({"code": "multiple_values", "field": None, "message": "x"})
        self.assertNotIn("{field}", message)
        self.assertTrue(message.startswith("異なる値"))

    def test_unknown_code_falls_back_to_original_message(self):
        self.assertEqual(format_capture_warning({"code": "future_code", "message": "keep me"}), "keep me")

    def test_dedup_and_limit(self):
        warnings = [{"code": "multiple_nutrition_blocks"}] * 3 + [
            {"code": "missing_nutrition_field", "field": f} for f in ("protein_g", "fat_g", "carbs_g", "calories_kcal", "salt_g")
        ]
        messages = format_capture_warnings(warnings, limit=5)
        self.assertEqual(len(messages), 5)
        self.assertEqual(len(set(messages)), 5)

    def test_real_pasted_label_warnings_are_japanese(self):
        text = "栄養成分表示 100mlあたり\nエネルギー\n43kcal\nたんぱく質\n0.8g\n脂質\n0~1g\n炭水化物\n8.9g"
        warnings = capture_label_text(text)["observation"]["warnings"]
        messages = format_capture_warnings(warnings)
        self.assertTrue(messages)
        for message in messages:
            self.assertIsNone(re.search(r"[A-Za-z]{4,}", message.replace("kcal", "")), message)

    def test_parser_messages_stay_english_for_diagnostics(self):
        parsed = parse_nutrition_label_text("脂質 0~1g")
        self.assertTrue(any(w["code"] == "range_value_upper_bound" and "upper bound" in w["message"] for w in parsed["warnings"]))


if __name__ == "__main__":
    unittest.main()
