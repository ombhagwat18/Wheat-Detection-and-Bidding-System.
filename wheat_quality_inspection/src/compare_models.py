"""PHASE 6: compare single models, flip test-time augmentation (TTA) and an
ensemble on the VALID split only. Writes models/model_selection_valid.csv.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch.utils.data import DataLoader

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wheat_common import (KernelDataset, build_transforms, compute_metrics, group_bootstrap_ci,  # noqa: E402
                          load_checkpoint)

ARCH_RUNS = ["efficientnet_b0_320", "mobilenet_v3_small_320", "resnet18_320"]
FLIPS = [None, [3], [2], [2, 3]]  # none, horizontal, vertical, both


def tta_probs(model, loader, device, flips):
    outs = []
    with torch.no_grad():
        for flip in flips:
            ps = []
            for x, _ in loader:
                x = x.to(device)
                x = x.flip(flip) if flip else x
                with torch.autocast(device.type, dtype=torch.float16, enabled=device.type == "cuda"):
                    ps.append(torch.softmax(model(x).float(), 1).cpu())
            outs.append(torch.cat(ps).numpy())
    return outs


def main():
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    df = pd.read_csv("data/splits/split.csv")
    va = df[df.new_split == "valid"].reset_index(drop=True)
    probs, classes = {}, None
    for run in ARCH_RUNS:
        model, ck = load_checkpoint(f"models/{run}/best.pt", device)
        classes = ck["classes"]
        dl = DataLoader(KernelDataset(va, classes, build_transforms(ck["img_size"], False)),
                        batch_size=64, num_workers=0)
        outs = tta_probs(model, dl, device, FLIPS)
        probs[run] = outs[0]
        probs[run + " +TTA"] = np.mean(outs, 0)
        print("done", run, flush=True)
    probs["ensemble(3)"] = np.mean([probs[r] for r in ARCH_RUNS], 0)
    probs["ensemble(3) +TTA"] = np.mean([probs[r + " +TTA"] for r in ARCH_RUNS], 0)

    y = np.array([classes.index(l) for l in va.label])
    rows = []
    for name, p in probs.items():
        pred = p.argmax(1)
        m = compute_metrics(y, pred, classes)
        ci = group_bootstrap_ci(y, pred, va.group.values, classes, n_boot=500)
        rows.append({"variant": name, "accuracy": m["accuracy"], "balanced_accuracy": m["balanced_accuracy"],
                     "macro_f1": m["macro_f1"], "macro_f1_ci_low": ci["macro_f1_95ci"][0],
                     "macro_f1_ci_high": ci["macro_f1_95ci"][1],
                     **{f"f1_{c}": m["per_class"][c]["f1"] for c in classes}})
    out = pd.DataFrame(rows)
    out.to_csv("models/model_selection_valid.csv", index=False)
    print(out.round(4).to_string(index=False))


if __name__ == "__main__":
    main()
