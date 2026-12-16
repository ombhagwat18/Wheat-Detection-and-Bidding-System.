"""Train the kernel/region YOLOv8n-seg detector on CPU or CUDA.

Model selection uses the VALID split only (Ultralytics keeps best.pt by validation fitness). The test split is
evaluated once, afterwards, by scripts/eval_yolo.py.

Usage: backend/.venv/Scripts/python.exe scripts/train_yolo.py [--epochs 60] [--device cpu]
"""
import argparse
import json
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parents[1]
DET = ROOT / "ai_models" / "detection"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--patience", type=int, default=12)
    ap.add_argument("--imgsz", type=int, default=512)  # WheatVision photos are 512x512
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--device", default=None)
    ap.add_argument("--name", default="kernel_region_v1")
    a = ap.parse_args()
    device = a.device or ("0" if torch.cuda.is_available() else "cpu")
    print(f"CUDA available: {torch.cuda.is_available()} -> training on {device}")

    from ultralytics import YOLO
    model = YOLO(str(DET / "pretrained" / "yolov8n-seg.pt"))
    model.train(data=str(DET / "dataset" / "data.yaml"), epochs=a.epochs, patience=a.patience, imgsz=a.imgsz,
                batch=a.batch, workers=a.workers, device=device, project=str(DET / "runs"), name=a.name,
                exist_ok=False, seed=0, deterministic=True, plots=False, verbose=True,
                # Photos show one kernel in a fixed pose on a plain background: keep augmentation moderate.
                mosaic=0.5, close_mosaic=5, degrees=15, flipud=0.5, fliplr=0.5)
    run = Path(model.trainer.save_dir)
    (run / "selection.json").write_text(json.dumps({
        "selected_by": "best validation fitness (valid split only)", "device": device,
        "epochs_requested": a.epochs, "best": str((run / "weights" / "best.pt").relative_to(ROOT).as_posix()),
    }, indent=2))
    print("run dir:", run)


if __name__ == "__main__":
    main()
