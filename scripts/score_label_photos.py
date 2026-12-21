"""Score real nutrition-label photos against a local answer key (local only, nothing persisted).

usage:
  .venv/bin/python scripts/score_label_photos.py <photo_dir> [--modes full,1080p,livetext]
      [--save-baseline FILE] [--compare FILE] [-v]

<photo_dir> holds the photos (HEIC/JPG/PNG) and 正解表.csv:
  file,food,basis,calories_kcal,protein_g,fat_g,carbs_g,memo
  - a blank cell is not scored; `0|1` accepts either value.
Photos and the answer key stay on this Mac; never commit them.

Modes:
  full      the original photo through the image OCR path (写真から選択)
  1080p     the photo downscaled to 1920px long side, approximating クイック撮影（1080p）
  livetext  macOS VisionKit transcript pasted into the text path (simulates iPhone Live Text)

The most important number is WRONG: a value that was filled in but differs from the label.
MISSING is safe (the user types it); WRONG can be saved unnoticed.
Note: Streamlit Cloud runs a different Tesseract build, so image results can differ there.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from PIL import Image, ImageOps  # noqa: E402

from label_ocr_runtime import (  # noqa: E402
    LabelOcrProvider,
    OcrRuntimeCache,
    capture_label_image,
    capture_label_text,
)
from nutrition_label_parser import NUTRITION_LABEL_PARSER_VERSION  # noqa: E402

ANSWER_FILE = "正解表.csv"
FIELDS = ("calories_kcal", "protein_g", "fat_g", "carbs_g")
SHORT = {"calories_kcal": "kcal", "protein_g": "P", "fat_g": "F", "carbs_g": "C", "basis": "basis"}
EXTS = {".jpg", ".jpeg", ".png", ".heic", ".heif"}
ALL_MODES = ("full", "1080p", "livetext")
SWIFT_HELPER = REPO / "scripts" / "live_text_transcribe.swift"


def load_answers(photo_dir: Path) -> dict[str, dict[str, str]]:
    path = photo_dir / ANSWER_FILE
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return {row["file"].strip(): row for row in csv.DictReader(handle) if (row.get("file") or "").strip()}


def to_jpeg(path: Path, tmp: Path) -> Path:
    if path.suffix.lower() in {".heic", ".heif"}:
        out = tmp / f"{path.stem}.jpg"
        subprocess.run(
            ["sips", "-s", "format", "jpeg", "-s", "formatOptions", "90", str(path), "--out", str(out)],
            check=True,
            capture_output=True,
        )
        return out
    return path


def downscale_1080p(jpeg: Path) -> bytes:
    image = ImageOps.exif_transpose(Image.open(jpeg)).convert("RGB")
    image.thumbnail((1920, 1920))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=85)
    return buffer.getvalue()


def build_live_text_binary(tmp: Path) -> Path | None:
    if sys.platform != "darwin" or not shutil.which("swiftc"):
        return None
    binary = tmp / "live_text_transcribe"
    result = subprocess.run(["swiftc", "-O", str(SWIFT_HELPER), "-o", str(binary)], capture_output=True, text=True)
    return binary if result.returncode == 0 else None


def run_mode(mode: str, photo: Path, jpeg: Path, live_text_binary: Path | None) -> dict:
    if mode == "livetext":
        if live_text_binary is None:
            return {"error": "Live Text helper unavailable (macOS + swiftc required)"}
        # Analyze the original file (HEIC included), as the iPhone Photos app does.
        transcript = subprocess.run([str(live_text_binary), str(photo)], capture_output=True, text=True, timeout=120)
        if transcript.returncode != 0 or not transcript.stdout.strip():
            return {"error": "Live Text produced no text"}
        result = capture_label_text(transcript.stdout)
        raw_text = transcript.stdout
    else:
        data = jpeg.read_bytes() if mode == "full" else downscale_1080p(jpeg)
        result = capture_label_image(data, provider=LabelOcrProvider(cache=OcrRuntimeCache()))
        raw_text = result["observation"].get("raw_text") or ""
    nutrition = result["candidate"]["nutrition"]
    return {
        "values": {field: nutrition.get(field) for field in FIELDS},
        "basis": nutrition.get("basis"),
        "warnings": sorted({warning["code"] for warning in result["observation"]["warnings"]}),
        "raw_text": raw_text,
    }


def judge(expected: str, actual) -> str:
    expected = (expected or "").strip()
    if not expected:
        return "skip"
    if actual is None:
        return "missing"
    for option in expected.split("|"):
        target = float(option)
        if abs(float(actual) - target) <= max(0.05, abs(target) * 0.01):
            return "correct"
    return "wrong"


def judge_basis(expected: str, actual) -> str:
    expected = (expected or "").strip()
    if not expected:
        return "skip"
    if not actual or actual == "unknown":
        return "missing"
    return "correct" if actual in expected.split("|") else "wrong"


def score(photo_dir: Path, modes: list[str], verbose: bool) -> dict:
    answers = load_answers(photo_dir)
    photos = sorted(p for p in photo_dir.iterdir() if p.suffix.lower() in EXTS)
    results: dict = {"parser_version": NUTRITION_LABEL_PARSER_VERSION, "modes": modes, "photos": {}}
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        live_text_binary = build_live_text_binary(tmp) if "livetext" in modes else None
        for photo in photos:
            answer = answers.get(photo.name)
            if answer is None:
                print(f"? {photo.name}: 正解表にない写真です（採点しません）")
                continue
            jpeg = to_jpeg(photo, tmp)
            entry = {"food": answer.get("food", ""), "modes": {}}
            for mode in modes:
                run = run_mode(mode, photo, jpeg, live_text_binary)
                if "error" in run:
                    entry["modes"][mode] = {"error": run["error"]}
                    continue
                verdicts = {field: judge(answer.get(field, ""), run["values"][field]) for field in FIELDS}
                verdicts["basis"] = judge_basis(answer.get("basis", ""), run["basis"])
                entry["modes"][mode] = {
                    "values": run["values"],
                    "basis": run["basis"],
                    "verdicts": verdicts,
                    "warnings": run["warnings"],
                }
                if verbose:
                    print(f"--- {photo.name} [{mode}] raw text ---\n{run['raw_text'][:1500]}\n")
            results["photos"][photo.name] = entry
    return results


def print_report(results: dict, answers: dict) -> None:
    modes = results["modes"]
    print(f"\nparser {results['parser_version']}  ({len(results['photos'])} photos)\n")
    for name, entry in results["photos"].items():
        print(f"■ {name}  {entry['food']}")
        answer = answers.get(name, {})
        expected = " ".join(f"{SHORT[f]}={answer.get(f) or '-'}" for f in FIELDS) + f" basis={answer.get('basis') or '-'}"
        print(f"   正解      {expected}")
        for mode in modes:
            run = entry["modes"].get(mode)
            if run is None:
                continue
            if "error" in run:
                print(f"   {mode:<9} ERROR {run['error']}")
                continue
            cells = []
            for field in (*FIELDS, "basis"):
                value = run["basis"] if field == "basis" else run["values"][field]
                mark = {"correct": "✓", "wrong": "✗", "missing": "·", "skip": " "}[run["verdicts"][field]]
                shown = "-" if value is None else (f"{value:g}" if isinstance(value, float) else value)
                cells.append(f"{SHORT[field]}={shown}{mark}")
            print(f"   {mode:<9} " + " ".join(cells))
    print("\n集計（✓正解 / ✗間違い / ·空欄）  ※✗が最重要: 間違った値が入るケース")
    for mode in modes:
        totals = {"correct": 0, "wrong": 0, "missing": 0}
        full_marks = 0
        scored = 0
        for entry in results["photos"].values():
            run = entry["modes"].get(mode)
            if not run or "error" in run:
                continue
            scored += 1
            macro_verdicts = [run["verdicts"][f] for f in FIELDS if run["verdicts"][f] != "skip"]
            full_marks += all(v == "correct" for v in macro_verdicts)
            for verdict in run["verdicts"].values():
                if verdict in totals:
                    totals[verdict] += 1
        print(
            f"   {mode:<9} ✓{totals['correct']:>3}  ✗{totals['wrong']:>3}  ·{totals['missing']:>3}"
            f"   主要4項目すべて正解: {full_marks}/{scored}枚"
        )
    wrong = [
        (name, mode, field)
        for name, entry in results["photos"].items()
        for mode, run in entry["modes"].items()
        if "verdicts" in run
        for field, verdict in run["verdicts"].items()
        if verdict == "wrong"
    ]
    if wrong:
        print("\n✗ 間違った値:")
        for name, mode, field in wrong:
            run = results["photos"][name]["modes"][mode]
            value = run["basis"] if field == "basis" else run["values"][field]
            print(f"   {name} [{mode}] {SHORT[field]}: 読み取り={value} 正解={answers.get(name, {}).get(field)}")


def print_comparison(results: dict, baseline: dict) -> None:
    print(f"\n前回（parser {baseline.get('parser_version')}）との比較:")
    rank = {"correct": 2, "missing": 1, "wrong": 0}
    changes = 0
    for name, entry in results["photos"].items():
        for mode, run in entry["modes"].items():
            old = baseline.get("photos", {}).get(name, {}).get("modes", {}).get(mode)
            if not old or "verdicts" not in run or "verdicts" not in old:
                continue
            for field, verdict in run["verdicts"].items():
                before = old["verdicts"].get(field)
                if before and before != verdict and "skip" not in (before, verdict):
                    changes += 1
                    arrow = "改善" if rank[verdict] > rank[before] else "悪化"
                    print(f"   {arrow}: {name} [{mode}] {SHORT[field]} {before} → {verdict}")
    if not changes:
        print("   変化なし")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("photo_dir", type=Path)
    parser.add_argument("--modes", default=",".join(ALL_MODES))
    parser.add_argument("--save-baseline", type=Path)
    parser.add_argument("--compare", type=Path)
    parser.add_argument("-v", "--verbose", action="store_true", help="print recognized raw text (local only)")
    args = parser.parse_args()

    modes = [mode.strip() for mode in args.modes.split(",") if mode.strip()]
    unknown = [mode for mode in modes if mode not in ALL_MODES]
    if unknown:
        parser.error(f"unknown modes: {unknown}")
    if not (args.photo_dir / ANSWER_FILE).exists():
        parser.error(f"{args.photo_dir / ANSWER_FILE} がありません")

    results = score(args.photo_dir, modes, args.verbose)
    print_report(results, load_answers(args.photo_dir))
    if args.compare and args.compare.exists():
        print_comparison(results, json.loads(args.compare.read_text(encoding="utf-8")))
    if args.save_baseline:
        args.save_baseline.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nbaseline saved: {args.save_baseline}")


if __name__ == "__main__":
    main()
