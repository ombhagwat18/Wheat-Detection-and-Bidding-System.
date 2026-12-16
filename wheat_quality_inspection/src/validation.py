"""Software validation of the deployed wheat kernel classifier.

Writes everything to reports/validation/. Never writes to models/ or the dataset.

    python src/validation.py all            # every step below
    python src/validation.py load|evaluate|robustness|ood|speed

Notes
- "evaluate" and "robustness" use the held-out TEST split. They are reporting only.
  Nothing in the model or the app is tuned on these numbers. Fixes are decided
  on the train/valid splits.
- Real-world photographs are not available in this project. Every image here
  comes from WheatVision, from synthetic perturbations of it, or from
  non-wheat photos. These results do not show real-world reliability.
"""
import argparse
import hashlib
import io
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image, ImageEnhance, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "reports" / "validation"


def deployed_ckpt():
    return ROOT / json.loads((ROOT / "models" / "deployed.json").read_text())["checkpoint"]


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def batched_probs(clf, images, batch=64):
    import torch
    out = []
    with torch.no_grad():
        for i in range(0, len(images), batch):
            x = torch.stack([clf.transform(im) for im in images[i:i + batch]]).to(clf.device)
            with torch.autocast(clf.device.type, dtype=torch.float16, enabled=clf.device.type == "cuda"):
                out.append(torch.softmax(clf.model(x).float(), 1).cpu().numpy())
    return np.concatenate(out)


def summarise(y, probs, classes):
    from wheat_common import compute_metrics
    m = compute_metrics(y, probs.argmax(1), classes)
    return {"accuracy": m["accuracy"], "balanced_accuracy": m["balanced_accuracy"], "macro_f1": m["macro_f1"],
            **{f"recall_{c}": m["per_class"][c]["recall"] for c in classes},
            "mean_confidence": float(probs.max(1).mean())}


def test_frame():
    df = pd.read_csv(ROOT / "data" / "splits" / "split.csv")
    return df[df.new_split == "test"].reset_index(drop=True)


# --------------------------------------------------------------------------- load
def step_load():
    import torch
    from inference import KernelClassifier
    ck = deployed_ckpt()
    res = {"checkpoint": str(ck.relative_to(ROOT)), "md5": md5(ck), "size_mb": ck.stat().st_size / 2**20}
    for dev in ["cpu"] + (["cuda"] if torch.cuda.is_available() else []):
        t = time.perf_counter()
        clf = KernelClassifier(ck, device=dev)
        res[f"load_seconds_{dev}"] = time.perf_counter() - t
        res["arch"], res["classes"], res["img_size"] = clf.arch, clf.classes, clf.img_size
        res["epoch"] = clf.ckpt["epoch"]
        res["n_params"] = int(sum(p.numel() for p in clf.model.parameters()))
        res["eval_mode"] = not clf.model.training
    # Re-scoring the valid split must reproduce the metrics saved at training time.
    saved = clf.ckpt["valid_metrics"]["macro_f1"]
    df = pd.read_csv(ROOT / "data" / "splits" / "split.csv")
    va = df[df.new_split == "valid"]
    probs = batched_probs(clf, [Image.open(p).convert("RGB") for p in va.path])
    y = np.array([clf.classes.index(l) for l in va.label])
    res["valid_macro_f1_saved"] = saved
    res["valid_macro_f1_recomputed"] = summarise(y, probs, clf.classes)["macro_f1"]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "model_load.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


# --------------------------------------------------------------------------- evaluate
def ece(conf, correct, bins=10):
    edges = np.linspace(0, 1, bins + 1)
    rows, total = [], 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi)
        if m.any():
            gap = abs(correct[m].mean() - conf[m].mean())
            total += m.mean() * gap
            rows.append({"bin": f"{lo:.1f}-{hi:.1f}", "n": int(m.sum()), "mean_conf": float(conf[m].mean()),
                         "accuracy": float(correct[m].mean())})
    return float(total), rows


