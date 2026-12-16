"""PHASE 3: build a leakage-free, group-aware train/valid/test split.

The original WheatVision split is not independent: 956 of 1,494 source photos
have augmented copies in more than one split (see reports/dataset_report).
This script never copies, moves or edits dataset files. It writes a CSV that
references the original image paths, together with the label mapping it used.

Grouping: all Roboflow copies of one source photo, plus every source photo
taken in the same WhatsApp capture second (likely burst shots of one kernel),
form one group. A group is never split across train/valid/test.
"""
import argparse
import json
import re
from pathlib import Path

import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

# Original folder -> training class. Original folder is kept as `sublabel`.
LABEL_MAP = {
    "healthy": "healthy",
    "damage": "damaged",
    "insectdamage": "damaged",
    "staindamage": "damaged",
    "shriveledseed": "damaged",
    "healthy-70-60": "healthy-70-60",
    "healthy-50-40": "healthy-50-40",
    "objects": None,   # foreign material, 1 source photo: excluded
    "unknown": None,   # unlabelled, 2 source photos: excluded
}
MAP_REASONS = {
    "damaged": "insectdamage (5 sources), staindamage (8) and shriveledseed (1) are all "
               "defective kernels with too few photos to learn as separate classes; merged "
               "into damaged. Original folder is preserved in `sublabel`.",
    "healthy-70-60 / healthy-50-40": "kept separate: visually distinct (greener kernels), "
               "58 and 25 source photos. Meaning is 'percentage-based selection' per the "
               "dataset owner; the exact definition is not documented.",
    "excluded": "objects (1 source photo, not a wheat kernel) and unknown (2 source photos, "
                "no annotations) cannot be learned or evaluated.",
}
CLASSES = ["healthy", "damaged", "healthy-70-60", "healthy-50-40"]
TS_RE = re.compile(r"WhatsApp-Image-(\d{4}-\d\d-\d\d)-at-(\d+-\d+-\d+-[AP]M)")


def capture_group(source_id: str) -> str:
    m = TS_RE.match(source_id)
    return f"{m.group(1)}_{m.group(2)}" if m else source_id


def pick_fold(X, y, groups, n_splits, seed):
    """Return (rest_idx, held_idx) for the fold whose class mix best matches y."""
    sgkf = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    overall = y.value_counts(normalize=True)
    best = None
    for rest, held in sgkf.split(X, y, groups):
        held_y = y.iloc[held]
        if held_y.nunique() < y.nunique():
            continue
        dev = (held_y.value_counts(normalize=True).reindex(overall.index, fill_value=0)
               - overall).abs().sum()
        if best is None or dev < best[0]:
            best = (dev, rest, held)
    if best is None:
        raise RuntimeError("no fold contains every class")
    return best[1], best[2]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="dataset root containing train/valid/test")
    ap.add_argument("--inventory", default="reports/dataset_report/image_inventory.csv")
    ap.add_argument("--out", default="data/splits")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    root = Path(args.data)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    inv = pd.read_csv(args.inventory)
    inv["path"] = [str(root / s / "images" / f / n) for s, f, n in zip(inv.split, inv.folder, inv.file)]
    inv["label_path"] = [str(root / s / "annotations" / f / (Path(n).stem + ".txt"))
                         for s, f, n in zip(inv.split, inv.folder, inv.file)]
    missing = [p for p in inv.path if not Path(p).is_file()]
    if missing:
        raise FileNotFoundError(f"{len(missing)} images not found, e.g. {missing[0]}")

    inv["label"] = inv.folder.map(LABEL_MAP)
    inv["sublabel"] = inv.folder
    inv["group"] = inv.source_id.map(capture_group)
    df = inv[inv.label.notna()].copy().reset_index(drop=True)
    excluded = inv[inv.label.isna()]

    # 70 / 15 / 15 by group: hold out 1/7 for test, then 1/6 of the rest for valid.
    rest, test = pick_fold(df, df.label, df.group, 7, args.seed)
    df.loc[test, "new_split"] = "test"
    r = df.iloc[rest]
    tr, va = pick_fold(r, r.label, r.group, 6, args.seed)
    df.loc[r.index[tr], "new_split"] = "train"
    df.loc[r.index[va], "new_split"] = "valid"

    # Leakage checks: none of these keys may appear in more than one split.
    checks = {}
    for key in ("group", "source_id", "md5"):
        n = int((df.groupby(key).new_split.nunique() > 1).sum())
        checks[f"{key}_crossing_splits"] = n
        if n:
            raise AssertionError(f"leakage: {n} {key} values cross splits")

    cols = ["path", "label_path", "label", "sublabel", "new_split", "split", "source_id", "group", "md5"]
    df_out = df[cols].rename(columns={"split": "original_split"})
    df_out.to_csv(out / "split.csv", index=False)

    counts = pd.crosstab(df.label, df.new_split).reindex(CLASSES)[["train", "valid", "test"]]
    sources = df.groupby(["label", "new_split"]).source_id.nunique().unstack().reindex(CLASSES)[["train", "valid", "test"]]
    sub = pd.crosstab(df.sublabel, df.new_split)[["train", "valid", "test"]]
    summary = {
        "seed": args.seed,
        "grouping": "capture second (WhatsApp timestamp), which contains all Roboflow copies of a source photo",
        "classes": CLASSES,
        "label_map": LABEL_MAP,
        "mapping_reasons": MAP_REASONS,
        "n_images_used": int(len(df)),
        "n_images_excluded": int(len(excluded)),
        "excluded_by_folder": excluded.folder.value_counts().to_dict(),
        "n_groups": int(df.group.nunique()),
        "images_per_class_split": counts.to_dict(orient="index"),
        "source_photos_per_class_split": sources.to_dict(orient="index"),
        "images_per_original_folder_split": sub.to_dict(orient="index"),
        "leakage_checks": checks,
        "note": "Image counts are photo counts (3 augmented copies per source photo), not physical grain counts.",
    }
    (out / "split_summary.json").write_text(json.dumps(summary, indent=2))
    (out / "label_mapping.json").write_text(json.dumps(
        {"classes": CLASSES, "folder_to_class": LABEL_MAP, "reasons": MAP_REASONS}, indent=2))

    print("images per class/split:\n", counts, "\n")
    print("source photos per class/split:\n", sources, "\n")
    print("original folder per split:\n", sub, "\n")
    print("excluded:", summary["excluded_by_folder"], "| groups:", summary["n_groups"], "| checks:", checks)


if __name__ == "__main__":
    main()
