"""PHASE 7: SMART WHEAT QUALITY INSPECTION SYSTEM (Streamlit UI).

Run from the project root:
    streamlit run app/app.py
"""
import json
import os
import sys
import uuid
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from history_db import InspectionDB  # noqa: E402
from inference import DEFAULT_MIN_CONFIDENCE, KernelClassifier, overlay_heatmap  # noqa: E402

DB_PATH = Path(os.environ.get("WHEAT_DB", ROOT / "data" / "inspections.db"))  # WHEAT_DB lets tests use a temp DB
DEPLOYED = ROOT / "models" / "deployed.json"
MAX_UPLOADS = 50

CLASS_INFO = {
    "healthy": "Kernel resembles the dataset's 'healthy' folder.",
    "damaged": "Visible surface damage. Merges the dataset folders damage, insectdamage, "
               "staindamage and shriveledseed.",
    "healthy-70-60": "Resembles the dataset's 'healthy-70-60' folder: a percentage-based selection "
                     "whose exact definition is not documented by the dataset.",
    "healthy-50-40": "Resembles the dataset's 'healthy-50-40' folder: a percentage-based selection "
                     "whose exact definition is not documented by the dataset.",
}
LIMITS = (
    "This tool classifies the **visible surface of one wheat kernel per image** from an RGB photo. "
    "It does **not** measure moisture, protein, gluten, chemical contamination, mycotoxins or internal "
    "quality, and it does **not** assign an official grade (A/B/C). It does not detect or count multiple "
    "grains in one photo. Results are decision support, not certification."
)

st.set_page_config(page_title="Smart Wheat Quality Inspection", page_icon="🌾", layout="wide")


# ---------- model / storage ----------
def available_checkpoints():
    # POSIX-style paths so they compare equal to models/deployed.json on every OS.
    # Run folders starting with "_" (e.g. the superseded _buggy_eval_ run) are archived, not offered.
    return sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "models").glob("*/best.pt")
                  if not p.parent.name.startswith("_"))


def default_checkpoint():
    env = os.environ.get("WHEAT_MODEL")
    if env:
        return Path(env).as_posix()
    if DEPLOYED.is_file():
        return Path(json.loads(DEPLOYED.read_text())["checkpoint"]).as_posix()
    ck = available_checkpoints()
    return ck[0] if ck else None


@st.cache_resource(show_spinner="Loading model...")
def get_classifier(ckpt_rel: str):
    return KernelClassifier(ROOT / ckpt_rel)


@st.cache_resource
def get_db(path: str):
    return InspectionDB(path)


def load_metrics(ckpt_rel: str, split: str):
    p = (ROOT / ckpt_rel).parent / f"eval_{split}" / "metrics.json"
    return json.loads(p.read_text()) if p.is_file() else None


# ---------- sidebar ----------
st.sidebar.title("🌾 Wheat Inspection")
page = st.sidebar.radio("Navigate", ["Dashboard", "Image Inspection", "Quality Analysis",
                                     "Inspection History", "Model Information"])
ckpts = available_checkpoints()
if not ckpts:
    st.title("SMART WHEAT QUALITY INSPECTION SYSTEM")
    st.error("No trained model found in `models/*/best.pt`. Train one with `python src/train.py`.")
    st.stop()
default = default_checkpoint()
ckpt = st.sidebar.selectbox("Model checkpoint", ckpts, index=ckpts.index(default) if default in ckpts else 0)
min_conf = st.sidebar.slider("Uncertainty threshold", 0.30, 0.95, DEFAULT_MIN_CONFIDENCE, 0.05,
                             help="Predictions whose top probability is below this are flagged as uncertain. "
                                  "This is an operating setting, not a validated quality threshold.")
clf = get_classifier(ckpt)
clf.min_confidence = min_conf
db = get_db(str(DB_PATH))
st.sidebar.caption(f"Device: {clf.device} · {clf.arch} @ {clf.img_size}px")

st.title("SMART WHEAT QUALITY INSPECTION SYSTEM")


