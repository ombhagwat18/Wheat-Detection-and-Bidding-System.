"""Build the YOLO segmentation dataset for the kernel/region detector.

Uses the project's group-aware split (data/splits/split.csv), so no source photo appears in more than one
split. Images are hard-linked (no copies on the same drive); the original dataset is never modified.

Label scheme agreed with the user (2026-12-13). The raw WheatVision class ids 0-11 are undocumented, so
the ids are grouped only by what the polygons look like:
  kernel (0) <- raw ids 2, 3, 4, 5, 9   whole-kernel outlines (median box ~14-19% of the image)
  region (1) <- raw ids 0, 1, 6, 7, 8, 10, 11   small marked areas inside a kernel (~0.5-4%)
"Region" means "an area the annotators outlined". It is not given a defect meaning.

Usage: python scripts/build_yolo_dataset.py [--out ai_models/detection/dataset]
"""
import argparse
import csv
import json
import os
import shutil
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KERNEL, REGION = 0, 1
RAW_TO_NEW = {2: KERNEL, 3: KERNEL, 4: KERNEL, 5: KERNEL, 9: KERNEL,
              0: REGION, 1: REGION, 6: REGION, 7: REGION, 8: REGION, 10: REGION, 11: REGION}
NAMES = ["kernel", "region"]


def link_or_copy(src: Path, dst: Path) -> str:
    try:
        os.link(src, dst)
        return "link"
    except OSError:
        shutil.copy2(src, dst)
        return "copy"


def convert(label_path: Path) -> tuple[list[str], Counter, int]:
    out, counts, dropped = [], Counter(), 0
    for line in label_path.read_text().splitlines():
        p = line.split()
        if not p:
            continue
        raw = int(p[0])
        coords = p[1:]
        if raw not in RAW_TO_NEW or len(coords) < 6 or len(coords) % 2:
            dropped += 1
            continue
        vals = [min(max(float(v), 0.0), 1.0) for v in coords]
        out.append(" ".join([str(RAW_TO_NEW[raw])] + [f"{v:.6f}" for v in vals]))
        counts[NAMES[RAW_TO_NEW[raw]]] += 1
    return out, counts, dropped


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="ai_models/detection/dataset")
    a = ap.parse_args()
    out = (ROOT / a.out).resolve()
    if out.exists():
        # Only ever remove a folder this script created.
        if not (out / "build_info.json").is_file():
            raise SystemExit(f"{out} exists and was not created by this script; refusing to overwrite.")
        shutil.rmtree(out)
    rows = list(csv.DictReader(open(ROOT / "data/splits/split.csv", newline="", encoding="utf-8")))
    stats = {s: {"images": 0, "background": 0, "objects": Counter(), "dropped": 0} for s in ("train", "valid", "test")}
    modes = Counter()
    for r in rows:
        split = r["new_split"]
        img, lab = Path(r["path"]), Path(r["label_path"])
        stem = f"{r['md5'][:10]}_{img.stem[:80]}"  # unique even if two folders share a file name
        (out / "images" / split).mkdir(parents=True, exist_ok=True)
        (out / "labels" / split).mkdir(parents=True, exist_ok=True)
        modes[link_or_copy(img, out / "images" / split / f"{stem}{img.suffix.lower()}")] += 1
        lines, counts, dropped = convert(lab) if lab.is_file() else ([], Counter(), 0)
        (out / "labels" / split / f"{stem}.txt").write_text("\n".join(lines) + ("\n" if lines else ""))
        s = stats[split]
        s["images"] += 1
        s["background"] += int(not lines)
        s["objects"].update(counts)
        s["dropped"] += dropped
    (out / "data.yaml").write_text(
        f"path: {out.as_posix()}\ntrain: images/train\nval: images/valid\ntest: images/test\n"
        f"names:\n  0: kernel\n  1: region\n")
    info = {"source_split": "data/splits/split.csv (group-aware, by source photo)",
            "raw_to_new": {str(k): NAMES[v] for k, v in sorted(RAW_TO_NEW.items())},
            "note": "Raw WheatVision ids are undocumented; 'region' is an annotated area, not a defect type.",
            "files": dict(modes),
            "splits": {k: {**v, "objects": dict(v["objects"])} for k, v in stats.items()}}
    (out / "build_info.json").write_text(json.dumps(info, indent=2))
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
