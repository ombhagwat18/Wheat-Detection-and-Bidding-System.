"""Evaluate the trained detector once on the TEST split and write a report next to the weights.

Usage: backend/.venv/Scripts/python.exe scripts/eval_yolo.py --weights ai_models/detection/runs/<run>/weights/best.pt
"""
import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DET = ROOT / "ai_models" / "detection"


def md5(p: Path) -> str:
    h = hashlib.md5()
    h.update(p.read_bytes())
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--weights", required=True)
    ap.add_argument("--device", default="cpu")
    a = ap.parse_args()
    from ultralytics import YOLO
    w = (ROOT / a.weights).resolve()
    model = YOLO(str(w))
    out = {"weights": w.relative_to(ROOT).as_posix(), "md5": md5(w), "device": a.device}
    for split in ("valid", "test"):
        m = model.val(data=str(DET / "dataset" / "data.yaml"), split="val" if split == "valid" else "test",
                      imgsz=512, batch=16, device=a.device, plots=False, verbose=False,
                      project=str(DET / "runs" / "_eval"), name=split, exist_ok=True)
        per = {}
        for i, name in m.names.items():
            p, r, ap50, ap = m.box.class_result(i)
            mp, mr, map50, mapv = m.seg.class_result(i)
            per[name] = {"box": {"precision": p, "recall": r, "mAP50": ap50, "mAP50_95": ap},
                         "mask": {"precision": mp, "recall": mr, "mAP50": map50, "mAP50_95": mapv}}
        out[split] = {"box_mAP50": m.box.map50, "box_mAP50_95": m.box.map, "mask_mAP50": m.seg.map50,
                      "mask_mAP50_95": m.seg.map, "per_class": per}

    # Kernel-count agreement on test: one kernel per WheatVision photo, so a correct detector finds exactly one.
    imgs = sorted((DET / "dataset" / "images" / "test").glob("*"))
    counts, times = [], []
    for p in imgs:
        t = time.perf_counter()
        r = model.predict(str(p), imgsz=512, conf=0.25, device=a.device, verbose=False)[0]
        times.append((time.perf_counter() - t) * 1000)
        counts.append(int((r.boxes.cls == 0).sum()) if r.boxes is not None else 0)
    c = np.array(counts)
    out["test_kernel_count"] = {"images": len(c), "exactly_one": int((c == 1).sum()), "zero": int((c == 0).sum()),
                                "more_than_one": int((c > 1).sum()), "conf_threshold": 0.25,
                                "note": "Each test photo contains one kernel."}
    out["cpu_ms_per_image"] = {"median": float(np.median(times)), "p95": float(np.percentile(times, 95))}
    rep = w.parent.parent / "evaluation.json"
    rep.write_text(json.dumps(out, indent=2, default=float))
    print(json.dumps(out, indent=2, default=float))


if __name__ == "__main__":
    main()