def run_inspection(files, explain, batch_id, save):
    results = []
    for f in files:
        try:
            img = clf.load_image(f.getvalue())
        except Exception as e:  # unreadable / not an image
            st.warning(f"{f.name}: could not read image ({e})")
            continue
        r = clf.predict(img, explain=explain)
        if save:
            db.add(f.name, r.label, r.confidence, r.uncertain, r.probabilities, r.quality.warnings,
                   model=f"{clf.arch}:{ckpt}", batch_id=batch_id)
        results.append((f.name, img, r))
    return results


def uploader(key):
    files = st.file_uploader("Upload wheat kernel images (one kernel per image)",
                             type=["jpg", "jpeg", "png", "bmp", "webp"], accept_multiple_files=True, key=key)
    if files and len(files) > MAX_UPLOADS:
        st.warning(f"Only the first {MAX_UPLOADS} images are processed.")
        files = files[:MAX_UPLOADS]
    return files


# ---------- pages ----------
if page == "Dashboard":
    hist = db.fetch()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Images inspected", len(hist))
    c2.metric("Inspection batches", hist.batch_id.nunique() if len(hist) else 0)
    c3.metric("Flagged uncertain", int(hist.uncertain.sum()) if len(hist) else 0)
    val = load_metrics(ckpt, "valid")
    c4.metric("Model valid macro-F1", f"{val['macro_f1']:.3f}" if val else "not evaluated")
    if len(hist):
        st.subheader("Predicted class share (all inspections)")
        st.bar_chart(hist.predicted_label.value_counts())
        st.caption("Counts are images inspected, not physical grain counts.")
        st.subheader("Recent inspections")
        st.dataframe(hist.head(10)[["timestamp", "file_name", "predicted_label", "confidence", "uncertain"]],
                     use_container_width=True, hide_index=True)
    else:
        st.info("No inspections yet. Go to **Image Inspection** to analyse images.")
    st.warning(LIMITS)

elif page == "Image Inspection":
    st.header("Image Inspection")
    st.caption("Best results: one kernel, plain background, even lighting, similar to the training photos.")
    files = uploader("inspect")
    explain = st.checkbox("Show Grad-CAM heatmap (where the model looked)", value=True)
    save = st.checkbox("Save results to inspection history", value=True)
    if files and st.button("Inspect", type="primary"):
        batch = uuid.uuid4().hex[:8]
        for name, img, r in run_inspection(files, explain, batch, save):
            with st.container(border=True):
                a, b, c = st.columns([1, 1, 1.3])
                a.image(img, caption=name, use_container_width=True)
                if r.heatmap is not None:
                    b.image(overlay_heatmap(img, r.heatmap), caption="Grad-CAM", use_container_width=True)
                verdict = f"**{r.label}** ({r.confidence:.1%})"
                (c.warning if r.uncertain else c.success)(
                    ("Uncertain: " if r.uncertain else "Prediction: ") + verdict)
                c.caption(CLASS_INFO.get(r.label, ""))
                c.bar_chart(pd.Series(r.probabilities, name="probability"))
                for w in r.quality.warnings:
                    (c.warning if r.quality.scene_ok else c.error)(f"Image check: {w}")
        if save:
            st.success(f"Saved to history as batch `{batch}`.")

