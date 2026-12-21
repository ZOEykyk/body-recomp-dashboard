# Label OCR Runtime

## Flow

```text
Native camera / photo selection, quick camera, or JPG / JPEG / PNG upload
-> Pillow preprocessing
-> LabelOcrProvider / Tesseract jpn+eng
-> CaptureObservation
-> Nutrition Label Parser
-> existing FoodCandidate and shared Editor
-> explicit user Confirmation
-> Daily Food
-> optional Personal Food Master
```

PR16.2 adds no alternate food model and no persistence API. OCR modules do not import Repository, Food Master, Supabase, or Daily Record code.

The primary mobile path is `st.file_uploader()` so iOS and Android can use their native camera or photo chooser. The secondary quick path is `st.camera_input(resolution="1080p", width="stretch")`. Both return image bytes to the same preprocessing and OCR entry point; input origin does not create a separate downstream branch or alter the PR16.1 Capture contract.

## Runtime

- Pillow applies EXIF orientation, RGB normalization, bounded resize, grayscale, autocontrast, and light contrast enhancement.
- Images with a long edge below 2200px are upscaled toward 2200px, capped at 3x. Typical 4032px iPhone photos retain source resolution; only images above 4200px on the long edge are bounded for runtime safety.
- The decoded source RGB stays at its original oriented resolution. RGB conversion is in-memory and does not re-encode or recompress JPEG data.
- Preprocessing v1.2 adds a `ruled_lines_removed` variant: background flattening (glare/shading), Otsu binarization clamped to a safe range, and removal of long horizontal/vertical dark runs. Japanese nutrition panels are boxed tables, and with PSM 6 the table rules made Tesseract drop the enclosed text; real labels produced 0/4 fields before this variant. Character strokes are much shorter than table rules and survive. `ruled_line_ratio` is reported as metadata only.
- OCR order is `ruled_lines_removed` -> `enhanced_grayscale` -> `source_rgb`. The full-resolution `source_rgb` pass is the slowest and runs only when the first two variants (and their combination) leave a core field missing; skipped variants are listed in diagnostics.
- Selection prioritizes complete Calories/P/F/C extraction, then OCR confidence and token count. Non-conflicting fields recognized by different variants are combined; conflicting values remain ambiguous and require Editor review.
- Sharpening was tested but is not enabled in v1.1 because it reduced extraction in the regression fixture. The source variant remains available when contrast enhancement performs worse.
- pytesseract uses Tesseract with `jpn+eng`, OEM 3, PSM 6, and a bounded timeout.
- Pillow and pytesseract are lazy imports, so ordinary Food Search does not initialize OCR.
- Common OCR character spacing is normalized only for Parser input. The Parser treats `たんぱく質 / タンパク質 / 蛋白質 / protein`, `脂質 / 脂肪 / fat`, `炭水化物 / carbohydrate / carbs`, and Japanese/English energy labels as shared field identities. NFKC normalization plus bounded intra-label separators cover full-width text and light spacing or punctuation damage.
- Parser v1.3: a gram unit read as a digit glued to a one-decimal value (`4.5g` -> `4.59`) is reduced to the one-decimal value with an `ocr_glued_unit_digit` review warning, only when no unit was recognized. Single-letter `P`/`F`/`C` shorthands are case-sensitive so lowercase OCR noise is not evidence. Leading-character misreads `ぱく質`/`ばく質`/`パク質`/`バク質` and `水化物`/`炭水化` map to protein/carbohydrates.
- Gram units recognized as `q`/`9`, `(g)` table headers, and missing units at a clear field boundary are retained as warning-bearing Editor candidates. Explicit 炭水化物 wins over 糖質; 糖質 is used as a review-required `carbs_g` fallback only when no carbohydrate evidence exists. Raw extraction remains separate and candidates always require review.

## Cache

The bounded process-local cache key contains:

- image SHA-256
- OCR engine name and version
- preprocessing version
- OCR language

The cache is memory-only and is cleared by process restart or deployment. It prevents repeated OCR work on Streamlit reruns without creating durable image or text storage.

## Privacy

The captured or uploaded image, processed variants, raw OCR text, and token-level data are never written to:

- Supabase
- Local JSON / JSONL Food Knowledge
- Canonical Daily Record
- records.csv
- application logs

Only user-confirmed name, quantity, unit, nutrition, and existing source metadata may use the existing Daily Food and `explicit_user_label` persistence paths.

## Cloud Runtime Diagnostics

The existing `Food Knowledge詳細を表示` panel includes a metadata-only `ocr_runtime` section for hosted acceptance. It reports Tesseract detection/version/languages, `jpn` and `eng` availability, Pillow and pytesseract versions, initialization status, and cache entry counts. Repository type, connection status, and fallback state remain in the adjacent `runtime` section.

The diagnostic contract never includes executable paths, environment values, secrets, image hashes, cache keys, image data, OCR text, food names, or nutrition values. The environment probe does not initialize the OCR engine.

