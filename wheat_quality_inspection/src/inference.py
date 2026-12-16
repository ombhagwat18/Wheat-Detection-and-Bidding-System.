"""PHASE 8: single-image inference for the wheat kernel classifier.

Used by the FastAPI backend (backend/app/ai/classification.py) and usable from the command line:
    python src/inference.py --ckpt models/<run>/best.pt image1.jpg image2.jpg
"""
import argparse
import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import torch
from PIL import Image, ImageOps

from wheat_common import build_transforms, load_checkpoint

# Below this top-class probability the result is reported as "uncertain".
# This is an operating choice, not a validated threshold. See README.
DEFAULT_MIN_CONFIDENCE = 0.60


@dataclass
class ImageQuality:
    width: int
    height: int
    brightness: float      # mean grey level, 0-255
    contrast: float        # grey level std
    sharpness: float       # variance of Laplacian
    n_objects: int = 1     # foreground blobs found against the background (heuristic)
    foreground: float = 0.0  # fraction of the image covered by foreground
    border_spread: float = 0.0  # how non-uniform the image border is (0 = plain background)
    scene_ok: bool = True  # False when the photo does not look like one kernel on a plain background
    warnings: List[str] = field(default_factory=list)


@dataclass
class Prediction:
    label: str
    confidence: float
    probabilities: Dict[str, float]
    uncertain: bool
    quality: ImageQuality
    heatmap: Optional[np.ndarray] = None  # HxW in [0,1], same size as the model input


# Thresholds below were set from the TRAIN split (3,159 images), so that clean training
# photos almost never trigger them (see reports/validation/validation_report.md).
#   brightness: train min 121.9, p99.5 234.2, max 237.6
#   contrast:   train min 13.0
#   sharpness:  train p0.5 9.3, min 6.9 (Gaussian blur radius 1 drops the median to ~7)
#   scene:      train 3,156/3,159 single blob; border spread p99.5 42; foreground max 0.30
# They are warnings, not a validated quality gate.
MIN_SIDE = 128
DARK_BELOW = 100.0
BRIGHT_ABOVE = 240.0
LOW_CONTRAST_BELOW = 10.0
BLURRY_BELOW = 5.0
MAX_BORDER_SPREAD = 45.0
MAX_FOREGROUND = 0.32
MIN_BLOB_AREA = 0.004


def scene_stats(img: Image.Image, size: int = 256):
    """Rough check that the photo shows one object on a plain background.

    The background colour is the median of the image border; pixels far from it are
    foreground; connected foreground blobs larger than 0.4% of the image are counted.
    This is a heuristic warning, NOT a grain detector or counter.
    """
    from scipy import ndimage
    a = np.asarray(img.convert("RGB").resize((size, size), Image.BILINEAR), dtype=np.float32)
    b = 8
    border = np.concatenate([a[:b].reshape(-1, 3), a[-b:].reshape(-1, 3),
                             a[:, :b].reshape(-1, 3), a[:, -b:].reshape(-1, 3)])
    bg = np.median(border, 0)
    spread = float(np.median(np.abs(border - bg).sum(1)))
    d = ndimage.gaussian_filter(np.sqrt(((a - bg) ** 2).sum(2)), 1.0)
    hist, edges = np.histogram(d, bins=256, range=(0, max(float(d.max()), 1e-3)))
    p = hist / hist.sum()
    w = np.cumsum(p)
    mu = np.cumsum(p * edges[:-1])
    between = (mu[-1] * w - mu) ** 2 / (w * (1 - w) + 1e-12)  # Otsu
    t = max(float(edges[int(np.nanargmax(between))]), 25.0)
    m = ndimage.binary_closing(ndimage.binary_opening(d > t, np.ones((3, 3))), np.ones((7, 7)))
    lab, n = ndimage.label(m)
    areas = ndimage.sum(m, lab, range(1, n + 1)) / m.size if n else np.array([])
    return int((areas > MIN_BLOB_AREA).sum()), float(m.mean()), spread


