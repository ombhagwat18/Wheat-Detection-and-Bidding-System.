"""Evaluate the multi-grain detector once on the GrainDet TEST split and write a report next to the weights.

Two views:
1. Tile level: the standard Ultralytics box mAP on the 1500x1500 test tiles (what training optimised).
2. Full photo: each raw test photo goes through the API's own DetectionService.detect (tiling, dropping boxes
   cut by an inner tile side, cross-tile NMS) at the API's confidence threshold, and the result is matched to the COCO ground truth
   (IoU >= 0.5, greedy by confidence). This gives kernels found/missed, class accuracy on found kernels, and
   the per-photo count error, which is what a user sees.

Usage (paths as arguments, run isolated because the COCO JSON comes from a download):
  backend/.venv/Scripts/python.exe -I scripts/eval_grain.py \
      --weights ai_models/grain_detection/runs/grain_v1/weights/best.pt \
      --src "D:/project/_downloads/graindet_wheat/extracted/wheat" --device 0
"""
import argparse
import hashlib
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.ai.detection import DetectionService  # noqa: E402  the API's own pipeline
from app.core.config import get_settings  # noqa: E402

GRAIN = ROOT / "ai_models" / "grain_detection"
CODES = {"NOR": "normal", "SD": "sprouted", "FS": "fusarium_shriveled", "BP": "black_point", "MY": "moldy",
         "BN": "broken", "AP": "pest_damaged", "IM": "impurity"}
Image.MAX_IMAGE_PIXELS = 60_000_000


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter + 1e-9)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--weights", required=True)
    ap.add_argument("--src", required=True, help="extracted 'wheat' folder of raw_wheat.zip")
    ap.add_argument("--device", default="0")
    a = ap.parse_args()
    from ultralytics import YOLO

    s = get_settings()
    w = (ROOT / a.weights).resolve()
    model = YOLO(str(w))
    out = {"weights": w.relative_to(ROOT).as_posix(), "md5": hashlib.md5(w.read_bytes()).hexdigest(),
           "device": a.device, "imgsz": s.grain_imgsz, "tile_px": s.grain_tile_px}

    m = model.val(data=str(GRAIN / "dataset" / "data.yaml"), split="test", imgsz=s.grain_imgsz, batch=4,
                  device=a.device, plots=False, verbose=False, project=str(GRAIN / "runs" / "_eval"),
                  name="test", exist_ok=True)
    per = {}
    for j, k in enumerate(m.box.ap_class_index.tolist()):
        p, r, ap50, ap5095 = m.box.class_result(j)
        per[m.names[k]] = {"precision": p, "recall": r, "mAP50": ap50, "mAP50_95": ap5095}
    out["tile_test"] = {"box_mAP50": m.box.map50, "box_mAP50_95": m.box.map, "per_class": per}

    # Full photos with the API pipeline.
    coco = json.loads((Path(a.src) / "images" / "instances_wheat_test2023.json").read_text(encoding="utf-8"))
    cats = {c["id"]: CODES[c["name"]] for c in coco["categories"]}
    gts = defaultdict(list)
    for an in coco["annotations"]:
        x, y, bw, bh = an["bbox"]
        gts[an["image_id"]].append((cats[an["category_id"]], [x, y, x + bw, y + bh]))
    names = [model.names[i] for i in sorted(model.names)]
    conf_mat = {g: Counter() for g in names}
    tot = Counter()
    gt_cls, pred_cls = Counter(), Counter()
    rel_err, times = [], []
    det = DetectionService(a.weights, s.grain_min_confidence, task="grain", tile=s.grain_tile_px,
                           imgsz=s.grain_imgsz)
    for im in coco["images"]:
        bgr = np.ascontiguousarray(np.asarray(Image.open(
            Path(a.src) / "images" / "test" / Path(im["file_name"]).name).convert("RGB"))[:, :, ::-1])
        t = time.perf_counter()
        preds = det.detect(bgr)
        times.append((time.perf_counter() - t) * 1000)
        g = gts[im["id"]]
        used = set()
        matched = 0
        for o in sorted(preds, key=lambda o: -o.confidence):
            best, bj = 0.5, -1
            for j, (_, gb) in enumerate(g):
                if j not in used:
                    v = iou(o.box, gb)
                    if v >= best:
                        best, bj = v, j
            if bj >= 0:
                used.add(bj)
                matched += 1
                conf_mat[g[bj][0]][o.class_name] += 1
        tot.update(gt=len(g), pred=len(preds), matched=matched)
        gt_cls.update(c for c, _ in g)
        pred_cls.update(o.class_name for o in preds)
        rel_err.append(abs(len(preds) - len(g)) / max(len(g), 1))
    correct = sum(conf_mat[c][c] for c in names)
    out["full_photo_test"] = {
        "photos": len(coco["images"]), "conf_threshold": s.grain_min_confidence, "match_iou": 0.5,
        "kernels_in_ground_truth": tot["gt"], "kernels_predicted": tot["pred"], "matched": tot["matched"],
        "recall_kernel_found": tot["matched"] / tot["gt"], "precision_box_is_a_kernel": tot["matched"] / tot["pred"],
        "class_accuracy_on_matched": correct / max(tot["matched"], 1),
        "per_class_recall_on_matched": {c: conf_mat[c][c] / max(sum(conf_mat[c].values()), 1) for c in names},
        "count_ground_truth_vs_predicted": {c: [gt_cls[c], pred_cls[c]] for c in names},
        "per_photo_count_error": {"median": float(np.median(rel_err)), "max": float(np.max(rel_err))},
        "confusion_gt_to_pred": {c: dict(conf_mat[c]) for c in names},
        "ms_per_photo": {"median": float(np.median(times)), "p95": float(np.percentile(times, 95))},
    }
    rep = w.parent.parent / "evaluation.json"
    rep.write_text(json.dumps(out, indent=2, default=float))
    print(json.dumps(out, indent=2, default=float))


if __name__ == "__main__":
    main()
