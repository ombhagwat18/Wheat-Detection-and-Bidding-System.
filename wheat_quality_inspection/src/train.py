"""PHASE 4/5: train a kernel classifier on the group-aware split.

Model selection uses the valid split only. The test split is never loaded here;
use src/evaluate.py for the one-off final test evaluation.
"""
import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from torch.utils.data import DataLoader

from wheat_common import (ARCHS, KernelDataset, build_model, build_transforms, compute_metrics,
                          predict, save_json)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="data/splits/split.csv")
    ap.add_argument("--mapping", default="data/splits/label_mapping.json")
    ap.add_argument("--arch", default="efficientnet_b0", choices=ARCHS)
    ap.add_argument("--img-size", type=int, default=320)
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--weight-decay", type=float, default=1e-4)
    ap.add_argument("--label-smoothing", type=float, default=0.1)
    ap.add_argument("--patience", type=int, default=8)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default=None, help="run directory (default models/<arch>_<img>)")
    args = ap.parse_args()

    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    amp = device.type == "cuda"
    print(f"device: {device}" + (f" ({torch.cuda.get_device_name(0)})" if amp else " - CUDA unavailable, CPU fallback"))

    classes = json.loads(Path(args.mapping).read_text())["classes"]
    df = pd.read_csv(args.split)
    tr, va = df[df.new_split == "train"], df[df.new_split == "valid"]
    out = Path(args.out or f"models/{args.arch}_{args.img_size}")
    out.mkdir(parents=True, exist_ok=True)

    dl_kw = dict(batch_size=args.batch_size, num_workers=args.workers, pin_memory=amp,
                 persistent_workers=args.workers > 0)
    train_dl = DataLoader(KernelDataset(tr, classes, build_transforms(args.img_size, True)),
                          shuffle=True, drop_last=True, **dl_kw)
    valid_dl = DataLoader(KernelDataset(va, classes, build_transforms(args.img_size, False)),
                          shuffle=False, **dl_kw)

    # Inverse-sqrt-frequency class weights soften the 27:1 healthy vs healthy-50-40 imbalance.
    counts = tr.label.value_counts().reindex(classes).values.astype(float)
    weights = torch.tensor((counts.sum() / counts) ** 0.5, dtype=torch.float32)
    weights = weights / weights.mean()
    print("train counts:", dict(zip(classes, counts.astype(int))), "| loss weights:",
          dict(zip(classes, weights.numpy().round(2))))

    model = build_model(args.arch, len(classes)).to(device)
    criterion = nn.CrossEntropyLoss(weight=weights.to(device), label_smoothing=args.label_smoothing)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=args.lr, epochs=args.epochs,
                                                steps_per_epoch=len(train_dl), pct_start=0.1)
    scaler = torch.amp.GradScaler("cuda", enabled=amp)

    history, best_f1, best_epoch, stale = [], -1.0, -1, 0
    for epoch in range(1, args.epochs + 1):
        model.train()
        t0, loss_sum, n = time.time(), 0.0, 0
        for x, y in train_dl:
            x, y = x.to(device, non_blocking=True), y.to(device, non_blocking=True)
            opt.zero_grad(set_to_none=True)
            with torch.autocast(device.type, dtype=torch.float16, enabled=amp):
                loss = criterion(model(x), y)
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            sched.step()
            loss_sum += loss.item() * len(y)
            n += len(y)

        probs, yv = predict(model, valid_dl, device, amp)
        m = compute_metrics(yv, probs.argmax(1), classes)
        row = {"epoch": epoch, "train_loss": loss_sum / n, "valid_acc": m["accuracy"],
               "valid_bal_acc": m["balanced_accuracy"], "valid_macro_f1": m["macro_f1"],
               "lr": opt.param_groups[0]["lr"], "sec": time.time() - t0}
        history.append(row)
        print(" | ".join(f"{k} {v:.4f}" if isinstance(v, float) else f"{k} {v}" for k, v in row.items()))

        if m["macro_f1"] > best_f1:
            best_f1, best_epoch, stale = m["macro_f1"], epoch, 0
            torch.save({"arch": args.arch, "classes": classes, "img_size": args.img_size,
                        "state_dict": model.state_dict(), "epoch": epoch,
                        "valid_metrics": m, "args": vars(args)}, out / "best.pt")
        else:
            stale += 1
            if stale >= args.patience:
                print(f"early stop: no valid macro-F1 gain for {args.patience} epochs")
                break

    pd.DataFrame(history).to_csv(out / "history.csv", index=False)
    save_json({"best_epoch": best_epoch, "best_valid_macro_f1": best_f1, "device": str(device),
               "peak_gpu_mem_mb": torch.cuda.max_memory_allocated() / 2**20 if amp else None,
               "args": vars(args)}, out / "train_summary.json")
    print(f"best valid macro-F1 {best_f1:.4f} at epoch {best_epoch}; checkpoint {out / 'best.pt'}")


if __name__ == "__main__":
    main()