def border_colour(img):
    a = np.asarray(img.convert("RGB").resize((128, 128)), dtype=np.float32)
    edge = np.concatenate([a[:6].reshape(-1, 3), a[-6:].reshape(-1, 3), a[:, :6].reshape(-1, 3), a[:, -6:].reshape(-1, 3)])
    return np.median(edge, 0)


def step_evaluate():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from inference import KernelClassifier, assess_quality
    from wheat_common import compute_metrics, group_bootstrap_ci

    clf = KernelClassifier(deployed_ckpt())
    df = test_frame()
    imgs = [Image.open(p).convert("RGB") for p in df.path]
    probs = batched_probs(clf, imgs)
    y = np.array([clf.classes.index(l) for l in df.label])
    pred = probs.argmax(1)
    conf = probs.max(1)
    correct = pred == y
    m = compute_metrics(y, pred, clf.classes)
    m["ci"] = group_bootstrap_ci(y, pred, df.group.values, clf.classes)
    m["ece"], rel = ece(conf, correct)

    # Accuracy and coverage at different confidence thresholds.
    thr = [{"threshold": t, "coverage": float((conf >= t).mean()),
            "accuracy_on_covered": float(correct[conf >= t].mean()) if (conf >= t).any() else None,
            "n_errors_passing": int((~correct & (conf >= t)).sum())} for t in (0.4, 0.5, 0.6, 0.7, 0.8, 0.9)]

    q = [assess_quality(im) for im in imgs]
    bc = np.array([border_colour(im) for im in imgs])
    rows = pd.DataFrame({
        "path": df.path, "file": [Path(p).name for p in df.path], "true": df.label, "sublabel": df.sublabel,
        "pred": [clf.classes[i] for i in pred], "confidence": conf, "correct": correct, "group": df.group,
        "capture_date": df.group.str.slice(0, 10), "brightness": [x.brightness for x in q],
        "contrast": [x.contrast for x in q], "sharpness": [x.sharpness for x in q],
        "bg_r": bc[:, 0], "bg_g": bc[:, 1], "bg_b": bc[:, 2],
        **{f"p_{c}": probs[:, i] for i, c in enumerate(clf.classes)}})
    # Background: grey (low saturation) vs. tinted, from border pixels.
    sat = (bc.max(1) - bc.min(1)) / np.maximum(bc.max(1), 1)
    rows["background"] = np.where(sat < 0.08, "grey/white", "tinted (beige/other)")
    OUT.mkdir(parents=True, exist_ok=True)
    rows.to_csv(OUT / "test_predictions.csv", index=False)
    err = rows[~rows.correct].sort_values("confidence", ascending=False)
    err.to_csv(OUT / "test_errors.csv", index=False)

    by = lambda col: rows.groupby(col).agg(n=("correct", "size"), accuracy=("correct", "mean")).round(4)
    breakdown = {"by_sublabel": by("sublabel").to_dict(orient="index"),
                 "by_capture_date": by("capture_date").to_dict(orient="index"),
                 "by_background": by("background").to_dict(orient="index"),
                 "errors_per_group": err.group.value_counts().head(10).to_dict(),
                 "n_groups_with_errors": int(err.group.nunique()),
                 "error_vs_correct_quality": rows.groupby("correct")[["brightness", "contrast", "sharpness"]].median().round(1).to_dict(orient="index")}
    report = {"metrics": m, "reliability": rel, "thresholds": thr, "breakdown": breakdown,
              "n_images": int(len(df)), "n_errors": int((~correct).sum()),
              "error_pairs": err.groupby(["true", "pred"]).size().sort_values(ascending=False).to_dict()}
    report["error_pairs"] = {f"{a} -> {b}": int(v) for (a, b), v in report["error_pairs"].items()}
    (OUT / "test_evaluation.json").write_text(json.dumps(report, indent=2, default=float))

    # Reliability diagram.
    fig, ax = plt.subplots(figsize=(4.5, 4.5))
    ax.plot([0, 1], [0, 1], "--", color="grey")
    ax.plot([r["mean_conf"] for r in rel], [r["accuracy"] for r in rel], "o-")
    ax.set_xlabel("mean confidence")
    ax.set_ylabel("accuracy")
    ax.set_title(f"Test reliability (ECE {m['ece']:.3f})")
    fig.tight_layout()
    fig.savefig(OUT / "reliability_test.png", dpi=120)
    plt.close(fig)

    # Grid of every misclassified test image, most confident first.
    n = len(err)
    cols = 8
    rws = int(np.ceil(n / cols))
    fig, axes = plt.subplots(rws, cols, figsize=(cols * 2.1, rws * 2.4))
    for ax in np.ravel(axes):
        ax.axis("off")
    for ax, (_, r) in zip(np.ravel(axes), err.iterrows()):
        ax.imshow(Image.open(r.path).convert("RGB").resize((200, 200)))
        ax.set_title(f"T:{r.sublabel}\nP:{r.pred} {r.confidence:.2f}", fontsize=7)
    fig.tight_layout()
    fig.savefig(OUT / "test_errors_grid.png", dpi=90)
    plt.close(fig)

    print(f"acc {m['accuracy']:.4f} bal {m['balanced_accuracy']:.4f} macroF1 {m['macro_f1']:.4f} ECE {m['ece']:.4f}")
    print("CI", m["ci"])
    print(pd.DataFrame(thr).to_string(index=False))
    print(json.dumps(breakdown, indent=1, default=float))
    print(report["error_pairs"])


