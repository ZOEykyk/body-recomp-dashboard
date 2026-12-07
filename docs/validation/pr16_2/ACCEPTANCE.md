# PR16.2 Acceptance

## Local Results

Date: 2026-08-25

- PASS: Tesseract 5.5.2 with `jpn+eng` starts locally.
- PASS: synthetic Japanese nutrition label upload and preview.
- PASS: Calories 120 kcal, Protein 3.2 g, Fat 1.5 g, Carbs 20.1 g, `per_item` extraction.
- PASS: OCR Candidate remains unconfirmed and review-required.
- PASS: shared Editor and explicit Confirmation produce Daily Nutrition at 100% coverage.
- PASS: preprocessing v1.1 synthetic-label OCR approximately 551 ms across enhanced/source variants; same-image cache hit approximately 7 ms.
- PASS: synthetic label retains 4/4 fields after preprocessing changes: 120 kcal / P3.2g / F1.5g / C20.1g.
- PASS: 4032×3024 input is not downscaled; low-resolution input is upscaled toward a 2200px long edge with a 3x cap.
- PASS: camera and upload inputs render through one shared image-byte pipeline; identical bytes reuse the same SHA cache entry.
- PASS: camera and upload selection render at 390px with no horizontal overflow in the local Streamlit app.
- PASS: preprocessing approximately 29 ms; Candidate generation approximately 0.1 ms for the synthetic fixture.
- PASS: blank image returns the manual Editor without a page exception.
- PASS: normal Streamlit startup approximately 0.5 seconds in AppTest without OCR initialization.
- PASS: JSON and Supabase adapters restore confirmed Calories/P/F/C.
- PASS: Canonical, Repository, and source scans exclude image bytes, raw OCR text, and `capture_metadata`.
- PASS: Python 3.12.13 environment resolves the complete project dependency set with pinned Streamlit 1.59.0.
- PASS: the recommended native-camera/photo uploader is the first capture option; Quick Camera requests 1080p.
- PASS: at a 390px browser viewport, document/body scroll width remains 390px and Quick Camera uses the available 324px content width.

The local label is generated test media, not a photographed commercial package. Real-label accuracy is not claimed by local validation.

## Real-Label Failure Follow-up (2026-10-12)

iPhone Cloud testing produced 0/4 fields for both native camera and photo-library images. Local reproduction with real Tesseract showed the cause: a clean, boxed Japanese label rendered at 40px produced only `ee` as OCR text under PSM 6, while the same label without table rules produced 3/4. Earlier tests passed because they fed parser-ready text to a fake engine.

Fix: preprocessing v1.2 `ruled_lines_removed` variant, adaptive `source_rgb` fallback, Parser v1.3 glued-unit/lowercase-letter/damaged-label handling, and capture guidance to fill the frame with the nutrition box.

Synthetic photographed-label benchmark (real Tesseract 5.5.2, 4 labels x 4 Japanese fonts x 6 conditions = 96 images; not committed):

| | Fields correct / 384 | All 4 correct / 96 | Wrong values | Close-up crop |
| --- | ---: | ---: | ---: | ---: |
| PR16.2 before (v1.1 / parser 1.2) | 112 | 6 | 5 | 0/64 |
| After (v1.2 / parser 1.3) | 301 | 36 | 10 (all review-required) | 59/64 |

Synthetic results do not replace the real-product Cloud Acceptance below.

## Real iPhone Photo Follow-up (2026-12-07)

Three real iPhone 12MP HEIC photos (chocolate box with rotated panel, protein drink
with white-on-black print, tea bottle with gold-on-brown print).

| Path | Box | Drink | Bottle |
| --- | --- | --- | --- |
| Tesseract image path (provider 1.3) | 0/4 | 1/4 | 0/4 |
| Tesseract on hand crops, best of scale/inversion/binarization/PSM | 2/4 | 2/4 | 3/4 |
| Live Text transcript (VisionKit) + parser 1.4 | 4/4 + basis | 4/4 + basis | 4/4 + basis |

Decision (user-approved): Live Text paste becomes the default path; images stay on
the device. The photos were evaluated locally only and are not committed; the
trimmed transcripts are fixtures in `tests/test_live_text_paste.py`.

## Cloud Acceptance

