"""Classification service: wraps the existing KernelClassifier from src/inference.py.

Reusing that class keeps one preprocessing path (EXIF transpose, RGB, resize to the checkpoint's
input size, ImageNet normalisation) shared with training and evaluation.
"""
import hashlib
import json
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from ..core.config import PROJECT_ROOT, get_settings

if str(PROJECT_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))


def file_md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class ClassificationResult:
    label: str
    confidence: float
    probabilities: Dict[str, float]
    uncertain: bool
    quality: dict
    inference_ms: float
    heatmap_png: Optional[bytes] = None


@dataclass
class ClassifierInfo:
    name: str
    task: str
    architecture: str
    version: str
    checkpoint_path: str
    checkpoint_md5: str
    classes: List[str]
    input_size: int
    device: str
    min_confidence: float
    metrics: dict = field(default_factory=dict)
    notes: str = ""


class ClassificationService:
    task = "classification"

    def __init__(self, checkpoint: str):
        from inference import KernelClassifier  # noqa: E402 (from src/)
        self.ckpt_path = get_settings().resolve(checkpoint)
        if not self.ckpt_path.is_file():
            raise FileNotFoundError(f"classifier checkpoint not found: {checkpoint}")
        self.clf = KernelClassifier(self.ckpt_path)
        self._lock = threading.Lock()  # Grad-CAM uses hooks on the shared model; serialise inference
        md5 = file_md5(self.ckpt_path)
        rel = self.ckpt_path.relative_to(PROJECT_ROOT).as_posix() if PROJECT_ROOT in self.ckpt_path.parents \
            else self.ckpt_path.name
        self.info = ClassifierInfo(
            name=f"{self.clf.arch}_{self.clf.img_size}", task=self.task, architecture=self.clf.arch,
            version=md5[:12], checkpoint_path=rel, checkpoint_md5=md5, classes=list(self.clf.classes),
            input_size=self.clf.img_size, device=str(self.clf.device), min_confidence=self.clf.min_confidence,
            metrics=self._load_metrics(), notes=self._load_notes())

    def _load_metrics(self) -> dict:
        out = {}
        for split in ("valid", "test"):
            p = self.ckpt_path.parent / f"eval_{split}" / "metrics.json"
            if p.is_file():
                m = json.loads(p.read_text())
                out[split] = {k: m.get(k) for k in ("accuracy", "balanced_accuracy", "macro_f1", "n_images",
                                                    "n_source_photos", "per_class", "ci")}
        val = PROJECT_ROOT / "reports" / "validation" / "test_evaluation.json"
        if val.is_file():
            m = json.loads(val.read_text())
            out["test_cpu_fp32_validation"] = {"accuracy": m["metrics"]["accuracy"],
                                               "macro_f1": m["metrics"]["macro_f1"],
                                               "ece": m["metrics"].get("ece")}
        return out

    def _load_notes(self) -> str:
        p = PROJECT_ROOT / "models" / "deployed.json"
        if p.is_file():
            d = json.loads(p.read_text())
            return f"Selected on {d.get('selected_on', '?')}. {d.get('reason', '')}"
        return ""

    def predict(self, image, explain: bool = False) -> ClassificationResult:
        from inference import overlay_heatmap
        import io
        with self._lock:
            t = time.perf_counter()
            r = self.clf.predict(image, explain=explain)
            ms = (time.perf_counter() - t) * 1000
        q = r.quality
        quality = {"brightness": q.brightness, "contrast": q.contrast, "sharpness": q.sharpness,
                   "n_objects": q.n_objects, "foreground": q.foreground, "border_spread": q.border_spread,
                   "scene_ok": q.scene_ok, "warnings": list(q.warnings)}
        heat = None
        if r.heatmap is not None:
            buf = io.BytesIO()
            overlay_heatmap(image, r.heatmap).save(buf, format="PNG")
            heat = buf.getvalue()
        return ClassificationResult(r.label, r.confidence, r.probabilities, r.uncertain, quality, ms, heat)
