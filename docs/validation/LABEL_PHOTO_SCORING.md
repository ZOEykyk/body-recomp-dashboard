# Label Photo Scoring (local regression check)

Real nutrition-label photos are scored against an answer key before any parser/OCR change is merged.
Photos, the answer key and the baseline stay on the developer's Mac
(`~/個人/開発アプリ/BodyOS_OCRテスト写真/`) and are never committed.

## Files (local only)

| File | Content |
|---|---|
| `IMG_xxxx.HEIC` / `.jpg` | label photos taken on iPhone |
| `正解表.csv` | `file,food,basis,calories_kcal,protein_g,fat_g,carbs_g,memo`; blank = not scored, `0\|1` = either |
| `採点結果_baseline.json` | last accepted scores (no raw text, no images) |

## Run

```bash
.venv/bin/python scripts/score_label_photos.py ~/個人/開発アプリ/BodyOS_OCRテスト写真 \
  --compare ~/個人/開発アプリ/BodyOS_OCRテスト写真/採点結果_baseline.json
```

Modes (`--modes`, default all):

- `full` — original photo through the image OCR path (写真から選択)
- `1080p` — downscaled to 1920px, approximating クイック撮影（1080p）
- `livetext` — macOS VisionKit transcript of the original file through the paste path
  (`scripts/live_text_transcribe.swift`), approximating iPhone 「テキスト認識表示」→「すべてをコピー」

Per field: ✓ correct, ✗ **wrong** (a value was filled in but differs), · missing.
✗ is the number that matters: a missing value is typed by the user, a wrong one can be saved unnoticed.

## Rules for parser / OCR PRs

1. Run the scorer with `--compare`; paste the 集計 and 比較 lines into the PR.
2. No new ✗ in any mode, and no `correct → wrong` regression.
3. After merge, overwrite the baseline with `--save-baseline`.
4. Streamlit Cloud runs a different Tesseract build (the same photo read 36.7g as 367g locally and 3g on
   Cloud), so image-mode changes also get a spot check on the deployed app.

## Real-device check (iPhone, not automatable)

`st.camera_input` cannot be driven from automation and the app never stores the captured image, so the
real in-app capture path is checked by hand periodically and before releases touching capture UI:

1. In Safari, 今日の記録 → 栄養ラベル画像から追加.
2. For 2–3 labels: クイック撮影 and 高画質で撮影, then the paste path (写真アプリ → テキスト認識表示 → すべてをコピー).
3. Note per field: correct / wrong / blank. Never press 確認して食品へ追加 during checks.
4. Also take the same label with the Camera app and drop it into the photo folder, so the scorer covers it.

## Baseline (2026-12-21, parser 1.6, 6 photos)

| mode | ✓ | ✗ | · | all 4 macros correct |
|---|---|---|---|---|
| full | 5 | 0 | 25 | 0/6 |
| 1080p | 6 | 1 | 23 | 0/6 |
| livetext | 29 | 0 | 1 | 5/6 |
