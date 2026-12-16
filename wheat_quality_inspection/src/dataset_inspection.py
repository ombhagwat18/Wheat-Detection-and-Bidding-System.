"""PHASE 1 - Dataset inspection for the WheatVision dataset.

Reads the original dataset (read-only) and writes a report to
reports/dataset_report/. Nothing in the dataset directory is modified.

Usage:
    python src/dataset_inspection.py --data "<path to dataset folder>" --out reports/dataset_report
"""
import argparse
import hashlib
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

IMG_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"}
SPLITS = ["train", "valid", "test"]
# Roboflow export names look like "<source>_jpeg.rf.<hash>.jpg"; the part before
# ".rf." identifies the original photo that augmented copies were made from.
RF_PATTERN = re.compile(r"^(?P<src>.+?)\.rf\.[0-9a-f]+$")
PALETTE = plt.get_cmap("tab20").colors


def source_id(stem):
    m = RF_PATTERN.match(stem)
    return m.group("src") if m else stem


def file_md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def average_hash(img, size=8):
    g = np.asarray(img.convert("L").resize((size, size), Image.BILINEAR), dtype=np.float32)
    return "".join("1" if v else "0" for v in (g > g.mean()).flatten())


def polygon_area(xs, ys):
    return 0.5 * abs(np.dot(xs, np.roll(ys, 1)) - np.dot(ys, np.roll(xs, 1)))


def parse_annotation(path):
    """Parse a YOLO-style label file. Returns list of objects and list of problems."""
    objects, problems = [], []
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    if not text:
        return objects, problems
    for ln, line in enumerate(text.splitlines(), 1):
        parts = line.split()
        if not parts:
            continue
        try:
            cls = int(parts[0])
            coords = np.array([float(v) for v in parts[1:]], dtype=np.float64)
        except ValueError:
            problems.append(f"line {ln}: non-numeric")
            continue
        if len(coords) == 4:
            kind = "bbox"
            cx, cy, w, h = coords
            xs = np.array([cx - w / 2, cx + w / 2, cx + w / 2, cx - w / 2])
            ys = np.array([cy - h / 2, cy - h / 2, cy + h / 2, cy + h / 2])
        elif len(coords) >= 6 and len(coords) % 2 == 0:
            kind = "polygon"
            xs, ys = coords[0::2], coords[1::2]
        else:
            problems.append(f"line {ln}: {len(coords)} coords")
            continue
        if coords.min() < -1e-6 or coords.max() > 1 + 1e-6:
            problems.append(f"line {ln}: coords outside [0,1]")
        objects.append({
            "class_id": cls, "kind": kind, "n_points": len(xs),
            "area": polygon_area(xs, ys),
            "bbox_w": xs.max() - xs.min(), "bbox_h": ys.max() - ys.min(),
            "xs": xs, "ys": ys,
        })
    return objects, problems


def scan(data_root):
    rows, obj_rows, issues = [], [], []
    for split in SPLITS:
        img_root = data_root / split / "images"
        ann_root = data_root / split / "annotations"
        if not img_root.exists():
            issues.append({"split": split, "issue": "missing images dir", "file": str(img_root)})
            continue
        for folder in sorted(p for p in img_root.iterdir() if p.is_dir()):
            ann_dir = ann_root / folder.name
            img_stems = set()
            for img_path in sorted(folder.iterdir()):
                if img_path.suffix.lower() not in IMG_EXTS:
                    issues.append({"split": split, "issue": "non-image file", "file": str(img_path)})
                    continue
                img_stems.add(img_path.stem)
                rec = {"split": split, "folder": folder.name, "file": img_path.name,
                       "path": str(img_path), "source_id": source_id(img_path.stem),
                       "bytes": img_path.stat().st_size, "md5": file_md5(img_path)}
                try:
                    with Image.open(img_path) as im:
                        im.verify()
                    with Image.open(img_path) as im:
                        im.load()
                        rec.update(width=im.width, height=im.height, mode=im.mode,
                                   format=im.format, ahash=average_hash(im))
                except Exception as e:  # corrupted image
                    rec.update(width=None, height=None, mode=None, format=None, ahash=None)
                    issues.append({"split": split, "issue": f"corrupted image: {e}", "file": str(img_path)})
                ann_path = ann_dir / (img_path.stem + ".txt")
                if ann_path.exists():
                    objs, probs = parse_annotation(ann_path)
                    for p in probs:
                        issues.append({"split": split, "issue": f"annotation {p}", "file": str(ann_path)})
                    rec["has_annotation"] = True
                else:
                    objs = []
                    rec["has_annotation"] = False
                    issues.append({"split": split, "issue": "missing annotation", "file": str(img_path)})
                rec["n_objects"] = len(objs)
                rec["class_ids"] = " ".join(str(c) for c in sorted({o["class_id"] for o in objs}))
                rows.append(rec)
                for o in objs:
                    obj_rows.append({"split": split, "folder": folder.name, "file": img_path.name,
                                     **{k: v for k, v in o.items() if k not in ("xs", "ys")}})
            if ann_dir.exists():
                for ann_path in ann_dir.glob("*.txt"):
                    if ann_path.stem not in img_stems:
                        issues.append({"split": split, "issue": "annotation without image", "file": str(ann_path)})
    return pd.DataFrame(rows), pd.DataFrame(obj_rows), pd.DataFrame(issues, columns=["split", "issue", "file"])