elif page == "Quality Analysis":
    st.header("Quality Analysis (sample batch)")
    st.markdown("Upload several kernel photos from one sample to see the share of each predicted class. "
                "The share is computed over **images**, so it only reflects the physical sample if each "
                "photo shows a different kernel.")
    files = uploader("batch")
    save = st.checkbox("Save results to inspection history", value=False)
    if files and st.button("Analyse batch", type="primary"):
        res = run_inspection(files, False, uuid.uuid4().hex[:8], save)
        if res:
            df = pd.DataFrame([{"file": n, "prediction": r.label, "confidence": r.confidence,
                                "uncertain": r.uncertain, "quality_warnings": "; ".join(r.quality.warnings)}
                               for n, _, r in res])
            confident = df[~df.uncertain]
            a, b, c = st.columns(3)
            a.metric("Images analysed", len(df))
            b.metric("Confident predictions", len(confident))
            c.metric("Uncertain (excluded from share)", int(df.uncertain.sum()))
            if len(confident):
                share = confident.prediction.value_counts(normalize=True).reindex(clf.classes, fill_value=0)
                st.bar_chart(share.rename("share of confident images"))
                st.dataframe((share * 100).round(1).rename("% of confident images"), use_container_width=True)
            st.dataframe(df, use_container_width=True, hide_index=True)
            st.download_button("Download batch CSV", df.to_csv(index=False).encode(), "batch_analysis.csv", "text/csv")
            st.info("No grade is assigned: official wheat grading uses physical and chemical measurements "
                    "and thresholds that this image model does not provide.")

elif page == "Inspection History":
    st.header("Inspection History")
    a, b, c = st.columns(3)
    label = a.selectbox("Predicted class", ["(all)"] + clf.classes)
    since = b.date_input("From", value=None)
    until = c.date_input("To", value=None)
    hist = db.fetch(label=None if label == "(all)" else label,
                    since=since.isoformat() if since else None,
                    until=f"{until.isoformat()}T23:59:59" if until else None)
    st.caption(f"{len(hist)} records")
    st.dataframe(hist, use_container_width=True, hide_index=True)
    st.download_button("Export CSV", hist.to_csv(index=False).encode(), "inspection_history.csv",
                       "text/csv", disabled=hist.empty)
    with st.expander("Delete records"):
        ids = st.multiselect("Record ids", hist.id.tolist() if len(hist) else [])
        if st.button("Delete selected", disabled=not ids):
            st.success(f"Deleted {db.delete(ids)} records.")
            st.rerun()

elif page == "Model Information":
    st.header("Model Information")
    ck = clf.ckpt
    st.markdown(f"- **Architecture:** {clf.arch}, ImageNet-pretrained, fine-tuned\n"
                f"- **Input size:** {clf.img_size}x{clf.img_size}\n"
                f"- **Classes:** {', '.join(clf.classes)}\n"
                f"- **Best epoch (by valid macro-F1):** {ck.get('epoch')}\n"
                f"- **Checkpoint:** `{ckpt}`\n- **Device:** {clf.device}")
    for split in ("valid", "test"):
        m = load_metrics(ckpt, split)
        st.subheader(f"{split.capitalize()} split results")
        if not m:
            st.info(f"No `{split}` evaluation saved for this checkpoint.")
            continue
        ci = m.get("ci", {})
        x, y, z = st.columns(3)
        x.metric("Accuracy", f"{m['accuracy']:.3f}", help=f"95% CI {ci.get('accuracy_95ci')}")
        y.metric("Balanced accuracy", f"{m['balanced_accuracy']:.3f}")
        z.metric("Macro-F1", f"{m['macro_f1']:.3f}", help=f"95% CI {ci.get('macro_f1_95ci')}")
        st.caption(f"{m['n_images']} images from {m['n_source_photos']} source photos. "
                   f"95% CIs from bootstrap over capture groups: accuracy {ci.get('accuracy_95ci')}, "
                   f"macro-F1 {ci.get('macro_f1_95ci')}.")
        st.dataframe(pd.DataFrame(m["per_class"]).T.round(3), use_container_width=True)
        cm_png = (ROOT / ckpt).parent / f"eval_{split}" / "confusion_matrix.png"
        if cm_png.is_file():
            st.image(str(cm_png), width=480)
    st.subheader("Dataset & label mapping")
    mp = ROOT / "data" / "splits" / "label_mapping.json"
    if mp.is_file():
        st.json(json.loads(mp.read_text()), expanded=False)
    st.markdown("Data: WheatVision (one kernel per photo, 512x512). The split was regrouped by capture "
                "time so that copies of one photo never appear in two splits.")
    st.warning(LIMITS)
