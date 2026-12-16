"""Detection services (YOLO via Ultralytics). Each is disabled until its weights are configured.

- "detection" (DETECTOR_WEIGHTS): trained on WheatVision single-kernel photos; finds the kernel outline and the
  marked regions inside it. Counts are objects in one photo, not grains of a sample.
- "grain" (GRAIN_DETECTOR_WEIGHTS): trained on GrainDet tray photos (many kernels per photo); one box per kernel
  with a quality class. Large photos are tiled like the training data and boxes merged with NMS.
  With GRAIN_REPORT_CLASSES false (the default), every box is reported as "unclassified": the quality classes
  were right on only half the kernels of the GrainDet test split (see ai_models/grain_detection/runs/*/evaluation.json).
With weights empty or missing, `available` is False and the API answers with 503 instead of returning fake boxes.
"""
import io
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import List, Optional

import numpy as np
from PIL import Image, ImageDraw

from ..core.config import PROJECT_ROOT, get_settings
from .classification import file_md5

log = logging.getLogger("wheat.ai.detection")


UNCLASSIFIED = "unclassified"


@dataclass
class DetectedObject:
    class_id: int
    class_name: str
    confidence: float
    box: List[float]  # x1, y1, x2, y2 in original-image pixels
    polygon: Optional[List[List[float]]] = None


@dataclass
class DetectionResult:
    objects: List[DetectedObject]
    counts: dict
    inference_ms: float
    annotated_png: bytes


@dataclass
class DetectorInfo:
    available: bool
    reason: str
    name: str = ""
    task: str = "detection"
    architecture: str = ""
    version: str = ""
    checkpoint_path: str = ""
    checkpoint_md5: str = ""
    classes: List[str] = field(default_factory=list)
    input_size: Optional[int] = None


class DetectionService:
    task = "detection"
    weights_env = "DETECTOR_WEIGHTS"

    def __init__(self, weights: str, min_confidence: float = 0.25, task: str = "detection",
                 weights_env: str = "DETECTOR_WEIGHTS", tile: int = 0, imgsz: Optional[int] = None,
                 report_classes: bool = True):
        self.task, self.weights_env, self.tile, self.imgsz = task, weights_env, tile, imgsz
        self.report_classes = report_classes
        self.model = None
        self.min_confidence = min_confidence
        self._lock = threading.Lock()
        if not weights:
            self.info = DetectorInfo(False, f"No {task} model configured ({weights_env} is empty).", task=task)
            return
        path = get_settings().resolve(weights)
        if not path.is_file():
            self.info = DetectorInfo(False, f"{task.title()} weights not found: {weights}", task=task)
            return
        try:
            from ultralytics import YOLO
            self.model = YOLO(str(path))
        except Exception as e:  # missing package or incompatible weights
            log.exception("could not load detector")
            self.info = DetectorInfo(False, f"{task.title()} model failed to load: {type(e).__name__}: {e}", task=task)
            return
        md5 = file_md5(path)
        names = self.model.names
        rel = path.relative_to(PROJECT_ROOT).as_posix() if PROJECT_ROOT in path.parents else path.name
        name = path.parent.parent.name if path.stem in ("best", "last") else path.stem
        self.info = DetectorInfo(True, "loaded", name=name, task=task, architecture=f"ultralytics-{self.model.task}",
                                 version=md5[:12], checkpoint_path=rel, checkpoint_md5=md5,
                                 classes=[names[i] for i in sorted(names)] if report_classes else [UNCLASSIFIED],
                                 input_size=int(imgsz or self.model.overrides.get("imgsz", 640) or 640))

    @property
    def available(self) -> bool:
        return self.model is not None

    def _run(self, arr: np.ndarray, ox: int = 0, oy: int = 0) -> List[DetectedObject]:
        kw = {"imgsz": self.info.input_size} if self.imgsz else {}
        res = self.model.predict(arr, conf=self.min_confidence, verbose=False, max_det=1000, **kw)[0]
        objs: List[DetectedObject] = []
        polys = res.masks.xy if getattr(res, "masks", None) is not None else None
        if res.boxes is not None:
            for i, (b, c, k) in enumerate(zip(res.boxes.xyxy.tolist(), res.boxes.conf.tolist(),
                                              res.boxes.cls.tolist())):
                poly = [[x + ox, y + oy] for x, y in polys[i].tolist()] if polys is not None and i < len(polys) else None
                objs.append(DetectedObject(int(k), res.names[int(k)], float(c),
                                           [b[0] + ox, b[1] + oy, b[2] + ox, b[3] + oy], poly))
        return objs

    def predict(self, image: Image.Image) -> DetectionResult:
        if not self.available:
            raise RuntimeError(self.info.reason)
        bgr = np.ascontiguousarray(np.asarray(image.convert("RGB"))[:, :, ::-1])
        with self._lock:
            t = time.perf_counter()
            objs = self.detect(bgr)
            ms = (time.perf_counter() - t) * 1000
        counts: dict = {}
        for o in objs:
            counts[o.class_name] = counts.get(o.class_name, 0) + 1
        return DetectionResult(objs, counts, ms, draw_detections(image, objs))

    def detect(self, bgr: np.ndarray) -> List[DetectedObject]:
        """Boxes for a BGR array, relabelled "unclassified" when quality classes are not reported."""
        objs = self._detect(bgr)
        if not self.report_classes:
            for o in objs:
                o.class_id, o.class_name = 0, UNCLASSIFIED
        return objs

    def _detect(self, bgr: np.ndarray) -> List[DetectedObject]:
        """Large photos are tiled like the training data. A box cut by a tile side inside
        the photo is a partial copy: it is dropped when the overlapping tile saw that kernel whole, and joined with
        the other pieces when the kernel is wider than the overlap, so every tile cut it."""
        H, W = bgr.shape[:2]
        T = self.tile
        if not (T and max(W, H) > T * 1.2):
            return self._run(bgr)
        whole: List[DetectedObject] = []
        cut: List[DetectedObject] = []
        for y0 in _starts(H, T):
            for x0 in _starts(W, T):
                for o in self._run(bgr[y0:y0 + T, x0:x0 + T], x0, y0):
                    (cut if _cut_by_tile_edge(o.box, x0, y0, T, W, H) else whole).append(o)
        keep = _merge(whole)
        pieces: List[DetectedObject] = []
        for o in sorted(cut, key=lambda o: -o.confidence):
            if any(_ios(o.box, k.box) > 0.5 for k in keep):
                continue
            p = next((p for p in pieces if _ios(o.box, p.box) > 0.3), None)
            if p is None:
                pieces.append(DetectedObject(o.class_id, o.class_name, o.confidence, list(o.box), o.polygon))
            else:
                p.box = [min(p.box[0], o.box[0]), min(p.box[1], o.box[1]),
                         max(p.box[2], o.box[2]), max(p.box[3], o.box[3])]
                p.polygon = None
        return keep + pieces