def draw_overlay(img_path, ann_path, max_side=400):
    im = Image.open(img_path).convert("RGB")
    objs, _ = parse_annotation(ann_path) if ann_path.exists() else ([], [])
    draw = ImageDraw.Draw(im, "RGBA")
    W, H = im.size
    for o in objs:
        color = tuple(int(c * 255) for c in PALETTE[o["class_id"] % len(PALETTE)])
        pts = list(zip((o["xs"] * W).tolist(), (o["ys"] * H).tolist()))
        draw.polygon(pts, outline=color + (255,), fill=color + (60,))
        draw.text((pts[0][0] + 3, pts[0][1] + 3), str(o["class_id"]), fill=(255, 255, 0, 255))
    im.thumbnail((max_side, max_side))
    return im, objs


def sample_grid(df, data_root, out_path, group_col, n_per_group=4, seed=42, filter_fn=None):
    rng = random.Random(seed)
    groups = sorted(df[group_col].dropna().unique(), key=str)
    fig, axes = plt.subplots(len(groups), n_per_group, figsize=(3.2 * n_per_group, 3.2 * len(groups)))
    axes = np.atleast_2d(axes)
    for r, g in enumerate(groups):
        sub = df[df[group_col] == g]
        if filter_fn is not None:
            sub = filter_fn(sub, g)
        picks = rng.sample(list(sub.index), min(n_per_group, len(sub)))
        for c in range(n_per_group):
            ax = axes[r, c]
            ax.axis("off")
            if c >= len(picks):
                continue
            row = df.loc[picks[c]]
            ann = data_root / row["split"] / "annotations" / row["folder"] / (Path(row["file"]).stem + ".txt")
            im, objs = draw_overlay(Path(row["path"]), ann)
            ax.imshow(im)
            ids = Counter(o["class_id"] for o in objs)
            ax.set_title(f"{row['folder']} | {row['split']}\nids {dict(ids)}", fontsize=7)
        axes[r, 0].text(-0.05, 0.5, str(g), transform=axes[r, 0].transAxes, rotation=90,
                        ha="right", va="center", fontsize=10, weight="bold")
    plt.tight_layout()
    fig.savefig(out_path, dpi=110)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="Dataset folder containing train/valid/test")
    ap.add_argument("--out", default="reports/dataset_report")
    args = ap.parse_args()
    data_root, out = Path(args.data), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    imgs, objs, issues = scan(data_root)
    imgs.drop(columns=["path"]).to_csv(out / "image_inventory.csv", index=False)
    objs.to_csv(out / "object_inventory.csv", index=False)
    issues.to_csv(out / "issues.csv", index=False)

    summary = {}
    summary["total_images"] = int(len(imgs))
    summary["images_per_split"] = imgs["split"].value_counts().to_dict()
    summary["images_per_folder_split"] = pd.crosstab(imgs["folder"], imgs["split"]).to_dict()
    summary["formats"] = imgs["format"].value_counts(dropna=False).to_dict()
    summary["modes"] = imgs["mode"].value_counts(dropna=False).to_dict()
    sizes = imgs.dropna(subset=["width"]).groupby(["width", "height"]).size().sort_values(ascending=False)
    summary["top_resolutions"] = {f"{int(w)}x{int(h)}": int(n) for (w, h), n in sizes.head(15).items()}
    summary["n_distinct_resolutions"] = int(len(sizes))
    summary["width_stats"] = imgs["width"].describe().round(1).to_dict()
    summary["height_stats"] = imgs["height"].describe().round(1).to_dict()
    summary["issues"] = issues["issue"].str.split(":").str[0].value_counts().to_dict()

    # Annotations
    summary["images_with_empty_annotation"] = pd.crosstab(
        imgs["folder"], imgs["n_objects"] == 0).rename(columns={True: "empty", False: "non_empty"}).to_dict()
    summary["objects_per_image"] = imgs["n_objects"].describe().round(2).to_dict()
    summary["objects_per_image_hist"] = imgs["n_objects"].clip(upper=10).value_counts().sort_index().to_dict()
    if len(objs):
        summary["annotation_kinds"] = objs["kind"].value_counts().to_dict()
        summary["objects_per_class_id_split"] = pd.crosstab(objs["class_id"], objs["split"]).to_dict()
        summary["images_per_class_id"] = imgs.assign(c=imgs["class_ids"].str.split()).explode("c") \
            .dropna(subset=["c"]).groupby("c").size().to_dict()
        summary["class_id_by_folder"] = pd.crosstab(objs["folder"], objs["class_id"]).to_dict()
        summary["object_area_by_class_id"] = objs.groupby("class_id")["area"].describe().round(4).to_dict()

    # Duplicates and leakage
    dup_md5 = imgs[imgs.duplicated("md5", keep=False)]
    summary["exact_duplicate_files"] = int(len(dup_md5))
    summary["exact_duplicate_groups"] = int(dup_md5["md5"].nunique())
    md5_splits = imgs.groupby("md5")["split"].nunique()
    summary["exact_duplicates_across_splits"] = int((md5_splits > 1).sum())
    md5_folders = imgs.groupby("md5")["folder"].nunique()
    summary["exact_duplicates_with_conflicting_folder"] = int((md5_folders > 1).sum())
    ah_splits = imgs.dropna(subset=["ahash"]).groupby("ahash")["split"].nunique()
    summary["near_duplicate_hashes_across_splits"] = int((ah_splits > 1).sum())

    src = imgs.groupby("source_id").agg(n=("file", "size"), n_splits=("split", "nunique"),
                                        n_folders=("folder", "nunique"),
                                        splits=("split", lambda s: ",".join(sorted(set(s)))),
                                        folders=("folder", lambda s: ",".join(sorted(set(s)))))
    src.to_csv(out / "source_groups.csv")
    summary["unique_source_photos"] = int(len(src))
    summary["copies_per_source"] = src["n"].value_counts().sort_index().to_dict()
    summary["sources_in_multiple_splits"] = int((src["n_splits"] > 1).sum())
    summary["images_from_sources_in_multiple_splits"] = int(src.loc[src["n_splits"] > 1, "n"].sum())
    summary["sources_in_multiple_folders"] = int((src["n_folders"] > 1).sum())
    dates = imgs["source_id"].str.extract(r"(\d{4}-\d{2}-\d{2})")[0]
    summary["capture_dates_from_filenames"] = dates.value_counts().sort_index().to_dict()
    summary["capture_dates_by_split"] = pd.crosstab(dates, imgs["split"]).to_dict()

    with open(out / "summary.json", "w") as f:
        json.dump(summary, f, indent=2, default=str)

    # Figures
    ct = pd.crosstab(imgs["folder"], imgs["split"])[SPLITS]
    ax = ct.plot(kind="barh", figsize=(9, 5), logx=True)
    ax.set_xlabel("images (log scale)")
    ax.set_title("Images per folder label and split")
    plt.tight_layout()
    plt.savefig(out / "class_distribution.png", dpi=110)
    plt.close()

    if len(objs):
        ct = pd.crosstab(objs["class_id"], objs["split"]).reindex(columns=SPLITS, fill_value=0)
        ax = ct.plot(kind="bar", figsize=(9, 4), logy=True)
        ax.set_ylabel("polygons (log scale)")
        ax.set_title("Annotated polygons per class id and split")
        plt.tight_layout()
        plt.savefig(out / "class_id_distribution.png", dpi=110)
        plt.close()

    sample_grid(imgs, data_root, out / "samples_by_folder.png", "folder")
    if len(objs):
        id_imgs = imgs.assign(c=imgs["class_ids"].str.split()).explode("c").dropna(subset=["c"])
        id_imgs = id_imgs.reset_index(drop=True)
        sample_grid(id_imgs, data_root, out / "samples_by_class_id.png", "c", n_per_group=5)

    print(json.dumps(summary, indent=1, default=str))


if __name__ == "__main__":
    main()
