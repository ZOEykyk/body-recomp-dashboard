"""Run real label photos through the PR16.2 capture pipeline (local only, nothing persisted).

usage: python eval_photos.py <repo> <photo_dir> [-v]
HEIC/HEIF photos are converted to JPEG with macOS `sips` into a temp dir first.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from label_ocr_runtime import LabelOcrProvider, OcrRuntimeCache, capture_label_image  # noqa: E402

EXTS = {".jpg", ".jpeg", ".png", ".heic", ".heif"}


def load_bytes(path: Path, tmp: Path) -> bytes:
    if path.suffix.lower() in {".heic", ".heif"}:
        out = tmp / (path.stem + ".jpg")
        subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", "90", str(path), "--out", str(out)],
                       check=True, capture_output=True)
        return out.read_bytes()
    return path.read_bytes()


def main() -> None:
    photos = sorted(p for p in Path(sys.argv[2]).iterdir() if p.suffix.lower() in EXTS)
    if not photos:
        print("no photos found")
        return
    with tempfile.TemporaryDirectory() as tmpdir:
        for path in photos:
            data = load_bytes(path, Path(tmpdir))
            try:
                r = capture_label_image(data, provider=LabelOcrProvider(cache=OcrRuntimeCache()))
            except Exception as exc:
                print(f"## {path.name}: ERROR {type(exc).__name__}: {exc}")
                continue
            m, n = r["metrics"], r["candidate"]["nutrition"]
            diag = m["pipeline_diagnostics"]
            print(f"## {path.name}  {m['input_width']}x{m['input_height']} {m['input_file_size_bytes']//1024}KB")
            print(f"   fields={m['candidate_fields']}/4 basis={n.get('basis')} kcal={n.get('calories_kcal')} "
                  f"P={n.get('protein_g')} F={n.get('fat_g')} C={n.get('carbs_g')}")
            print(f"   selected={m['variant']} class={diag.get('classification', {}).get('code')} "
                  f"tokens={m['token_count']} conf={m['average_confidence']} ocr_ms={m['ocr_ms']:.0f} "
                  f"skipped={m.get('skipped_variants')} ruled={m.get('ruled_line_ratio')}")
            print("   variants:", [(v["variant"], v["field_count"], v["confidence"]) for v in m["variant_metrics"]])
            codes = sorted({w["code"] for w in r["observation"]["warnings"]})
            print("   warnings:", codes)
            if "-v" in sys.argv:
                print("   RAW:", r["observation"]["raw_text"].replace("\n", " ⏎ ")[:1200])


if __name__ == "__main__":
    main()
