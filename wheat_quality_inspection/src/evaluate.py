"""Evaluate a trained checkpoint on one split and write metrics + plots.

Run on `valid` while comparing models. Run on `test` only once, for the final
chosen model, so the test split never influences model selection.
"""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch
from torch.utils.data import DataLoader

from wheat_common import (KernelDataset, build_transforms, compute_metrics, group_bootstrap_ci,
                          load_checkpoint, predict, save_json)


def plot_confusion(cm, classes, title, path):
    cm = np.asarray(cm)
    norm = cm / cm.sum(1, keepdims=True).clip(min=1)
    fig, ax = plt.subplots(figsize=(6, 5))
    ax.imshow(norm, cmap="Blues", vmin=0, vmax=1)
    for i in range(len(classes)):
        for j in range(len(classes)):
            ax.text(j, i, f"{cm[i, j]}\n{norm[i, j]:.0%}", ha="center", va="center",
                    color="white" if norm[i, j] > 0.5 else "black", fontsize=9)
    ax.set_xticks(range(len(classes)), classes, rotation=30, ha="right")
    ax.set_yticks(range(len(classes)), classes)
    ax.set_xlabel("predicted")
    ax.set_ylabel("true")
    ax.set_title(title)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ckpt", required=True)
    ap.add_argument("--split-csv", default="data/splits/split.csv")
    ap.add_argument("--split", default="valid", choices=["train", "valid", "test"])
    ap.add_argument("--batch-size", type=int, default=64)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model, ck = load_checkpoint(args.ckpt, device)
    classes = ck["classes"]
    df = pd.read_csv(args.split_csv)
    df = df[df.new_split == args.split].reset_index(drop=True)
    dl = DataLoader(KernelDataset(df, classes, build_transforms(ck["img_size"], False)),
                    batch_size=args.batch_size, num_workers=args.workers, shuffle=False)
    probs, y = predict(model, dl, device)
    pred = probs.argmax(1)

    m = compute_metrics(y, pred, classes)
    m["ci"] = group_bootstrap_ci(y, pred, df.group.values, classes)
    m.update(split=args.split, n_images=int(len(df)), n_source_photos=int(df.source_id.nunique()),
             checkpoint=str(args.ckpt), arch=ck["arch"], img_size=ck["img_size"],
             note="Counts are photos (3 augmented copies per source photo), not physical grains.")

    out = Path(args.out or Path(args.ckpt).parent / f"eval_{args.split}")
    out.mkdir(parents=True, exist_ok=True)
    save_json(m, out / "metrics.json")
    plot_confusion(m["confusion_matrix"], classes, f"{ck['arch']} - {args.split} (n={len(df)})",
                   out / "confusion_matrix.png")
    pd.DataFrame({"path": df.path, "true": [classes[i] for i in y], "pred": [classes[i] for i in pred],
                  "confidence": probs.max(1), "sublabel": df.sublabel,
                  **{f"p_{c}": probs[:, i] for i, c in enumerate(classes)}}).to_csv(out / "predictions.csv", index=False)

    print(f"{args.split}: acc {m['accuracy']:.4f} {m['ci']['accuracy_95ci']} | bal_acc {m['balanced_accuracy']:.4f}"
          f" | macro-F1 {m['macro_f1']:.4f} {m['ci']['macro_f1_95ci']}")
    for c, v in m["per_class"].items():
        print(f"  {c:14s} P {v['precision']:.3f} R {v['recall']:.3f} F1 {v['f1']:.3f} n {v['support']}")
    print("confusion (rows=true):", m["confusion_matrix"])


if __name__ == "__main__":
    main()
