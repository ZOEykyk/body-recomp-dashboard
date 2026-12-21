from __future__ import annotations

from copy import deepcopy
import re
from typing import Any
import unicodedata


NUTRITION_LABEL_PARSER_VERSION = "1.6"
NUMBER_TOKEN = r"[-+]?[0-9OoIl|.,]+"
# Tesseract reads a trailing `g` as `9` or `8`. Values below 0.1 (`0.05`) are kept:
# they are plausible two-decimal label values, not one-decimal values plus a unit.
GLUED_GRAM_UNIT = re.compile(r"(?!0\.0)\d+\.\d[89]")
LABEL_GAP = r"[\s:：=＝・･·.．,_＿\-‐‑–—/／|｜]*"


def _flexible_label(value: str) -> str:
    """Allow light OCR spacing/punctuation damage without fuzzy identity guesses."""
    body = LABEL_GAP.join(re.escape(character) for character in value)
    if value.isascii():
        return rf"(?<![A-Za-z]){body}(?![A-Za-z])"
    return body


def _label_aliases(*values: str) -> str:
    return "(?:" + "|".join(_flexible_label(value) for value in values) + ")"


ENERGY_LABEL_PATTERN = _label_aliases("エネルギー", "熱量", "カロリー", "energy", "calorie", "calories")
# Single-letter P/F/C shorthands are matched case-sensitively: lowercase `p`/`f`/`c`
# fragments are common in noisy OCR of package art and must not become evidence.
# The trailing damaged forms (`ぱく質`, `水化物`, ...) are Tesseract misreads of the
# leading kana/kanji observed on real-label-like photos; they stay review-required.
FIELD_LABELS = {
    "protein_g": rf"(?:{_label_aliases('たんぱく質', 'タンパク質', '蛋白質', 'protein', 'ぱく質', 'ばく質', 'パク質', 'バク質')}|(?<![A-Za-z])(?-i:P)(?![A-Za-z]))",
    "fat_g": rf"(?:{_label_aliases('脂質', '脂肪', 'fat')}|(?<![A-Za-z])(?-i:F)(?![A-Za-z]))",
    "carbs_g": rf"(?:{_label_aliases('炭水化物', 'carbohydrate', 'carbohydrates', 'carb', 'carbs', '水化物', '炭水化')}|(?<![A-Za-z])(?-i:C)(?![A-Za-z]))",
    "sugar_candidate_g": _label_aliases("糖質"),
}
ALL_FIELD_LABELS = "(?:" + "|".join(FIELD_LABELS.values()) + ")"


def _gram_field_pattern(label_pattern: str) -> str:
    """Match common OCR table layouts while keeping the gram basis explicit."""
    separator = r"[\s:：=＝・･·.．…,_＿\-‐‑–—/／|｜]{0,16}"
    # Labels such as `脂質（推定値）` put a short note between label and value.
    note = r"(?:[（(][^）)\n0-9]{1,8}[）)][\s:：]{0,4})?"
    header_unit = r"(?:[（(]\s*(?P<header_unit>[gq9])\s*[）)])?"
    # Tesseract occasionally drops the unit or recognizes `g` as `q`/`9`.
    # A missing unit is accepted only at a line/field boundary and is always
    # surfaced as reviewable evidence below.
    trailing_unit_or_boundary = (
        rf"(?:(?P<trailing_unit>[gq9])(?![A-Za-z])|"
        rf"(?=\s*(?:$|\n|[;；/／|]|{ALL_FIELD_LABELS})))"
    )
    return (
        rf"(?P<label>{label_pattern})\s*{header_unit}{separator}{note}"
        rf"(?P<value>{NUMBER_TOKEN})(?:\s*[~〜]\s*(?P<range_high>{NUMBER_TOKEN}))?\s*{trailing_unit_or_boundary}"
    )


FIELD_PATTERNS = {
    field: _gram_field_pattern(label)
    for field, label in FIELD_LABELS.items()
}


