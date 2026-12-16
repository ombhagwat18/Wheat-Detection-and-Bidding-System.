"""PHASE 9: end-to-end checks for inference, history storage and the Streamlit app.

Run from the project root:  python -m pytest tests -q   (or: python tests/test_system.py)
Needs a trained checkpoint (models/*/best.pt) and the dataset referenced by data/splits/split.csv.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd  # noqa: E402
from PIL import Image  # noqa: E402

from history_db import InspectionDB  # noqa: E402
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


def test_history_db_roundtrip_and_injection_safety():
    db = InspectionDB(Path(tempfile.mkdtemp()) / "h.db")
    i = db.add("a'); DROP TABLE inspections;--.jpg", "healthy", 0.9, False, {"healthy": 0.9}, [], "m", "b")
    assert db.fetch().file_name.iloc[0].startswith("a');")
    assert len(db.fetch(label="damaged")) == 0
    assert db.delete([i]) == 1 and db.fetch().empty


def _apptest():
    from streamlit.testing.v1 import AppTest
    return AppTest.from_file(str(ROOT / "app" / "app.py"), default_timeout=180)


def test_app_defaults_to_deployed_model():
    """Regression: on Windows the deployed.json path (forward slashes) did not match the
    selector entries (backslashes), so the app silently fell back to the first run folder."""
    os.environ.pop("WHEAT_MODEL", None)
    os.environ["WHEAT_DB"] = str(Path(tempfile.mkdtemp()) / "h.db")
    deployed = json.loads((ROOT / "models" / "deployed.json").read_text())["checkpoint"]
    at = _apptest()
    at.run()
    assert not at.exception
    assert at.sidebar.selectbox[0].value == deployed
    assert not any(o.startswith("models/_") for o in at.sidebar.selectbox[0].options)


class _Upload:
    """Stands in for streamlit's UploadedFile (AppTest cannot drive st.file_uploader)."""
    def __init__(self, path):
        self.name, self._b = Path(path).name, Path(path).read_bytes()

    def getvalue(self):
        return self._b


def test_upload_inspect_history_csv_workflow(monkeypatch=None):
    import io
    import streamlit
    db_path = Path(tempfile.mkdtemp()) / "h.db"
    os.environ["WHEAT_DB"] = str(db_path)
    os.environ.pop("WHEAT_MODEL", None)
    paths = _sample_images(4)
    junk = Path(tempfile.mkdtemp()) / "not_an_image.jpg"
    junk.write_bytes(b"this is not a jpeg")
    fakes = [_Upload(p) for p in paths] + [_Upload(junk)]
    orig = streamlit.file_uploader
    streamlit.file_uploader = lambda *a, **k: fakes
    try:
        at = _apptest()
        at.run()
        at.sidebar.radio[0].set_value("Image Inspection").run()
        at.button[0].click().run()
        assert not at.exception, at.exception
        verdicts = [e.value for e in list(at.success) + list(at.warning) if "Prediction:" in e.value or "Uncertain:" in e.value]
        assert len(verdicts) == len(paths), verdicts
        assert any("could not read image" in w.value for w in at.warning)
    finally:
        streamlit.file_uploader = orig
    hist = InspectionDB(db_path).fetch()
    assert len(hist) == len(paths) and set(hist.file_name) == {Path(p).name for p in paths}
    deployed = json.loads((ROOT / "models" / "deployed.json").read_text())["checkpoint"]
    assert hist.model.str.endswith(deployed).all()
    for row in hist.itertuples():
        probs = json.loads(row.probabilities)
        assert abs(sum(probs.values()) - 1) < 1e-4 and abs(max(probs.values()) - row.confidence) < 1e-6
    csv = pd.read_csv(io.StringIO(hist.to_csv(index=False)))  # what the Export CSV button serves
    assert list(csv.columns) == list(hist.columns) and len(csv) == len(paths)
    at = _apptest()
    at.run()
    at.sidebar.radio[0].set_value("Inspection History").run()
    assert not at.exception
    assert f"{len(paths)} records" in [c.value for c in at.caption]


def test_history_date_filters():
    import datetime as dt
    db = InspectionDB(Path(tempfile.mkdtemp()) / "h.db")
    db.add("x.jpg", "healthy", 0.9, False, {"healthy": 0.9}, [], "m")
    today = dt.date.today().isoformat()
    assert len(db.fetch(since=today, until=f"{today}T23:59:59")) == 1
    assert len(db.fetch(until="2000-01-01T23:59:59")) == 0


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


def test_streamlit_pages_render():
    os.environ["WHEAT_DB"] = str(Path(tempfile.mkdtemp()) / "h.db")
    os.environ["WHEAT_MODEL"] = str(_ckpt().relative_to(ROOT))
    for page in ("Dashboard", "Image Inspection", "Quality Analysis", "Inspection History", "Model Information"):
        at = _apptest()
        at.run()
        at.sidebar.radio[0].set_value(page).run()
        assert not at.exception, f"{page}: {at.exception}"
        assert at.title[0].value == "SMART WHEAT QUALITY INSPECTION SYSTEM"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("PASS", name)