# --------------------------------------------------------------------------- robustness
def _pad_canvas(img, ratio_w, ratio_h, scale=1.0):
    """Place the kernel photo on a larger canvas filled with its own border colour."""
    c = tuple(int(v) for v in border_colour(img))
    w, h = img.size
    W = int(round(max(w / scale, h / scale * ratio_w / ratio_h)))
    H = int(round(W * ratio_h / ratio_w))
    canvas = Image.new("RGB", (W, H), c)
    canvas.paste(img, ((W - w) // 2, (H - h) // 2))
    return canvas


def _warm(img, k):
    a = np.asarray(img, dtype=np.float32)
    a = a * np.array([1 + k, 1.0, 1 - k], dtype=np.float32)
    return Image.fromarray(a.clip(0, 255).astype(np.uint8))


def _noise(img, sigma, rng):
    a = np.asarray(img, dtype=np.float32) + rng.normal(0, sigma, (img.height, img.width, 3))
    return Image.fromarray(a.clip(0, 255).astype(np.uint8))


def _jpeg(img, q):
    b = io.BytesIO()
    img.save(b, "JPEG", quality=q)
    return Image.open(io.BytesIO(b.getvalue())).convert("RGB")


def conditions():
    rng = np.random.default_rng(0)
    return {
        "original 512x512": lambda im: im,
        "size: down to 64px": lambda im: im.resize((64, 64), Image.BILINEAR),
        "size: down to 128px": lambda im: im.resize((128, 128), Image.BILINEAR),
        "size: down to 256px": lambda im: im.resize((256, 256), Image.BILINEAR),
        "size: up to 1024px": lambda im: im.resize((1024, 1024), Image.BICUBIC),
        "size: up to 2048px": lambda im: im.resize((2048, 2048), Image.BICUBIC),
        "framing: 4:3 landscape canvas": lambda im: _pad_canvas(im, 4, 3),
        "framing: 16:9 landscape canvas": lambda im: _pad_canvas(im, 16, 9),
        "framing: kernel at 50% scale": lambda im: _pad_canvas(im, 1, 1, 0.5),
        "light: brightness x0.5": lambda im: ImageEnhance.Brightness(im).enhance(0.5),
        "light: brightness x0.7": lambda im: ImageEnhance.Brightness(im).enhance(0.7),
        "light: brightness x1.3": lambda im: ImageEnhance.Brightness(im).enhance(1.3),
        "light: brightness x1.6": lambda im: ImageEnhance.Brightness(im).enhance(1.6),
        "light: contrast x0.6": lambda im: ImageEnhance.Contrast(im).enhance(0.6),
        "light: contrast x1.4": lambda im: ImageEnhance.Contrast(im).enhance(1.4),
        "colour: warm white balance": lambda im: _warm(im, 0.12),
        "colour: cool white balance": lambda im: _warm(im, -0.12),
        "colour: saturation x0.5": lambda im: ImageEnhance.Color(im).enhance(0.5),
        "blur: gaussian r=2": lambda im: im.filter(ImageFilter.GaussianBlur(2)),
        "blur: gaussian r=4": lambda im: im.filter(ImageFilter.GaussianBlur(4)),
        "noise: sigma 10": lambda im: _noise(im, 10, rng),
        "noise: sigma 25": lambda im: _noise(im, 25, rng),
        "jpeg: quality 20": lambda im: _jpeg(im, 20),
        "rotate: 90 deg": lambda im: im.rotate(90, expand=True),
        "rotate: 180 deg": lambda im: im.rotate(180),
    }


def step_robustness():
    from inference import KernelClassifier
    clf = KernelClassifier(deployed_ckpt())
    df = test_frame()
    y = np.array([clf.classes.index(l) for l in df.label])
    base = [Image.open(p).convert("RGB") for p in df.path]
    rows, base_pred = [], None
    for name, fn in conditions().items():
        t = time.perf_counter()
        probs = batched_probs(clf, [fn(im) for im in base])
        if base_pred is None:
            base_pred = probs.argmax(1)
        s = summarise(y, probs, clf.classes)
        s.update(condition=name, prediction_changed_vs_original=float((probs.argmax(1) != base_pred).mean()),
                 seconds=time.perf_counter() - t)
        rows.append(s)
        print(f"{name:34s} acc {s['accuracy']:.3f} macroF1 {s['macro_f1']:.3f} changed {s['prediction_changed_vs_original']:.3f}", flush=True)
    out = pd.DataFrame(rows)
    out = out[["condition"] + [c for c in out.columns if c != "condition"]]
    out.to_csv(OUT / "robustness_test.csv", index=False)


# --------------------------------------------------------------------------- out-of-distribution
def step_ood():
    from inference import KernelClassifier, assess_quality
    clf = KernelClassifier(deployed_ckpt())
    ds_root = Path(pd.read_csv(ROOT / "data" / "splits" / "split.csv").path.iloc[0]).parents[4]
    items = []
    for folder in ("objects", "unknown"):  # excluded from training: not in any class
        for p in sorted(ds_root.glob(f"*/images/{folder}/*.jpg")):
            items.append((f"dataset '{folder}' folder (excluded)", p.name, Image.open(p).convert("RGB")))
    wall = sorted(Path(os.environ.get("WINDIR", "C:/Windows"), "Web").rglob("*.jpg"))[:30]
    for p in wall:  # real photographs that are not wheat
        items.append(("non-wheat photo (Windows wallpaper)", p.name, Image.open(p).convert("RGB")))
    rng = np.random.default_rng(1)
    for c in [(128, 128, 128), (240, 235, 220), (20, 20, 20)]:
        items.append(("synthetic: blank background", str(c), Image.new("RGB", (512, 512), c)))
    for i in range(3):
        items.append(("synthetic: random noise", f"noise{i}", Image.fromarray(rng.integers(0, 255, (512, 512, 3), dtype=np.uint8))))
    df = test_frame()
    for k, n in ((2, 6), (3, 6)):  # k x k mosaics of different test kernels
        for i in range(n):
            ps = rng.choice(df.path.values, k * k, replace=False)
            W = Image.new("RGB", (512 * k, 512 * k))
            for j, p in enumerate(ps):
                W.paste(Image.open(p).convert("RGB"), ((j % k) * 512, (j // k) * 512))
            items.append((f"multi-kernel mosaic {k}x{k}", f"mosaic{k}_{i}", W))

    probs = batched_probs(clf, [im for _, _, im in items])
    rows = []
    for (kind, name, im), p in zip(items, probs):
        q = assess_quality(im)
        rows.append({"kind": kind, "name": name, "pred": clf.classes[int(p.argmax())], "confidence": float(p.max()),
                     "passes_0.60_threshold": bool(p.max() >= 0.60), "quality_warnings": "; ".join(q.warnings)})
    out = pd.DataFrame(rows)
    out.to_csv(OUT / "ood_predictions.csv", index=False)
    agg = out.groupby("kind").agg(n=("pred", "size"), confident=("passes_0.60_threshold", "sum"),
                                  median_conf=("confidence", "median"),
                                  any_warning=("quality_warnings", lambda s: int((s != "").sum())),
                                  predictions=("pred", lambda s: dict(s.value_counts())))
    print(agg.to_string())


# --------------------------------------------------------------------------- speed / memory
def step_speed(device):
    import psutil
    import torch
    from inference import KernelClassifier
    proc = psutil.Process()
    rss0 = proc.memory_info().rss
    t = time.perf_counter()
    clf = KernelClassifier(deployed_ckpt(), device=device)
    load = time.perf_counter() - t
    rss_model = proc.memory_info().rss
    df = test_frame()
    img512 = Image.open(df.path.iloc[0]).convert("RGB")
    phone = img512.resize((4000, 3000), Image.BICUBIC)  # 12 MP, like a phone photo
    sync = (lambda: torch.cuda.synchronize()) if clf.device.type == "cuda" else (lambda: None)

    def timeit(fn, n):
        for _ in range(3):
            fn()
        sync()
        ts = []
        for _ in range(n):
            t0 = time.perf_counter()
            fn()
            sync()
            ts.append(time.perf_counter() - t0)
        return {"median_ms": 1000 * float(np.median(ts)), "p95_ms": 1000 * float(np.percentile(ts, 95))}

    if clf.device.type == "cuda":
        torch.cuda.reset_peak_memory_stats()
    res = {"device": str(clf.device), "torch_threads": torch.get_num_threads(), "model_load_s": load,
           "predict_512": timeit(lambda: clf.predict(img512), 50),
           "predict_512_gradcam": timeit(lambda: clf.predict(img512, explain=True), 30),
           "predict_12mp_phone_photo": timeit(lambda: clf.predict(phone), 10)}
    # Includes the decode step, as in the app: bytes -> PIL -> predict.
    b = io.BytesIO()
    phone.save(b, "JPEG", quality=90)
    raw = b.getvalue()
    res["decode_and_predict_12mp_jpeg"] = timeit(lambda: clf.predict(clf.load_image(raw)), 10)
    imgs = [Image.open(p).convert("RGB") for p in df.path[:256]]
    t = time.perf_counter()
    batched_probs(clf, imgs, batch=32)
    sync()
    res["batch32_throughput_img_per_s"] = len(imgs) / (time.perf_counter() - t)
    res["rss_mb_before_load"] = rss0 / 2**20
    res["rss_mb_after_load"] = rss_model / 2**20
    res["rss_mb_after_tests"] = proc.memory_info().rss / 2**20
    res["peak_rss_mb"] = getattr(proc.memory_info(), "peak_wset", proc.memory_info().rss) / 2**20
    if clf.device.type == "cuda":
        res["gpu_peak_allocated_mb"] = torch.cuda.max_memory_allocated() / 2**20
        res["gpu_name"] = torch.cuda.get_device_name(0)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"speed_{clf.device.type}.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["all", "load", "evaluate", "robustness", "ood", "speed"])
    ap.add_argument("--device", default=None, help="speed step: cpu or cuda")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    steps = ["load", "evaluate", "robustness", "ood"] if a.step == "all" else [a.step]
    for s in steps:
        print(f"===== {s}", flush=True)
        if s == "speed":
            step_speed(a.device)
        else:
            globals()[f"step_{s}"]()


if __name__ == "__main__":
    main()
