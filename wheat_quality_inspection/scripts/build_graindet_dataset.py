"""Build the YOLO dataset for the multi-grain detector from GrainDet raw wheat (COCO annotations).

Source: GrainDet / GrainSpace raw wheat images (Fan et al., IEEE RA-L 2023), figshare article 24416965,
licensed CC BY-NC-SA 4.0: NON-COMMERCIAL use only. The archive is treated as untrusted data: only image files
and the COCO JSON are read, nothing in it is executed, and it is never modified.

Each raw photo (5480x3644, ~200 kernels on a tray) is cut into 1500x1500 tiles with ~20% overlap, the same
tiling GrainDet uses. A box is kept in a tile when at least MIN_VIS of its area lies inside the tile; it is then
clipped. Tiles stay in the split of their photo. The official splits are taken from different capture days
(test: September 2022), except 3 scenes listed in both train and val; those are removed from val.

Usage (paths as arguments, run isolated):
  backend/.venv/Scripts/python.exe -I scripts/build_graindet_dataset.py \
      --src "D:/project/_downloads/graindet_wheat/extracted/wheat" --out ai_models/grain_detection/dataset
"""
import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image

Image.MAX_IMAGE_PIXELS = 60_000_000  # 5480x3644 = 20 MP; refuse anything absurd

# GrainDet wheat category codes -> names used by the app (order fixes the YOLO class ids).
CLASSES = [("NOR", "normal"), ("SD", "sprouted"), ("FS", "fusarium_shriveled"), ("BP", "black_point"),
           ("MY", "moldy"), ("BN", "broken"), ("AP", "pest_damaged"), ("IM", "impurity")]
TILE, STRIDE, MIN_VIS = 1500, 1200, 0.6
SCENE = re.compile(r"(\d{4}-\d\d-\d\d-\d\d-\d\d-\d\d)")


def starts(length: int):
    xs = list(range(0, max(length - TILE, 0) + 1, STRIDE))
    if xs[-1] + TILE < length:
        xs.append(length - TILE)
    return xs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="extracted 'wheat' folder of raw_wheat.zip")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    src, out = Path(a.src), Path(a.out)
    code_to_id = {c: i for i, (c, _) in enumerate(CLASSES)}

    data, scenes = {}, {}
    for split, coco_split in (("train", "train"), ("valid", "val"), ("test", "test")):
        d = json.loads((src / "images" / f"instances_wheat_{coco_split}2023.json").read_text(encoding="utf-8"))
        data[split] = (coco_split, d)
        scenes[split] = {SCENE.search(i["file_name"]).group(1) for i in d["images"]}
    leaked = scenes["train"] & scenes["valid"]
    assert not (scenes["train"] & scenes["test"]) and not (scenes["valid"] & scenes["test"])

    info = {"source": "GrainDet raw wheat, figshare 24416965 (md5 067a5e1554f480a27c0510a5d2243de1)",
            "license": "CC BY-NC-SA 4.0 (non-commercial use only)",
            "classes": {i: {"code": c, "name": n} for i, (c, n) in enumerate(CLASSES)},
            "tiling": {"tile": TILE, "stride": STRIDE, "min_visible_fraction": MIN_VIS},
            "removed_from_valid_as_also_in_train": sorted(leaked), "splits": {}}
    for split, (coco_split, d) in data.items():
        cats = {c["id"]: c["name"] for c in d["categories"]}
        anns = defaultdict(list)
        for an in d["annotations"]:
            anns[an["image_id"]].append(an)
        (out / "images" / split).mkdir(parents=True, exist_ok=True)
        (out / "labels" / split).mkdir(parents=True, exist_ok=True)
        st = {"photos": 0, "tiles": 0, "boxes": Counter(), "boxes_dropped_partial": 0, "photos_skipped": 0}
        for im in d["images"]:
            if split == "valid" and SCENE.search(im["file_name"]).group(1) in leaked:
                st["photos_skipped"] += 1
                continue
            p = src / "images" / coco_split / Path(im["file_name"]).name
            img = Image.open(p).convert("RGB")
            W, H = img.size
            assert (W, H) == (im["width"], im["height"]), p
            boxes = [(code_to_id[cats[an["category_id"]]], *an["bbox"]) for an in anns[im["id"]]]
            st["photos"] += 1
            for y0 in starts(H):
                for x0 in starts(W):
                    lines = []
                    for k, bx, by, bw, bh in boxes:
                        ix1, iy1 = max(bx, x0), max(by, y0)
                        ix2, iy2 = min(bx + bw, x0 + TILE), min(by + bh, y0 + TILE)
                        if ix2 <= ix1 or iy2 <= iy1:
                            continue
                        if (ix2 - ix1) * (iy2 - iy1) < MIN_VIS * bw * bh:
                            st["boxes_dropped_partial"] += 1
                            continue
                        cx, cy = ((ix1 + ix2) / 2 - x0) / TILE, ((iy1 + iy2) / 2 - y0) / TILE
                        lines.append(f"{k} {cx:.6f} {cy:.6f} {(ix2 - ix1) / TILE:.6f} {(iy2 - iy1) / TILE:.6f}")
                        st["boxes"][CLASSES[k][1]] += 1
                    stem = f"{Path(im['file_name']).stem}_{x0}_{y0}"
                    img.crop((x0, y0, x0 + TILE, y0 + TILE)).save(out / "images" / split / f"{stem}.jpg", quality=92)
                    (out / "labels" / split / f"{stem}.txt").write_text("\n".join(lines))
                    st["tiles"] += 1
        st["boxes"] = dict(st["boxes"])
        info["splits"][split] = st
        print(split, st)

    names = "\n".join(f"  {i}: {n}" for i, (_, n) in enumerate(CLASSES))
    (out / "data.yaml").write_text(f"path: {out.resolve().as_posix()}\ntrain: images/train\nval: images/valid\n"
                                   f"test: images/test\nnames:\n{names}\n")
    (out / "build_info.json").write_text(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