EDGE_PX = 4


def _cut_by_tile_edge(box: List[float], x0: int, y0: int, tile: int, W: int, H: int) -> bool:
    """True when the box touches a tile side inside the photo. Tiles overlap by 20% (300 px at 1500), more than
    nearly all kernels (99th percentile 319 px on the GrainDet test split), so the kernel is usually whole next door."""
    return ((x0 > 0 and box[0] - x0 < EDGE_PX) or (y0 > 0 and box[1] - y0 < EDGE_PX)
            or (x0 + tile < W and box[2] - x0 > tile - EDGE_PX) or (y0 + tile < H and box[3] - y0 > tile - EDGE_PX))


def _ios(a: List[float], b: List[float]) -> float:
    """Intersection over the smaller box: 1.0 when one box lies inside the other."""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    small = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return ix * iy / small if small > 0 else 0.0


def _starts(length: int, tile: int) -> List[int]:
    """Tile origins with ~20% overlap, matching scripts/build_graindet_dataset.py."""
    if length <= tile:
        return [0]
    stride = int(tile * 0.8)
    xs = list(range(0, length - tile + 1, stride))
    if xs[-1] + tile < length:
        xs.append(length - tile)
    return xs


def _merge(objs: List[DetectedObject], iou_thr: float = 0.5) -> List[DetectedObject]:
    """Class-agnostic NMS across tiles: a kernel on a tile border is found twice; keep the more confident box."""
    if not objs:
        return objs
    import torch
    from torchvision.ops import nms
    boxes = torch.tensor([o.box for o in objs], dtype=torch.float32)
    keep = nms(boxes, torch.tensor([o.confidence for o in objs]), iou_thr).tolist()
    return [objs[i] for i in sorted(keep)]


PALETTE = [(230, 57, 70), (42, 157, 143), (233, 196, 106), (69, 123, 157), (244, 162, 97), (131, 56, 236)]


def draw_detections(image: Image.Image, objs: List[DetectedObject]) -> bytes:
    im = image.convert("RGB").copy()
    d = ImageDraw.Draw(im)
    lw = max(2, round(min(im.size) / 250))
    for o in objs:
        col = PALETTE[o.class_id % len(PALETTE)]
        if o.polygon and len(o.polygon) > 2:
            d.polygon([tuple(p) for p in o.polygon], outline=col, width=lw)
        d.rectangle(o.box, outline=col, width=lw)
        d.text((o.box[0] + lw, max(0, o.box[1] - 12)), f"{o.class_name} {o.confidence:.2f}", fill=col)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()
