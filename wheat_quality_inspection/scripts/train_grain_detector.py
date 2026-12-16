"""Train the multi-grain wheat detector (YOLOv8n, boxes) on the tiled GrainDet dataset.

Model selection uses the valid split only (Ultralytics keeps best.pt by validation fitness). The test split
(different capture days, September 2022) is evaluated once afterwards with scripts/eval_yolo.py.
Dataset license: CC BY-NC-SA 4.0, non-commercial use only (see ai_models/grain_detection/dataset/build_info.json).

Usage: backend/.venv/Scripts/python.exe scripts/train_grain_detector.py [--epochs 80] [--imgsz 1024]
"""
import argparse
import json
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parents[1]
DET = ROOT / "ai_models" / "grain_detection"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=80)
    ap.add_argument("--patience", type=int, default=15)
    # Tiles are 1500 px with kernels ~200 px wide; at 1024 px a kernel is still ~135 px.
    ap.add_argument("--imgsz", type=int, default=1024)
    ap.add_argument("--batch", type=int, default=4)  # fits the 4 GB RTX 3050 at 1024 px
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--device", default=None)
    ap.add_argument("--weights", default=str(ROOT / "ai_models" / "detection" / "pretrained" / "yolov8n.pt"))
    ap.add_argument("--name", default="grain_v1")
    a = ap.parse_args()
    device = a.device or ("0" if torch.cuda.is_available() else "cpu")
    print(f"CUDA available: {torch.cuda.is_available()} -> training on {device}")

    from ultralytics import YOLO
    model = YOLO(a.weights)
    model.train(data=str(DET / "dataset" / "data.yaml"), epochs=a.epochs, patience=a.patience, imgsz=a.imgsz,
                batch=a.batch, workers=a.workers, device=device, project=str(DET / "runs"), name=a.name,
                exist_ok=False, seed=0, deterministic=True, plots=True, verbose=True, amp=True,
                # Top-down tray photos: any rotation/flip is valid, colour matters (black point, mould).
                degrees=90, flipud=0.5, fliplr=0.5, hsv_h=0.005, hsv_s=0.3, hsv_v=0.3, mosaic=1.0, close_mosaic=10,
                max_det=600)
    run = Path(model.trainer.save_dir)
    (run / "selection.json").write_text(json.dumps({
        "selected_by": "best validation fitness (valid split only)", "device": device, "imgsz": a.imgsz,
        "epochs_requested": a.epochs, "best": str((run / "weights" / "best.pt").relative_to(ROOT).as_posix()),
        "dataset_license": "CC BY-NC-SA 4.0 (non-commercial)",
    }, indent=2))
    print("run dir:", run)


if __name__ == "__main__":
    main()