Status: **PARTIAL - NOT MERGE-READY**

Dedicated app: https://body-recomp-dashboard-pr16-2-test.streamlit.app/

- PASS: the PR branch deployed and the Streamlit dashboard started without an application exception.
- PASS: Smart Food Capture and the label-image upload section render in the hosted app.
- PARTIAL: iPhone Camera → OCR → Candidate → Editor → Confirmation works, but small-label OCR is limited by Camera input quality.
- PASS: metadata-only `ocr_runtime` panel and preprocessing v1.1 deployed from the latest PR head.
- PASS: hosted Tesseract execution and the basic iPhone Camera flow run without a page exception.
- PASS (local runtime regression): five rendered Japanese label layouts produced Calories/P/F/C 4/4 with package, per-100g, per-100ml, content-size, and low-contrast cases. This does not replace the required 3-5 real-product Cloud Acceptance.
- PASS: OCR post-processing regression covers `g` recognized as `q`/`9`, `(g)` table headers, missing unit at a field boundary, and complementary enhanced/source OCR variants.
- PASS: Parser regression covers Japanese/English P/F/C/kcal aliases, full-width forms, intra-label spaces/symbols, `脂肪`, and review-required 糖質 fallback without overriding explicit/ambiguous 炭水化物 evidence.
- PASS: Supabase atomic upsert remains successful when the immediate verification read fails transiently; genuine repository errors are contained by the Capture UI.
- PENDING: preprocessing v1.1 real-label accuracy comparison and Supabase-backed Personal Food Master save/reboot checks.

Hosted runtime metadata before OCR:

- Tesseract executable: detected
- Tesseract version: 5.5.0
- Languages: `eng`, `jpn`, `osd`
- Japanese / English: available
- Pillow: 11.3.0
- pytesseract: 0.3.13
- OCR runtime: not initialized
- OCR cache: empty, 0 / 8 entries
- Repository: `SupabaseFoodMasterRepository`, connected
- Supabase: configured in the dedicated app
- Fallback active: false
- Python: 3.14.7
- Streamlit: 1.59.0

Required before Draft removal:

1. Confirm `packages.txt` installs Tesseract with `jpn` and `eng` data by executing hosted OCR.
2. Upload 3-5 real Japanese nutrition-label images.
3. Confirm preview, OCR, Candidate, Editor correction, and Daily Nutrition.
4. Configure the dedicated app's Food Knowledge secrets and confirm optional Personal Food Master save and immediate same-name P/F/C restore.
5. Reboot the app and confirm the saved Food Master value restores again.
6. Confirm an unreadable image reaches manual fallback.
7. Confirm a repeated image reports a cache hit.
8. Inspect Supabase Food Knowledge rows and confirm no image, OCR text, token, or bounding-box payload exists.
9. Include real labels spanning the supported notation variants where available: `たんぱく質 / タンパク質 / 蛋白質 / protein`, `脂質 / 脂肪 / fat`, `炭水化物 / carbohydrate / carbs`, and `エネルギー / 熱量 / kcal / calories`.
10. Include one label with both 炭水化物 and 糖質 and one sugar-only label if available; confirm explicit 炭水化物 wins and sugar-only remains an Editor-reviewed fallback.

## Mobile Camera Acceptance

Use an iPhone or equivalent smartphone against the dedicated PR16.2 Test App:

1. Open Smart Food Capture and expand `栄養ラベル画像から追加`.
2. Use `高画質で撮影・写真から選択（推奨）` and select the native camera or a library photo.
3. Repeat with `クイック撮影（1080p）` and allow camera permission.
4. Photograph a Japanese nutrition label and confirm the preview is readable without horizontal overflow.
5. Run OCR and confirm Calories / Protein / Fat / Carbohydrates and basis flow into one review-required Candidate.
6. Correct any OCR errors in the shared Editor and explicitly confirm the item.
7. Confirm Daily Food and Daily Nutrition reflect only the corrected values.
8. Repeat OCR for the same captured image during the same process and confirm a cache hit and no extra OCR execution.
9. Confirm Repository revision and food counts remain unchanged before Confirmation.
10. Inspect persisted stores and confirm the camera image, processed image, and raw OCR text are absent.