After image selection, the UI shows only width, height, byte size, format, EXIF presence, and EXIF orientation. After OCR it adds preprocessing dimensions/scale, per-variant field count/confidence/time, selected variant, and cache status. Other EXIF fields are intentionally excluded because they may contain private device or location data.

### OCR → Parser Developer Debug

Each completed OCR run exposes a collapsed, session-only Developer Debug panel with:

- OCR token count and average/median confidence
- Calories/Protein/Fat/Carbohydrates keyword detection
- kcal and gram numeric-candidate counts
- Parser-selected and rejected fields with reason codes
- basis candidate and ambiguity flag
- a diagnostic classification: `A` OCR recognition, `B` Parser mapping, or `C` handoff ambiguity

The diagnostic JSON contains no image, hash, OCR text, food name, or nutrition value. During an Acceptance session, a second explicit checkbox may display raw OCR text in the current browser session. It is cleared after image replacement, manual fallback, failure, or Confirmation and is never copied into metrics, Repository objects, Canonical records, or logs.

Provider selection remains unchanged while real-label evidence is collected. Predominantly `A` failures on clear high-resolution labels indicate an OCR-engine evaluation is warranted. Predominantly `B` failures should be addressed in Parser normalization/patterns. `C` failures should be resolved in basis/ambiguity and Editor handoff rules before changing OCR providers.

## Live Text Paste Path (default, parser 1.4)

Real iPhone photos of Japanese labels (glare, gold or white-on-dark print, curved
bottles, hands and keyboards in frame) stayed at 0-1/4 core fields with Tesseract,
and hand-cropped, exhaustively tuned crops peaked at 2-3/4. The same photos run
through Apple's on-device recognizer reached 4/4. The default input is therefore
"iPhoneでコピーした文字を貼り付け": the user opens the photo, taps Live Text,
copies all text and pastes it.

- Recognition happens on the device; no image is uploaded on this path.
- `PastedLabelTextProvider` (`provider = "device_live_text"`, channel `label_ocr`)
  parses the text in memory. The pasted text follows the raw OCR text rule: it is
  kept in the Streamlit session only and never saved. Max 8,000 characters.
- Parser 1.4 handles the Live Text layouts: a note between row name and value
  (`脂質（推定値）20.5g`), range values (`0〜1g` → upper bound, `range_value_upper_bound`),
  truncated `kca` beside an energy label, claim thresholds (`脂質0.5g未満` is ignored),
  counter bases with a size note (`1本(240ml)あたり` → `per_package`), and column order
  (all row names, then all values). Column pairing needs three or more known row names,
  stops at the first unknown row, requires a unit matching each row and adds
  `column_layout_paired`; every paired value is review-required.
- The Tesseract image paths remain as fallbacks.

## Failure Behavior

Corrupt images, missing Tesseract/language data, execution failure, timeout, unreadable labels, and missing nutrition fields remain page-local errors. The UI creates or retains an unconfirmed manual candidate so the user can continue in the shared Editor.

Food Master persistence failures are also contained at the Smart Food Capture UI boundary. A successful atomic Supabase write is not reclassified as failed solely because its immediate verification read encounters a transient error; a genuine write failure leaves the candidate in the Editor and shows a retryable message without exposing backend details.

## Deployment

Python dependencies are declared in `requirements.txt`, with Streamlit pinned to `1.59.0` for the camera resolution contract. The project runtime is Python 3.14 as declared in `.python-version`, matching the Streamlit Community Cloud Test App (3.14.x); local development and validators use the same version. `numpy` (already a pandas dependency) is declared explicitly because preprocessing uses it. System packages are declared in `packages.txt` as Tesseract plus English and Japanese language data. Cloud Acceptance must remain pending until a deployed PR branch is exercised with 3-5 real Japanese labels, manual correction, Personal Food Master restore, reboot persistence, cache reuse, failure fallback, and Supabase privacy inspection.

## Barcode Extension

Future barcode and product lookup providers continue to implement `CaptureProvider` and emit generic `identifiers` such as `{"type": "ean13", "value": "..."}`. PR16.2 adds no OCR field to the FoodCandidate top level and no barcode schema or migration.

## Lost Decimal Point Restoration (parser 1.5)

Real quick-camera photos showed Tesseract dropping the decimal point (`たんぱく質 15.0g` → `150g`,
`炭水化物 36.7g` → `367g`). After the per-100 range check, each macro is compared with the label's kcal
(`g × 4/9/4 ≤ kcal × 1.2 + 10`). An impossible macro whose raw value was an integer and whose tenth fits
is restored to that tenth with `ocr_decimal_point_restored`; anything else impossible is dropped with
`implausible_value_for_energy` so the user enters it. Without kcal, only integer protein/fat ≥ 100g are
rescaled; carbs are left as read. Both warnings require confirmation in the editor.
