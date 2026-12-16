# Smart Wheat Quality Inspection System

Image-based wheat quality screening with a React + FastAPI + PostgreSQL platform:
- **Single kernel** photos: a fine-tuned CNN gives one quality class per photo (WheatVision dataset).
- **Multi-grain** tray photos: a YOLO detector boxes every kernel and counts normal, broken, sprouted, mouldy,
  pest-damaged, black-point, shrivelled kernels and impurities (GrainDet dataset, non-commercial licence).
- **Market**: daily APMC mandi prices from the Government of India Open Government Data API (data.gov.in /
  Agmarknet), with links to e-NAM and the FCI OMSS e-auction for actual selling and bidding.

The earlier Streamlit app was retired and moved to `_archive/streamlit/` (kept, not deleted).

> **Scope and limits.** The model classifies the *visible surface* of **one kernel per RGB photo**.
> It cannot determine moisture, protein, gluten, mycotoxins, chemical contamination or internal
> quality. It does **not** assign official grades (A/B/C), because no official grading thresholds are
> derived from image predictions. It does **not** detect or count multiple grains in one photo, because
> the dataset has one kernel per image (see [What would be needed for grain detection](#what-would-be-needed-for-grain-detection)).
> Use it as decision support only.

## Results (measured)

Final model: **MobileNetV3-Small, 320x320, ImageNet-pretrained**. It was chosen on the valid split only.
The test split was evaluated **once**, after the choice was fixed.

| split | images (source photos) | accuracy [95% CI] | balanced acc. | macro-F1 [95% CI] |
|---|---|---|---|---|
| valid | 663 (221) | 0.955 [0.926, 0.979] | 0.858 | 0.799 [0.646, 0.888] |
| **test** | 651 (217) | **0.926 [0.886, 0.962]** | 0.716 | **0.693 [0.568, 0.790]** |

Test results per class:

| class | precision | recall | F1 | test images (source photos) |
|---|---|---|---|---|
| healthy | 0.988 | 0.981 | 0.984 | 411 (137) |
| damaged | 0.927 | 0.899 | 0.913 | 198 (66) |
| healthy-70-60 | 0.425 | 0.708 | 0.531 | 24 (8) |
| healthy-50-40 | 0.455 | 0.278 | 0.345 | 18 (6) |

Test confusion matrix (rows = true; columns = healthy, damaged, 70-60, 50-40):
`[403 7 0 1] [5 178 13 2] [0 4 17 3] [0 3 10 5]`

How to read this:
- **Healthy vs. damaged** is reliable, with F1 of 0.98 and 0.91.
- **healthy-70-60 and healthy-50-40 are not reliable.** They are confused with each other and with
  damaged kernels. Each has only 6–8 independent test photos, so their scores have very wide uncertainty.
- The drop from valid to test macro-F1 (0.80 → 0.69) is mostly these two small classes.
- On test, predictions with confidence ≥ 0.60 were correct 95.8 % of the time (595 of 651 images).
  Predictions below 0.60 were correct only 58.9 % of the time. The app flags those as *uncertain*.
- CIs are 95 % bootstrap intervals that resample whole capture groups, not single images.
- Counts are photos (3 augmented copies per source photo), **not physical grain counts**.

### Model comparison (valid split, `models/model_selection_valid.csv`)

| variant | accuracy | macro-F1 [95% CI] | params | peak train VRAM |
|---|---|---|---|---|
| EfficientNet-B0 | 0.956 | 0.782 [0.644, 0.855] | 4.05 M | 2.9 GB |
| **MobileNetV3-Small** | 0.955 | **0.799** [0.644, 0.885] | **1.53 M** | 0.6 GB |
| ResNet18 | 0.961 | 0.793 [0.647, 0.889] | 11.19 M | 1.0 GB |
| best single + flip TTA | ≤ 0.961 | 0.750–0.782 | | |
| 3-model ensemble (+TTA) | 0.956–0.962 | 0.760–0.764 | | |

All three architectures fall within overlapping CIs. MobileNetV3-Small had the highest point estimate
and is the smallest and fastest. Test-time flipping and ensembling did not improve valid macro-F1, so
neither is used.

## Dataset findings and data preparation

The full report is in `reports/dataset_report/dataset_report.md`. In summary:

- 4,482 JPEG images at 512x512, **one kernel per image**, with YOLO-format segmentation polygons.
  The 12 numeric class ids have **no names** in the dataset (there is no `data.yaml`), so only the
  folder names are used as labels.
- Every source photo was exported 3 times by Roboflow (augmentations). **956 of 1,494 source
  photos had copies in more than one of the original splits**, so the original test split was not
  independent. It was discarded and the data re-split.
- **New split** (`src/prepare_splits.py` → `data/splits/split.csv`): 70/15/15, stratified, grouped
  by capture second. This keeps all copies of a photo, and burst shots taken in the same second, in
  one split. The script verifies that no group, source photo or identical file (MD5) appears in two
  splits. The original files are referenced by path and never copied, moved or modified.
- **Label mapping** (`data/splits/label_mapping.json`; the original folder is kept as `sublabel`):

| original folder | source photos | used as | reason |
|---|---|---|---|
| healthy | 951 | healthy | |
| damage | 443 | damaged | |
| insectdamage / staindamage / shriveledseed | 5 / 8 / 1 | damaged | defective kernels with too few photos to learn as separate classes |
| healthy-70-60 | 58 | healthy-70-60 | visually distinct; meaning: "percentage-based selection", exact definition not documented |
| healthy-50-40 | 25 | healthy-50-40 | same as above |
| objects | 1 | excluded | not a wheat kernel; 1 photo |
| unknown | 2 | excluded | unlabelled |

## Architecture

```mermaid
flowchart LR
    A[WheatVision images<br/>read-only] --> B[dataset_inspection.py<br/>inventory, leakage, duplicates]
    B --> C[prepare_splits.py<br/>label map + group-aware split]
    C --> D[train.py<br/>MobileNetV3 / EffNet / ResNet<br/>AMP, class-weighted loss]
    D --> E[compare_models.py<br/>valid only]
    E --> F[evaluate.py<br/>test, once]
    D --> G[(best.pt)]
    G --> H[inference.py<br/>KernelClassifier + Grad-CAM<br/>image-quality checks]
    H --> I[FastAPI backend]
    I --> J[(PostgreSQL)]
    I --> K[React frontend]
```

## Inspection workflow

```mermaid
flowchart TD
    U[User uploads kernel photo(s)] --> L[EXIF-rotate, convert to RGB]
    L --> Q[Quality checks: resolution, brightness,<br/>contrast, blur → warnings]
    L --> P[Resize 320x320, normalise] --> M[CNN → class probabilities]
    M --> T{top probability ≥ threshold?}
    T -- yes --> R[Prediction shown]
    T -- no --> X[Flagged 'uncertain']
    R --> S[Optional Grad-CAM heatmap]
    R --> DB[(Save to history)]
    X --> DB
    DB --> H2[History page: filter, delete, CSV export]
    R --> BA[Quality Analysis: class share over<br/>confident images of a batch]
```

## Project layout

```
src/dataset_inspection.py   PHASE 1 dataset inventory and report
src/prepare_splits.py       label mapping + leakage-free split
src/wheat_common.py         dataset, transforms, models, metrics, bootstrap CI
src/train.py                training (GPU with AMP, CPU fallback)
src/compare_models.py       valid-only comparison of models / TTA / ensemble
src/evaluate.py             metrics, confusion matrix, predictions CSV
src/inference.py            KernelClassifier, Grad-CAM, quality checks, CLI
backend/                    FastAPI API, PostgreSQL models, Alembic migrations, tests
frontend/                   React + Vite + Tailwind UI (Dashboard, Inspect, History, Market)
scripts/                    YOLO dataset builders and training (kernel regions, multi-grain)
_archive/streamlit/         retired Streamlit app and its SQLite history
tests/test_system.py        split and classifier checks
models/<run>/               best.pt, history.csv, eval_valid/, eval_test/
models/deployed.json        checkpoint used by the app, and why
reports/dataset_report/     PHASE 1 report, CSVs, plots
```

## Setup and usage

Tested on Windows 11, Python 3.8.10, RTX 3050 Laptop GPU (4 GB), torch 2.4.1+cu124.

```bash
pip install torch==2.4.1 torchvision==0.19.1 --index-url https://download.pytorch.org/whl/cu124
pip install -r requirements.txt

# 1. inspect the dataset and build the split
python src/dataset_inspection.py --data "<dataset root>" --out reports/dataset_report
python src/prepare_splits.py --data "<dataset root>"

# 2. train and compare on valid (about 3-9 min per model on the RTX 3050)
python src/train.py --arch mobilenet_v3_small --img-size 320
python src/evaluate.py --ckpt models/mobilenet_v3_small_320/best.pt --split valid
python src/compare_models.py

# 3. final test evaluation: run once, for the chosen model
python src/evaluate.py --ckpt models/mobilenet_v3_small_320/best.pt --split test --workers 0

# 4. tests (the platform itself is started as in "Platform" below)
python tests/test_system.py
python src/inference.py --ckpt models/mobilenet_v3_small_320/best.pt photo.jpg
```

Without a CUDA GPU, every script falls back to the CPU automatically. Training is then much slower,
and inference takes about 1 s per image.

Training settings: AdamW (lr 3e-4, wd 1e-4), OneCycle schedule, label smoothing 0.1, loss weights of
inverse-sqrt class frequency, batch 32, up to 30 epochs. Early stopping uses valid macro-F1
(patience 8). Augmentation: random resized crop, flips, ±20° rotation and brightness/contrast jitter.
Hue is not jittered, because colour separates the 70-60 / 50-40 groups.

## Known limitations

- **Small, single-source dataset.** It has 1,494 photos taken over 5 days, apparently with one phone
  and a few backgrounds. Expect lower accuracy under different cameras, lighting, backgrounds or
  wheat varieties. Validate on your own images before relying on the model.
- **healthy-70-60 / healthy-50-40** are weakly learned (test F1 0.53 / 0.34) from 58 / 25 source
  photos, and their meaning is not documented. Treat these predictions as indicative only.
- **Merged damage types.** Insect, stain and shrivel damage are reported together as *damaged*.
- The uncertainty threshold (default 0.60) is an operating setting chosen from validation behaviour,
  not a certified quality limit.
- Grad-CAM shows where the network responded. It does not prove the model used the defect.
- **Not tested on real-world photographs.** See `reports/validation/validation_report.md` for the
  validation phase: test-set errors are concentrated in one capture session (03-22, accuracy 0.46),
  confidence is poorly calibrated (ECE 0.21), and accuracy drops with blur, small kernels and
  non-square photos.
- The image checks (brightness, blur, "one kernel on a plain background") are heuristics with
  thresholds set from the training images. They are warnings, not a quality gate and not a grain detector.

## Multi-grain detection (GrainDet)

Source: GrainDet raw wheat (Fan et al., IEEE RA-L 2023), figshare article 24416965, 10.9 GB, MD5
`067a5e1554f480a27c0510a5d2243de1`. **Licence CC BY-NC-SA 4.0: non-commercial use only.** Kaggle was searched
first and had no wheat set with one box per kernel.

- 385 tray photos (5480×3644, median ~210 kernels each) with COCO boxes in 8 classes: normal, sprouted,
  fusarium/shrivelled, black point, mouldy, broken, pest damaged, impurity.
- `scripts/build_graindet_dataset.py` tiles each photo into 1500 px tiles with 20% overlap (5,730 tiles).
  The official splits come from different capture days; 3 scenes listed in both train and val were removed
  from val. Test (September 2022) shares no scene with train.
- `scripts/train_grain_detector.py` trains YOLOv8n at 1024 px on the GPU. At inference the backend tiles large
  photos the same way and merges duplicate boxes across tile borders with NMS.
- Set `GRAIN_DETECTOR_WEIGHTS=ai_models/grain_detection/runs/<run>/weights/best.pt` in `.env` and reload models.

## Market prices

`backend/app/services/mandi.py` reads data.gov.in resource `9ef84268-d588-465a-a308-a864a43d0070`
("Current Daily Price of Various Commodities from Various Markets (Mandi)"). It is free but needs an API key:
sign in at https://www.data.gov.in/ and copy the key from *My Account*. Set `MANDI_API_KEY` in `.env`.
The public sample key returns only 10 records per call and is rate-limited, so use your own key.
Prices are cached in the `mandi_prices` table and refreshed in the background every `MANDI_REFRESH_MINUTES`;
the price trend grows as daily records accumulate. The app does not trade; e-NAM (https://enam.gov.in) and the
FCI OMSS e-auction (https://fci.gov.in) are linked for selling and bidding.

## Platform

```bash
docker compose up -d db                                   # PostgreSQL on 127.0.0.1:5432
cd backend && .venv/Scripts/python -m alembic upgrade head
.venv/Scripts/uvicorn app.main:app --port 8000            # API + docs at /docs
cd ../frontend && npm run dev                             # UI at http://localhost:5173
```