For an extraction failure, open `Developer Debug: OCR → Parser（sessionのみ）` and record only its metadata summary. Use the raw-text checkbox only while diagnosing the current image, do not include that text in screenshots or reports, and turn it off before continuing.

Record device/browser, viewport width, camera permission result, OCR/cache timing, Candidate/Editor/Confirmation result, and any layout issue. The camera path must preserve the same Supabase save, immediate search, and reboot restoration checks used by uploaded images.

### Camera Quality Comparison

Repeat the same label after preprocessing v1.1 and compare it with the original Camera result and a high-quality Upload. Input metadata appears before OCR; preprocessing and OCR metadata is under `画像・OCR診断（内容非表示）`.

| Method | Input px | File bytes | OCR px | Fields / 4 | Basis | OCR ms | Manual corrections |
| --- | --- | ---: | --- | ---: | --- | ---: | ---: |
| `camera_input` default baseline | pending |  |  |  |  |  |  |
| Quick Camera 1080p | pending |  |  |  |  |  |  |
| Native Camera via uploader | pending |  |  |  |  |  |  |
| Photo-library upload | pending |  |  |  |  |  |  |

Do not put image hashes, raw OCR text, food names, nutrition values, or non-orientation EXIF data in this comparison.

Before uploading a label, enable `Food Knowledge詳細を表示` and record only these metadata fields:

- Tesseract executable detected, version, and available languages
- `jpn` / `eng` availability
- Pillow / pytesseract versions
- Python / Streamlit versions
- OCR initialized status and cache entry count
- Repository type, connection status, and fallback state

Do not record or screenshot Secrets, image content, OCR text, food names, or nutrition values outside the per-image acceptance table.

### Failure Classification

For every incomplete result, record the generated classification and supporting metadata:

| Case | Class | Tokens | Avg conf | Median conf | Keyword flags | kcal candidates | g candidates | Selected fields | Rejected fields/reasons | Basis | Ambiguous |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | --- | --- | --- | --- |
| Label 1 | pending |  |  |  |  |  |  |  |  |  |  |
| Label 2 | pending |  |  |  |  |  |  |  |  |  |  |
| Label 3 | pending |  |  |  |  |  |  |  |  |  |  |

- `A / ocr_recognition`: expected nutrition keywords or numeric candidates are absent from OCR output.
- `B / parser_mapping`: OCR signals exist, but the Parser does not select the corresponding field.
- `C / handoff_ambiguity`: Parser evidence exists, but unknown/conflicting basis or ambiguous values require Editor review.

Do not decide on an OCR provider change from one image. Continue Tesseract while collecting 3-5 comparable labels. If clear high-resolution labels predominantly fail as `A`, evaluate Google Cloud Vision or another provider in a separate PR. If failures are mostly `B` or `C`, improve Parser/handoff behavior before replacing the OCR engine.

## Real Label Results

Use at least three and preferably five Japanese commercial-product labels.

| Case | OCR | Calories | Protein | Fat | Carbs | Basis | User corrections | OCR ms | Cache-hit ms | Confirmation |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- | ---: | ---: | --- |
| Label 1 | pending |  |  |  |  |  |  |  |  | pending |
| Label 2 | pending |  |  |  |  |  |  |  |  | pending |
| Label 3 | pending |  |  |  |  |  |  |  |  | pending |
| Label 4 | optional |  |  |  |  |  |  |  |  | pending |
| Label 5 | optional |  |  |  |  |  |  |  |  | pending |

For each case, also record the observed label spellings for P/F/C/kcal and whether OCR introduced spacing, full-width, punctuation, or gram-unit damage. Do not include the product name or raw OCR transcript in the persisted acceptance report.

For each successful case, confirm Candidate generation, shared Editor correction, explicit Confirmation, and Daily Food totals. For one remembered food, confirm immediate same-name Personal Food Master restore, reboot the app, then confirm the same Calories/P/F/C restore again.

Also record one same-image cache hit and one unreadable-image manual fallback. Compare normal Smart Food Search timing before and after OCR initialization. Verify Repository revision and food counts do not change before Confirmation, and inspect persisted stores/logs for metadata fields rather than copying image or OCR payloads into the report.

PR16.2 remains Draft and is not Merge-ready until these hosted cases pass.