def assess_quality(img: Image.Image) -> ImageQuality:
    grey = np.asarray(img.convert("L"), dtype=np.float32)
    # 3x3 Laplacian without OpenCV.
    lap = (-4 * grey[1:-1, 1:-1] + grey[:-2, 1:-1] + grey[2:, 1:-1] + grey[1:-1, :-2] + grey[1:-1, 2:])
    n_obj, fg, spread = scene_stats(img)
    q = ImageQuality(img.width, img.height, float(grey.mean()), float(grey.std()), float(lap.var()),
                     n_obj, fg, spread)
    if min(img.size) < MIN_SIDE:
        q.warnings.append(f"Low resolution ({img.width}x{img.height}); training images were 512x512.")
    if q.brightness < DARK_BELOW:
        q.warnings.append("Image is darker than any training image.")
    elif q.brightness > BRIGHT_ABOVE:
        q.warnings.append("Image is brighter than any training image (overexposed).")
    if q.contrast < LOW_CONTRAST_BELOW:
        q.warnings.append("Very low contrast; the kernel may not be visible.")
    if q.sharpness < BLURRY_BELOW:
        q.warnings.append("Image looks blurry.")
    if n_obj > 1:
        q.scene_ok = False
        q.warnings.append(f"About {n_obj} separate objects found. The model classifies ONE kernel per image; "
                          "it cannot detect or count grains. Photograph one kernel at a time.")
    elif n_obj == 0:
        q.scene_ok = False
        q.warnings.append("No distinct object found against the background.")
    elif spread > MAX_BORDER_SPREAD or fg > MAX_FOREGROUND:
        q.scene_ok = False
        q.warnings.append("This does not look like a single kernel on a plain background "
                          "(the setting used in training). The result may be meaningless.")
    return q


def _target_layer(model, arch):
    if arch == "resnet18":
        return model.layer4
    return model.features[-1]  # efficientnet_b0, mobilenet_v3_small


class KernelClassifier:
    def __init__(self, ckpt_path, device=None, min_confidence=DEFAULT_MIN_CONFIDENCE):
        if device is None:
            device = "cuda" if torch.cuda.is_available() and torch.cuda.device_count() > 0 else "cpu"
        self.device = torch.device(device)
        self.model, self.ckpt = load_checkpoint(ckpt_path, self.device)
        self.classes: List[str] = self.ckpt["classes"]
        self.arch: str = self.ckpt["arch"]
        self.img_size: int = self.ckpt["img_size"]
        self.transform = build_transforms(self.img_size, train=False)
        self.min_confidence = min_confidence
        self.ckpt_path = str(ckpt_path)

    @staticmethod
    def load_image(src) -> Image.Image:
        if isinstance(src, (bytes, bytearray)):
            src = io.BytesIO(src)
        img = Image.open(src)
        img = ImageOps.exif_transpose(img)  # phone photos carry rotation in EXIF
        return img.convert("RGB")

    def predict(self, img: Image.Image, explain: bool = False) -> Prediction:
        quality = assess_quality(img)
        x = self.transform(img).unsqueeze(0).to(self.device)
        heatmap = None
        if explain:
            logits, heatmap = self._gradcam(x)
        else:
            with torch.no_grad():
                logits = self.model(x)
        probs = torch.softmax(logits.float(), 1)[0].cpu().numpy()
        k = int(probs.argmax())
        conf = float(probs[k])
        return Prediction(self.classes[k], conf, {c: float(p) for c, p in zip(self.classes, probs)},
                          conf < self.min_confidence or not quality.scene_ok, quality, heatmap)

    def _gradcam(self, x):
        """Grad-CAM for the top class: shows which pixels drove the decision."""
        layer = _target_layer(self.model, self.arch)
        store = {}
        h1 = layer.register_forward_hook(lambda m, i, o: store.__setitem__("act", o))
        h2 = layer.register_full_backward_hook(lambda m, gi, go: store.__setitem__("grad", go[0]))
        try:
            with torch.enable_grad():
                x = x.clone().requires_grad_(True)
                logits = self.model(x)
                self.model.zero_grad(set_to_none=True)
                logits[0, logits[0].argmax()].backward()
            act, grad = store["act"][0], store["grad"][0]
            cam = torch.relu((grad.mean((1, 2), keepdim=True) * act).sum(0))
            cam = torch.nn.functional.interpolate(cam[None, None], size=x.shape[-2:], mode="bilinear",
                                                  align_corners=False)[0, 0]
            cam = (cam - cam.min()) / (cam.max() - cam.min() + 1e-8)
            return logits.detach(), cam.detach().cpu().numpy()
        finally:
            h1.remove()
            h2.remove()


def overlay_heatmap(img: Image.Image, heatmap: np.ndarray, alpha: float = 0.45) -> Image.Image:
    import matplotlib
    base = img.resize((heatmap.shape[1], heatmap.shape[0]))
    colour = (matplotlib.colormaps["jet"](heatmap)[..., :3] * 255).astype(np.uint8)
    return Image.blend(base, Image.fromarray(colour), alpha)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ckpt", required=True)
    ap.add_argument("images", nargs="+")
    args = ap.parse_args()
    clf = KernelClassifier(args.ckpt)
    for p in args.images:
        r = clf.predict(clf.load_image(p))
        tag = " (uncertain)" if r.uncertain else ""
        probs = ", ".join(f"{c} {v:.2f}" for c, v in r.probabilities.items())
        print(f"{Path(p).name}: {r.label} {r.confidence:.3f}{tag} | {probs}"
              + (f" | warnings: {r.quality.warnings}" if r.quality.warnings else ""))


if __name__ == "__main__":
    main()
