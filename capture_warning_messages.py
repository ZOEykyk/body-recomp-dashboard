"""Japanese display text for capture warnings.

Parser/runtime warnings keep their stable English `code`/`message` for logs, tests and
diagnostics. Only the text shown to the user is localized here, keyed by `code`.
Unknown codes fall back to the original message so new warnings never disappear.
"""
from __future__ import annotations

from typing import Any, Iterable

FIELD_LABELS_JA: dict[str, str] = {
    "calories_kcal": "カロリー",
    "protein_g": "たんぱく質",
    "fat_g": "脂質",
    "carbs_g": "炭水化物",
    "sugar_g": "糖質",
    "sugar_candidate_g": "糖質",
    "fiber_g": "食物繊維",
    "salt_g": "食塩相当量",
    "sodium_mg": "ナトリウム",
    "basis": "基準（何あたりか）",
    "size": "内容量",
}

# `{field}` is replaced with the Japanese field label (or removed when absent).
WARNING_MESSAGES_JA: dict[str, str] = {
    "ocr_numeric_substitution": "{field}の数字に読み取りの補正（Oを0など）をしました。値を確認してください。",
    "malformed_decimal": "{field}の数値の区切りがあいまいなため採用していません。入力してください。",
    "malformed_number": "{field}の数値を正しく読み取れませんでした。入力してください。",
    "invalid_value": "{field}の値が範囲外のため採用していません。入力してください。",
    "invalid_per_100_value": "{field}が100あたりの値として大きすぎます。値と基準を確認してください。",
    "basis_conflict": "基準（何あたりか）が複数見つかりました。正しい基準を選んでください。",
    "basis_unknown": "基準（何あたりか）が分かりませんでした。選んでください。",
    "multiple_nutrition_blocks": "栄養成分表示が複数ある可能性があります。どの値か確認してください。",
    "multiple_values": "{field}に異なる値が複数見つかりました。正しい値を確認してください。",
    "mixed_energy_units": "kcalとkJが併記されていたため、kcalの値を使いました。",
    "energy_unit_mismatch": "kcalとkJの値が一致しません。カロリーを確認してください。",
    "kj_converted": "kJをkcalに換算しました。カロリーを確認してください。",
    "missing_nutrition_field": "{field}が読み取れませんでした。入力してください。",
    "column_layout_paired": "項目名と数値が別々に並んでいたため、順番で対応させました。値を確認してください。",
    "ocr_energy_unit_truncated": "カロリーの単位が欠けていました（kca）。kcalとして読み取ったので確認してください。",
    "range_value_upper_bound": "{field}が幅のある値だったため、上限の値を入れました。確認してください。",
    "ocr_glued_unit_digit": "{field}の単位gが数字に見えていたため補正しました。値を確認してください。",
    "ocr_unit_substitution": "{field}の単位をgとして読み取りました。値を確認してください。",
    "unit_missing_candidate": "{field}の単位が読み取れませんでした。値を確認してください。",
    "sugar_used_as_carbs_fallback": "炭水化物の表示がないため、糖質の値を炭水化物に入れました。確認してください。",
    "carbs_preferred_over_sugar": "炭水化物と糖質の両方があったため、炭水化物の値を使いました。",
    "ocr_spacing_normalized": "文字の間のすき間を補正して読み取りました。値を確認してください。",
    "ocr_protein_label_normalized": "「たんぱく質」の読み取り誤りを補正しました。たんぱく質の値を確認してください。",
    "ocr_decimal_point_restored": "{field}の小数点が消えていたとみて、10分の1の値にしました（例：150g→15.0g）。値を確認してください。",
    "implausible_value_for_energy": "{field}の値がカロリーと合わないため採用していません。入力してください。",
    "ocr_split_decimal_joined": "小数点が「。」などに見えていた、または改行で分かれていた数値をつなげました。値を確認してください。",
    "nutrition_not_detected": "栄養値を読み取れませんでした。手入力で続けてください。",
}


def format_capture_warning(warning: dict[str, Any]) -> str:
    code = str(warning.get("code") or "")
    template = WARNING_MESSAGES_JA.get(code)
    if template is None:
        return str(warning.get("message") or code)
    field = warning.get("field")
    label = FIELD_LABELS_JA.get(str(field), "") if field else ""
    if not label:
        return template.replace("{field}の", "").replace("{field}が", "").replace("{field}に", "").replace("{field}", "")
    return template.replace("{field}", label)


def format_capture_warnings(warnings: Iterable[Any], *, limit: int = 5) -> list[str]:
    """Return de-duplicated Japanese messages in original order, at most `limit`."""
    messages: list[str] = []
    for warning in warnings or []:
        if not isinstance(warning, dict):
            continue
        message = format_capture_warning(warning)
        if message and message not in messages:
            messages.append(message)
        if len(messages) >= limit:
            break
    return messages