def _warning(code: str, message: str, field: str | None = None) -> dict[str, Any]:
    return {"code": code, "message": message, "field": field}


def _evidence(
    match: re.Match[str],
    raw_value: str,
    value: Any,
    unit: str | None,
    *,
    status: str = "candidate",
) -> dict[str, Any]:
    return {
        "raw_text": match.group(0),
        "raw_value": raw_value,
        "value": value,
        "unit": unit,
        "status": status,
        "confidence": None,
    }


def _parse_number(raw_value: str, field: str) -> tuple[float | None, list[dict[str, Any]]]:
    warnings: list[dict[str, Any]] = []
    value = unicodedata.normalize("NFKC", str(raw_value or "")).strip()
    translated = value.translate(str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1", "|": "1"}))
    if translated != value:
        warnings.append(
            _warning(
                "ocr_numeric_substitution",
                f"Numeric OCR substitutions were applied to {value!r}.",
                field,
            )
        )
    if "," in translated:
        if re.fullmatch(r"\d{1,3}(?:,\d{3})+", translated):
            translated = translated.replace(",", "")
        else:
            warnings.append(_warning("malformed_decimal", f"Rejected ambiguous number {value!r}.", field))
            return None, warnings
    if translated.count(".") > 1 or not re.fullmatch(r"[-+]?\d+(?:\.\d+)?", translated):
        warnings.append(_warning("malformed_number", f"Rejected malformed number {value!r}.", field))
        return None, warnings
    number = float(translated)
    limit = 10000.0 if field == "calories_kcal" else 1000.0
    if number < 0 or number > limit:
        warnings.append(_warning("invalid_value", f"Rejected out-of-range value {value!r}.", field))
        return None, warnings
    return number, warnings


MACRO_KCAL_PER_GRAM = {"protein_g": 4.0, "fat_g": 9.0, "carbs_g": 4.0}


def _macro_fits_energy(field: str, grams: float, kcal: float) -> bool:
    # Generous tolerance: rounding on labels, alcohol/fiber, and per-field rounding.
    return grams * MACRO_KCAL_PER_GRAM[field] <= kcal * 1.2 + 10


def _restore_lost_decimals(
    nutrition: dict[str, Any],
    field_evidence: dict[str, list[dict[str, Any]]],
    warnings: list[dict[str, Any]],
) -> None:
    """Undo OCR that dropped a decimal point (`15.0g` -> `150g`, `36.7g` -> `367g`).

    A macro whose energy alone exceeds the label's kcal cannot be right. When the raw
    value was an integer and a tenth of it fits, restore that and require confirmation;
    otherwise drop the value so the user enters it. Without kcal, only integer
    protein/fat >= 100g (essentially never printed per serving) are rescaled.
    """
    kcal = nutrition.get("calories_kcal")
    for field in ("protein_g", "fat_g", "carbs_g"):
        value = nutrition.get(field)
        if value is None:
            continue
        selected = [
            entry
            for entry in field_evidence.get(field, [])
            if entry.get("value") == value and entry.get("status") != "rejected"
        ]
        raw_values = [unicodedata.normalize("NFKC", str(entry.get("raw_value") or "")) for entry in selected]
        integer_raw = bool(raw_values) and all(re.fullmatch(r"\d{2,4}", raw) for raw in raw_values)
        if kcal is not None:
            if _macro_fits_energy(field, value, kcal):
                continue
            restored = value / 10
            if not integer_raw or not _macro_fits_energy(field, restored, kcal):
                nutrition[field] = None
                for entry in selected:
                    entry["status"] = "rejected"
                warnings.append(
                    _warning(
                        "implausible_value_for_energy",
                        f"{field} {value:g}g is inconsistent with {kcal:g} kcal and was not used.",
                        field,
                    )
                )
                continue
        elif integer_raw and field != "carbs_g" and value >= 100:
            restored = value / 10
        else:
            continue
        nutrition[field] = restored
        for entry in selected:
            entry["value"] = restored
        warnings.append(
            _warning(
                "ocr_decimal_point_restored",
                f"{field} {value:g}g looked like a lost decimal point and was read as {restored:g}g; confirm it.",
                field,
            )
        )

THRESHOLD_SUFFIX = re.compile(r"[ \t\u3000]*(?:未満|以下|以上)")


def _is_threshold_claim(text: str, end: int) -> bool:
    """`脂質0.5g未満` explains a claim threshold; it is not the label's value."""
    return bool(THRESHOLD_SUFFIX.match(text, end))


# Nutrition row names used only to align Live Text's column-wise output. Unknown
# names stop the alignment so values never shift onto the wrong row.
COLUMN_ROW_LABELS = (
    ("energy", ENERGY_LABEL_PATTERN),
    ("protein", _label_aliases("たんぱく質", "タンパク質", "蛋白質")),
    ("fat", _label_aliases("脂質")),
    ("carbs", _label_aliases("炭水化物")),
    ("sugar", rf"[-‐ー−・]?\s*{_label_aliases('糖質', '糖類')}"),
    ("fiber", rf"[-‐ー−・]?\s*{_label_aliases('食物繊維')}"),
    ("salt", _label_aliases("食塩相当量")),
    ("sodium", _label_aliases("ナトリウム")),
)
COLUMN_VALUE_LINE = re.compile(
    rf"(?P<value>{NUMBER_TOKEN}(?:\s*[~〜]\s*{NUMBER_TOKEN})?)\s*(?P<unit>kcal|kca|kJ|mg|g)",
    flags=re.IGNORECASE,
)
STRAY_DIGIT_LINE = re.compile(r"\d{1,2}")


def _column_row_kind(line: str) -> str | None:
    for kind, pattern in COLUMN_ROW_LABELS:
        if re.fullmatch(pattern, line, flags=re.IGNORECASE):
            return kind
    return None


def _pair_column_layout(text: str) -> tuple[list[str], list[dict[str, Any]]]:
    """Pair a run of row names with a later run of values (Live Text column order).

    Live Text copies a two-column nutrition table as all row names followed by all
    values. Pairing is attempted only for a run of at least three known row names,
    stops at the first unknown name, and every value must carry a unit matching its
    row. The paired rows are review-required evidence, never silently trusted.
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for start, line in enumerate(lines):
        if _column_row_kind(line) != "energy":
            continue
        kinds: list[tuple[str, str]] = []
        index = start
        while index < len(lines):
            kind = _column_row_kind(lines[index])
            if kind is None and index + 1 < len(lines):
                # A row name split over two lines (`脂` / `質`).
                joined = lines[index] + lines[index + 1]
                kind = _column_row_kind(joined)
                if kind is not None:
                    kinds.append((kind, joined))
                    index += 2
                    continue
            if kind is None:
                break
            kinds.append((kind, lines[index]))
            index += 1
        if len(kinds) < 3:
            continue
        for value_start in range(index, len(lines)):
            first = COLUMN_VALUE_LINE.fullmatch(lines[value_start])
            if not first or first.group("unit").lower() not in {"kcal", "kca", "kj"}:
                continue
            def collect(skip_stray_digits: bool) -> tuple[list[re.Match[str]], int]:
                collected: list[re.Match[str]] = []
                skipped = 0
                for cursor in range(value_start, len(lines)):
                    value_match = COLUMN_VALUE_LINE.fullmatch(lines[cursor])
                    if value_match:
                        collected.append(value_match)
                    elif skip_stray_digits and STRAY_DIGIT_LINE.fullmatch(lines[cursor]):
                        skipped += 1
                    else:
                        break
                return collected, skipped

            # A bare digit inside the value run is usually stray side text (`240ml`
            # printed vertically), but it may also be a value whose unit was lost.
            # Skip it only when the run still holds a value for every row name;
            # otherwise stop there so later values never shift onto earlier rows.
            values, skipped = collect(skip_stray_digits=True)
            if skipped and len(values) < len(kinds):
                values, _ = collect(skip_stray_digits=False)
            values = values[: len(kinds)]
            paired: list[str] = []
            for (kind, label), value_match in zip(kinds, values):
                unit = value_match.group("unit").lower()
                expected = {"kcal", "kca", "kj"} if kind == "energy" else ({"mg"} if kind == "sodium" else {"g"})
                if unit not in expected:
                    break
                paired.append(f"{label} {value_match.group(0)}")
            if len(paired) >= 2:
                return paired, [
                    _warning(
                        "column_layout_paired",
                        "Row names and values listed in separate columns were paired by order and require confirmation.",
                    )
                ]
            break
    return [], []


def _basis_evidence(text: str) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    # `1本(240ml)あたり` / `1箱（63g）当たり`: a size note may sit between the counter
    # and あたり, and Live Text sometimes drops the closing parenthesis.
    size_note = r"\s*(?:[（(][^（()）\n]{0,12}[）)]?)?\s*"
    per = r"(?:あたり|当たり|当り)"
    patterns = (
        ("per_100g", rf"(?<![\d.])100\s*g\s*{per}"),
        ("per_100ml", rf"(?<![\d.])100\s*ml\s*{per}"),
        ("per_package", rf"(?<!\d)(?:1|一)\s*(?:包装|袋|パック|容器|本|箱|缶|瓶|ボトル){size_note}{per}"),
        ("per_serving", rf"(?<!\d)(?:1|一)\s*(?:食(?:分)?|杯|人前|回分){size_note}{per}"),
        ("per_item", rf"(?<!\d)(?:1|一)\s*(?:個|枚|粒|切れ){size_note}{per}"),
    )
    evidence: list[dict[str, Any]] = []
    counter_spans: list[tuple[int, int]] = []
    for basis, pattern in patterns:
        if basis in {"per_100g", "per_100ml"}:
            continue
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            counter_spans.append(match.span())
            evidence.append(_evidence(match, match.group(0), basis, None))
    for basis, pattern in patterns:
        if basis not in {"per_100g", "per_100ml"}:
            continue
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            # `1袋(100g)当たり`: the 100g is the counter's size note, not a basis.
            if any(start <= match.start() and match.end() <= end for start, end in counter_spans):
                continue
            evidence.append(_evidence(match, match.group(0), basis, None))
    unique = sorted({candidate["value"] for candidate in evidence})
    if len(unique) == 1:
        for candidate in evidence:
            candidate["status"] = "selected"
        return unique[0], evidence, []
    if len(unique) > 1:
        for candidate in evidence:
            candidate["status"] = "ambiguous"
        return "unknown", evidence, [
            _warning("basis_conflict", "Multiple nutrition bases were detected.", "basis"),
            _warning("multiple_nutrition_blocks", "The label may contain multiple nutrition blocks."),
        ]
    return "unknown", [], [_warning("basis_unknown", "Nutrition basis could not be determined.", "basis")]


def _select_unique_field(
    field: str,
    evidence: list[dict[str, Any]],
) -> tuple[float | None, list[dict[str, Any]]]:
    values = {candidate["value"] for candidate in evidence if candidate.get("value") is not None}
    if len(values) == 1:
        selected = next(iter(values))
        for candidate in evidence:
            candidate["status"] = "selected" if candidate.get("value") == selected else "rejected"
        return float(selected), []
    if len(values) > 1:
        for candidate in evidence:
            candidate["status"] = "ambiguous"
        return None, [
            _warning("multiple_values", f"Conflicting values were detected for {field}.", field),
            _warning("multiple_nutrition_blocks", "The label may contain multiple nutrition blocks."),
        ]
    return None, []


# Live Text on real labels prints the decimal point as `。`/`・`/`•` (`脂質2。1g`) or wraps a
# value across lines (`炭水化物36\n• 7 g`), which would otherwise read as 2 / 36.
_DECIMAL_UNIT = r"(?=[ \t]*(?:mg|g|kcal|kJ)(?![A-Za-z]))"
INLINE_DOT_DECIMAL = re.compile(r"(?<=\d)[ \t]*[。・･•][ \t]*(?=\d{1,2}" + _DECIMAL_UNIT[3:])
WRAPPED_DECIMAL = re.compile(r"(\d{1,4})[ \t]*\n[ \t]*[。・･•.][ \t]*(\d{1,2})" + _DECIMAL_UNIT)


def _repair_split_decimals(text: str) -> tuple[str, list[dict[str, Any]]]:
    repaired = WRAPPED_DECIMAL.sub(r"\1.\2", text)
    repaired = INLINE_DOT_DECIMAL.sub(".", repaired)
    if repaired == text:
        return text, []
    return repaired, [
        _warning(
            "ocr_split_decimal_joined",
            "A decimal point printed as a dot-like mark or split across lines was joined; confirm the values.",
        )
    ]


def parse_nutrition_label_text(text: str) -> dict[str, Any]:
    """Parse OCR-like label text without mutating input or asserting source trust."""
    normalized = unicodedata.normalize("NFKC", str(text or ""))
    warnings: list[dict[str, Any]] = []
    normalized, split_decimal_warnings = _repair_split_decimals(normalized)
    warnings.extend(split_decimal_warnings)
    paired_rows, pairing_warnings = _pair_column_layout(normalized)
    if paired_rows:
        normalized = normalized + "\n" + "\n".join(paired_rows)
        warnings.extend(pairing_warnings)
    field_evidence: dict[str, list[dict[str, Any]]] = {}
    nutrition = {
        "basis": "unknown",
        "calories_kcal": None,
        "protein_g": None,
        "fat_g": None,
        "carbs_g": None,
        "sugar_g": None,
        "fiber_g": None,
        "salt_g": None,
    }

    basis, basis_entries, basis_warnings = _basis_evidence(normalized)
    nutrition["basis"] = basis
    if basis_entries:
        field_evidence["basis"] = basis_entries
    warnings.extend(basis_warnings)

    energy_pattern = (
        rf"(?P<label>{ENERGY_LABEL_PATTERN}\s*[:：=＝]?\s*)?"
        rf"(?P<value>{NUMBER_TOKEN})\s*(?P<unit>kcal|kJ|kca(?![A-Za-z]))"
    )
    energy_entries: list[dict[str, Any]] = []
    kcal_values: list[float] = []
    kj_values: list[float] = []
    for match in re.finditer(energy_pattern, normalized, flags=re.IGNORECASE):
        if _is_threshold_claim(normalized, match.end()):
            continue
        raw_value = match.group("value")
        unit = match.group("unit").lower()
        if unit == "kca":
            # Live Text/OCR sometimes drops the final `l`; accept it only next to an
            # explicit energy label so stray `kca` fragments never become calories.
            if not match.group("label"):
                continue
            unit = "kcal"
            warnings.append(
                _warning(
                    "ocr_energy_unit_truncated",
                    "A truncated kcal unit was accepted next to the energy label and requires confirmation.",
                    "calories_kcal",
                )
            )
        value, number_warnings = _parse_number(raw_value, "calories_kcal")
        warnings.extend(number_warnings)
        energy_entries.append(_evidence(match, raw_value, value, unit))
        if value is not None and unit == "kcal":
            kcal_values.append(value)
        elif value is not None:
            kj_values.append(value)
    if energy_entries:
        field_evidence["calories_kcal"] = energy_entries

    unique_kcal = sorted(set(kcal_values))
    unique_kj = sorted(set(kj_values))
    if len(unique_kcal) == 1:
        nutrition["calories_kcal"] = unique_kcal[0]
        for candidate in energy_entries:
            candidate["status"] = (
                "selected"
                if candidate.get("unit") == "kcal" and candidate.get("value") == unique_kcal[0]
                else "supporting"
            )
        if unique_kj:
            warnings.append(_warning("mixed_energy_units", "kcal was preferred over the accompanying kJ value.", "calories_kcal"))
            converted = unique_kj[0] / 4.184
            if abs(converted - unique_kcal[0]) > max(5.0, unique_kcal[0] * 0.1):
                warnings.append(_warning("energy_unit_mismatch", "kcal and kJ values are not consistent.", "calories_kcal"))
    elif len(unique_kcal) > 1:
        warnings.extend(
            [
                _warning("multiple_values", "Conflicting kcal values were detected.", "calories_kcal"),
                _warning("multiple_nutrition_blocks", "The label may contain multiple nutrition blocks."),
            ]
        )
        for candidate in energy_entries:
            candidate["status"] = "ambiguous"
    elif len(unique_kj) == 1:
        nutrition["calories_kcal"] = round(unique_kj[0] / 4.184, 2)
        for candidate in energy_entries:
            candidate["status"] = "derived"
            candidate["value"] = nutrition["calories_kcal"]
            candidate["unit"] = "kcal"
        warnings.append(_warning("kj_converted", "kJ was converted to a kcal candidate and requires confirmation.", "calories_kcal"))
    elif len(unique_kj) > 1:
        warnings.append(_warning("multiple_values", "Conflicting kJ values were detected.", "calories_kcal"))
        for candidate in energy_entries:
            candidate["status"] = "ambiguous"

    for field, pattern in FIELD_PATTERNS.items():
        entries: list[dict[str, Any]] = []
        for match in re.finditer(pattern, normalized, flags=re.IGNORECASE):
            if _is_threshold_claim(normalized, match.end()):
                continue
            raw_value = match.group("value")
            target_field = "carbs_g" if field == "sugar_candidate_g" else field
            detected_unit = match.group("trailing_unit") or match.group("header_unit")
            number_text = raw_value
            if match.group("range_high"):
                # `脂質 0〜1g` is a legal range notation. Use the upper bound so intake is
                # not under-counted, and require the user to confirm it.
                raw_value = f"{raw_value}~{match.group('range_high')}"
                number_text = match.group("range_high")
                warnings.append(
                    _warning(
                        "range_value_upper_bound",
                        f"The range {raw_value!r} was read as its upper bound and requires confirmation.",
                        target_field,
                    )
                )
            if detected_unit is None and GLUED_GRAM_UNIT.fullmatch(unicodedata.normalize("NFKC", raw_value)):
                # `4.5g` is often read as `4.59`/`4.58`: the gram unit became a 9/8 digit
                # glued to a one-decimal value. Labels print P/F/C with at most one
                # decimal, so drop the glued digit and require review.
                number_text = unicodedata.normalize("NFKC", raw_value)[:-1]
                detected_unit = "glued"
                warnings.append(
                    _warning(
                        "ocr_glued_unit_digit",
                        f"A digit glued after {number_text!r} was treated as an OCR-damaged gram unit and requires confirmation.",
                        target_field,
                    )
                )
            value, number_warnings = _parse_number(number_text, target_field)
            warnings.extend(number_warnings)
            entries.append(_evidence(match, raw_value, value, "g"))
            if detected_unit in {"q", "9"}:
                warnings.append(
                    _warning(
                        "ocr_unit_substitution",
                        f"OCR unit {detected_unit!r} was treated as grams and requires confirmation.",
                        target_field,
                    )
                )
            elif detected_unit is None:
                warnings.append(
                    _warning(
                        "unit_missing_candidate",
                        "A labeled nutrition value without a recognized gram unit requires confirmation.",
                        target_field,
                    )
                )
        if not entries:
            continue
        field_evidence[field] = entries
        selection_field = "sugar_g" if field == "sugar_candidate_g" else field
        selected, selection_warnings = _select_unique_field(selection_field, entries)
        nutrition[selection_field] = selected
        warnings.extend(selection_warnings)

    sugar_value = nutrition.get("sugar_g")
    primary_carbs_evidence = field_evidence.get("carbs_g") or []
    if sugar_value is not None and not primary_carbs_evidence:
        nutrition["carbs_g"] = sugar_value
        fallback_evidence = deepcopy(field_evidence.get("sugar_candidate_g") or [])
        for candidate in fallback_evidence:
            candidate["status"] = "derived"
            candidate["source_field"] = "sugar_g"
        field_evidence["carbs_g"] = fallback_evidence
        warnings.append(
            _warning(
                "sugar_used_as_carbs_fallback",
                "糖質 was used only as a review-required carbohydrate fallback because 炭水化物 was absent.",
                "carbs_g",
            )
        )
    elif sugar_value is not None and nutrition.get("carbs_g") is not None:
        warnings.append(
            _warning(
                "carbs_preferred_over_sugar",
                "The explicit carbohydrate value was preferred over the separately listed sugar value.",
                "carbs_g",
            )
        )

    size_pattern = rf"内容量\s*[:：]?\s*({NUMBER_TOKEN})\s*(g|ml)"
    size_entries: list[dict[str, Any]] = []
    for match in re.finditer(size_pattern, normalized, flags=re.IGNORECASE):
        value, number_warnings = _parse_number(match.group(1), "size")
        warnings.extend(number_warnings)
        size_text = f"{value:g}{match.group(2).lower()}" if value is not None else None
        size_entries.append(_evidence(match, match.group(1), size_text, match.group(2).lower()))
    if size_entries:
        selected_sizes = {entry["value"] for entry in size_entries if entry.get("value")}
        for entry in size_entries:
            entry["status"] = "selected" if len(selected_sizes) == 1 else "ambiguous"
        field_evidence["size"] = size_entries
        if len(selected_sizes) > 1:
            warnings.append(_warning("multiple_values", "Conflicting content sizes were detected.", "size"))

    if basis in {"per_100g", "per_100ml"}:
        for field in ("protein_g", "fat_g", "carbs_g"):
            value = nutrition.get(field)
            if value is not None and value > 100:
                nutrition[field] = None
                warnings.append(_warning("invalid_per_100_value", f"{field} exceeds 100 for a per-100 basis.", field))
                for candidate in field_evidence.get(field, []):
                    candidate["status"] = "rejected"

    # After the per-100 range check, which already rejects >100g on that basis.
    _restore_lost_decimals(nutrition, field_evidence, warnings)

    for field in ("calories_kcal", "protein_g", "fat_g", "carbs_g"):
        if nutrition[field] is None:
            warnings.append(_warning("missing_nutrition_field", f"{field} requires user confirmation.", field))

    severe_codes = {
        "basis_conflict",
        "malformed_decimal",
        "malformed_number",
        "invalid_value",
        "multiple_values",
        "multiple_nutrition_blocks",
    }
    confidence = 0.45 if any(item["code"] in severe_codes for item in warnings) else 0.75
    return {
        "parser_version": NUTRITION_LABEL_PARSER_VERSION,
        "raw_text": str(text or ""),
        "nutrition": deepcopy(nutrition),
        "field_evidence": deepcopy(field_evidence),
        "warnings": deepcopy(warnings),
        "extraction_confidence": confidence,
    }


__all__ = [
    "ENERGY_LABEL_PATTERN",
    "FIELD_LABELS",
    "FIELD_PATTERNS",
    "NUTRITION_LABEL_PARSER_VERSION",
    "NUMBER_TOKEN",
    "parse_nutrition_label_text",
]
