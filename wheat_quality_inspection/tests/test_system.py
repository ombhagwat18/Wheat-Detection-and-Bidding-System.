"""End-to-end checks for the data split and the kernel classifier (src/inference.py).

Run from the project root:  python -m pytest tests -q   (or: python tests/test_system.py)
Needs a trained checkpoint (models/*/best.pt) and the dataset referenced by data/splits/split.csv.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd  # noqa: E402
from PIL import Image  # noqa: E402

from inference import KernelClassifier  # noqa: E402


def _ckpt():
    cks = [ROOT / json.loads((ROOT / "models" / "deployed.json").read_text())["checkpoint"]] if (ROOT / "models" / "deployed.json").is_file() else sorted((ROOT / "models").glob("*/best.pt"))
    assert cks, "no trained checkpoint found"
    return cks[0]


def _sample_images(n=2):
    df = pd.read_csv(ROOT / "data" / "splits" / "split.csv")
    return df[df.new_split == "valid"].groupby("label").head(1).path.tolist()[:n]


def test_split_has_no_leakage():
    df = pd.read_csv(ROOT / "data" / "splits" / "split.csv")
    for key in ("group", "source_id", "md5"):
        assert (df.groupby(key).new_split.nunique() == 1).all(), f"{key} crosses splits"
    assert set(df.new_split) == {"train", "valid", "test"}


def test_inference_outputs_valid_probabilities():
    clf = KernelClassifier(_ckpt())
    for p in _sample_images(4):
        r = clf.predict(clf.load_image(p), explain=True)
        assert r.label in clf.classes
        assert abs(sum(r.probabilities.values()) - 1) < 1e-4
        assert 0 <= r.confidence <= 1
        assert r.heatmap.shape == (clf.img_size, clf.img_size)


def test_inference_accepts_odd_inputs():
    clf = KernelClassifier(_ckpt())
    for img in (Image.new("L", (300, 200), 128), Image.new("RGBA", (1024, 768), (200, 180, 120, 255)),
                Image.new("RGB", (40, 40), (3, 3, 3))):
        r = clf.predict(img.convert("RGB"))
        assert r.label in clf.classes
    assert clf.predict(Image.new("RGB", (40, 40), (3, 3, 3))).quality.warnings


def test_scene_check_flags_multi_kernel_photos():
    from inference import assess_quality
    paths = _sample_images(4)
    for p in paths:
        assert assess_quality(Image.open(p).convert("RGB")).scene_ok, p
    w = Image.new("RGB", (1024, 1024))
    for j, p in enumerate(paths):
        w.paste(Image.open(p).convert("RGB").resize((512, 512)), ((j % 2) * 512, (j // 2) * 512))
    q = assess_quality(w)
    assert not q.scene_ok and q.n_objects > 1


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("PASS", name)
