# Software validation and real-world testing report

Date: 2026-12-13. Project: `D:\project\wheat_quality_inspection`.
Deployed model: `models/mobilenet_v3_small_320/best.pt` (MobileNetV3-Small, 320 px, 4 classes).
Every number below was measured in this phase unless it is marked as earlier. The commands to reproduce them are listed in section 12.

**Main conclusion.** On held-out WheatVision test images, the model reaches 92.8% accuracy and 0.70 macro-F1. It is reliable for `healthy` and `damaged` on this dataset's capture setup. It is not reliable for `healthy-70-60` and `healthy-50-40`. **No real-world photographs were tested, because none were available.** Nothing in this report shows that the model works on wheat photographed with other cameras, lighting or backgrounds.

## 1. Environment

| Item | Value |
|---|---|
| OS / Python | Windows 11, Python 3.8.10 |
| PyTorch | 2.4.1+cu124, torchvision 0.19.1 |
| UI framework | **Streamlit 1.40.1** (confirmed; `app/app.py`) |
| GPU in this session | **Not available.** `torch.cuda.is_available()` is False, and `nvidia-smi` reports "insufficient permissions" in this restricted shell. The same RTX 3050 worked during training, so this is a shell permission issue. |
| Device used for all numbers here | CPU, fp32. The app falls back to CPU automatically. |

## 2. Model loading (task 1)

| Check | Result |
|---|---|
| Loads on CPU | yes, in 0.05–0.06 s |
| Size / parameters | 5.92 MB, 1,521,956 parameters |
| Classes | healthy, damaged, healthy-70-60, healthy-50-40 |
| Best epoch | 10 (selected on valid macro-F1) |
| Eval mode after load | yes |
| Checksums of all 4 `best.pt` files before and after this phase | identical (deployed: `303f6096…dcca714`) |

The valid macro-F1 recomputed on CPU fp32 is **0.772**. During training, the same split gave 0.799 on GPU fp16. The difference comes from fp16 rounding. 3 of 663 valid predictions change between fp16 and fp32, and all three have confidence 0.35–0.51. The largest probability difference is 0.056. Batch size 1 and batch size 64 give identical predictions (difference < 1e-6). This is not a bug, but each reported number should state its device and precision.

## 3. Test-set evaluation (tasks 2–3)

The test set has 651 images from 119 capture groups. It was never used for training or model selection. All numbers are CPU fp32, and the 95% confidence intervals come from a bootstrap over capture groups.

| Metric | Value | 95% CI |
|---|---|---|
| Accuracy | **0.928** | 0.888–0.964 |
| Balanced accuracy | 0.727 | – |
| Macro-F1 | **0.699** | 0.573–0.800 |
| Expected calibration error (ECE) | 0.214 (poor) | – |

| Class | Precision | Recall | F1 | Test images |
|---|---|---|---|---|
| healthy | 0.988 | 0.981 | 0.984 | 411 |
| damaged | 0.932 | 0.899 | 0.915 | 198 |
| healthy-70-60 | 0.439 | 0.750 | 0.554 | 24 |
| healthy-50-40 | 0.455 | 0.278 | 0.345 | 18 |

The two minority classes have only 42 test images. Their scores have wide uncertainty.

**Confidence threshold.** The app uses a default threshold of 0.60. Predictions below it are shown as "Uncertain".

| Threshold | Coverage | Accuracy on covered images |
|---|---|---|
| 0.5 | 96.2% | 0.946 |
| 0.6 | 91.7% | 0.956 |
| 0.7 | 77.1% | 0.960 |
| 0.8 | 22.6% | 0.891 |
| 0.9 | 2.5% | 0.50 |

The model is underconfident overall, yet its rare >0.9 predictions are often wrong. Most of those are healthy-50-40 predicted as healthy-70-60. Confidence is therefore a rough signal, not a probability you can trust.

Temperature scaling was measured but **not deployed**. A temperature fitted on valid only (T = 0.57) cuts the test ECE from 0.218 to 0.043, and test accuracy on images above 0.60 falls from 0.956 to 0.945. The numbers are in `temperature_scaling.json`. Deploying it would change the meaning of the threshold, so it is left as a recommendation.

## 4. Incorrect predictions and likely causes (task 4)

47 of 651 test images are wrong. The details are in `test_errors.csv`, and the images are in `test_errors_grid.png`.

| Most common error | Count |
|---|---|
| damaged → healthy-70-60 | 13 |
| healthy-50-40 → healthy-70-60 | 10 |
| healthy → damaged | 7 |
| damaged → healthy | 5 |
| other pairs | 12 |

**Main cause: one capture session.** Accuracy by capture date is 1.00 on 03-14, 03-17 and 03-18, 0.967 on 03-21 (396 images), and **0.460 on 03-22 (63 images)**.
- All healthy-50-40 and healthy-70-60 images, in every split, come from the 03-22 session.
- That session has no `healthy` images.
- The model can therefore learn the session (background, lighting, sharpness) as a stand-in for "50-40/70-60".
- 9 of the 10 groups with the most errors are from 03-22.

**Visual review.**
- Most 03-22 kernels are elongated, pointed and still in their husks, and they look clearly different from the oval kernels in `healthy`. They may be a different variety or growth stage. The dataset does not say what "50-40" and "70-60" mean.
- Several errors are grayscale copies made by Roboflow augmentation.
- Healthy → damaged errors are mostly round kernels with dark crease shadows or spots.

**Other patterns.**
- All 47 errors are on grey or white backgrounds. Images on tinted backgrounds are 108/108 correct, but those come from different sessions, so this is not proof that the background causes errors.
- Misclassified images are sharper than correct ones (median Laplacian variance 131 vs 39), another sign that 03-22 used a different capture setup.

## 5. Application workflow (tasks 5–7)

The UI is Streamlit and has five pages: Dashboard, Image Inspection, Quality Analysis, Inspection History and Model Information. `streamlit.testing.v1.AppTest` cannot drive `st.file_uploader`. The new test therefore replaces the uploader with objects that behave like Streamlit's uploaded files, then clicks **Inspect** in the real app script.

| Step | How it was tested | Result |
|---|---|---|
| All 5 pages render | AppTest, with the deployed model | pass |
| Default model is the deployed one | AppTest, with no override set | **failed before the fix**, passes now |
| Upload of 4 kernel images plus 1 corrupt file | fake uploads into the real app | 4 results shown; the corrupt file gets a "could not read image" warning and the app does not crash |
| Preprocessing | EXIF rotation, RGB conversion, resize to 320, ImageNet normalisation (`inference.py`) | checked in code and by tests |
| Inference and confidence | probabilities sum to 1; saved confidence equals the top probability | pass |
| Grad-CAM visualisation | heatmap has the model input size; overlay renders | pass |
| Inspection history | 4 rows written to a temporary SQLite DB with the right file names and model | pass |
| History date and label filters | inclusive "To" date; dates in the past return 0 rows | pass |
| CSV export | same columns and rows as the history table | pass |
| SQL injection in file names | name stored literally; table intact | pass |
| Grayscale, RGBA, 40×40 and 1024×768 inputs | prediction returned, warnings raised where relevant | pass |

Test suite: `python tests/test_system.py`, **9/9 pass** on CPU. The tests use a temporary database, so they don't add rows to your history.

## 6. Image-level classification vs grain detection (task 8)

The model classifies **one kernel per image**. It has no detector, no bounding boxes and no grain counter, because the dataset has no object-level annotations. The app says this on the Dashboard and Model Information pages, and the counts on the Dashboard are labelled "images inspected, not physical grain counts".

What was missing: **before this phase the app checked nothing about the input.** It classified anything, silently.

| Input (before fix) | Result |
|---|---|
| 2×2 mosaics of test kernels | 3 of 6 got a confident (≥0.60) single-kernel label; 0 warnings |
| 3×3 mosaics | classified with no warning |
| 30 Windows wallpaper photos (no wheat) | all labelled as wheat classes (26 "healthy"); 9 passed the 0.60 threshold |
| random noise | labelled "healthy" |

The fix is a scene check (section 9). It does not detect grains. It warns that the photo is not one kernel on a plain background, and the result is then marked "Uncertain".

## 7. Image size and lighting robustness (task 9)

The test images were altered synthetically. The table shows test accuracy after each change and the share of predictions that changed. The baseline is 0.928. Full table: `robustness_test.csv`.

| Condition | Accuracy | Predictions changed |
|---|---|---|
| 64 px | 0.711 | 26.7% |
| 128 px | 0.820 | 16.7% |
| 256 px | 0.911 | 5.8% |
| 1024 / 2048 px | 0.931 / 0.931 | 0.5% / 0.8% |
| 16:9 canvas (non-square) | 0.865 | 13.4% |
| kernel at 50% scale | 0.828 | 16.3% |
| brightness ×0.5 / ×1.6 | 0.925 / 0.863 | 5.4% / 12.0% |
| cool / warm white balance | 0.886 / 0.905 | 9.1% / 5.8% |
| blur radius 2 / 4 | 0.806 / 0.684 | 18.0% / 29.8% |
| noise σ=25 | 0.849 | 16.3% |
| JPEG quality 20 | 0.840 | 12.0% |
| rotate 90° / 180° | 0.897 / 0.932 | 8.8% / 3.5% |

What this shows:
- The model tolerates large images and moderate darkening.
- It is sensitive to blur, small or low-resolution kernels, non-square photos and strong overexposure.
- Non-square photos are squashed to a square by the resize step. Padding to a square before resizing is a likely improvement, but it was not adopted because it would need to be chosen on valid and the model re-checked.

These are synthetic changes to the same dataset. They do not replace real photographs.

## 8. Speed and memory (task 10)

Measured on CPU (14 threads), fp32. File: `speed_cpu.json`.

| Operation | Median | p95 |
|---|---|---|
| Model load | 0.05 s | – |
| Predict one 512×512 image | 41 ms | 51 ms |
| Predict with Grad-CAM | 206 ms | 254 ms |
| Predict one 12 MP phone-size image | 303 ms | 322 ms |
| Decode and predict a 12 MP JPEG | 376 ms | 415 ms |
| Batch-32 throughput | 84 images/s | – |

Process memory is 507 MB before the model loads, 530 MB after, and 1,296 MB at peak (12 MP images included).

GPU speed could not be measured in this session because CUDA was unavailable. During training (earlier, on GPU), peak GPU memory was about 0.6 GB for MobileNetV3-Small.

## 9. Bugs fixed and improvements (task 11)

The dataset and model weights were not changed. All 4,473 split images match their recorded MD5s, and all 4 `best.pt` checksums are unchanged. Copies of the files as they were before the fixes: `app_before_fix.py.bak`, `inference_before_fix.py.bak`.

| # | Problem | Evidence | Fix |
|---|---|---|---|
| 1 | **App used the wrong model by default.** `deployed.json` stores `models/mobilenet_v3_small_320/best.pt` with forward slashes, while the selector listed Windows paths with backslashes. They never matched, so the app fell back to the first entry, `_buggy_eval_efficientnet_b0_320`. | All 12 rows in `data/inspections.db` (your demo earlier today) were made with that model. | Paths are compared in POSIX form. Archived run folders starting with `_` are no longer offered. A new test checks the default selection. (`app/app.py`) |
| 2 | **Quality warnings fired on clean images.** | Clean images with a warning: 23.1% of valid, 16.6% of test. | Thresholds set from the train split: dark < 100, bright > 240, contrast < 10, blur < 5. Clean images with a warning now: **0.0% of valid, 1.2% of test.** Artificial blur, darkening and overexposure are still flagged (83–100%). (`src/inference.py`) |
| 3 | **No check for multi-kernel or non-wheat photos.** | Section 6. | New scene check: background colour from the image border, foreground blobs, border uniformity. Thresholds set on train: 3,156 of 3,159 train images count as one object. Flagged after fix: 0% of clean valid, 1.2% of clean test, **100%** of 2×2 and 3×3 mosaics, **81%** of wallpapers, 100% of blank and noise images. Flagged images show a red message and are marked "Uncertain", so they are left out of the Quality Analysis share. |
| 4 | Tests could not catch bug 1, and wrote to the real history DB. | – | New tests: default model; upload → inspect → history → CSV; date filters; scene check. The database path can be overridden with `WHEAT_DB`. |
| 5 | Deprecated `cm.get_cmap` in the heatmap overlay. | – | Replaced with `matplotlib.colormaps`. |
| 6 | `validation.py speed` crashed (missing argument). | – | Fixed. |

Of the 8 clean test images the scene check flags, 7 are photos where the kernel's shadow is detected as a second object, or the background has a strong lighting gradient (`scene_flagged_test.png`). The check is a heuristic. It will produce false alarms and misses on real photos, and it should be re-tuned once real photographs exist.

`scipy==1.10.1` was already installed. It is now listed in `requirements.txt` because the scene check uses it.

## 10. Limitations

1. **No real-world testing.** Every image tested comes from WheatVision or was synthetically altered from it. Nothing here supports using the model on wheat photographed with other cameras, lighting or backgrounds.
2. **healthy-70-60 and healthy-50-40 are unreliable** (F1 0.55 and 0.34). They come from one session, and the dataset does not define what they mean. Treat these labels as experimental.
3. **Confidence is poorly calibrated** (ECE 0.21). Predictions above 0.9 are often wrong.
4. **One kernel per image only.** There is no detection or counting. The scene check is a warning, not a detector.
5. **Surface appearance only.** RGB images cannot show moisture, protein, gluten, chemical contamination, mycotoxins or internal quality. No official grade (A/B/C) is assigned.
6. The test set covers 119 capture groups from a few sessions. Confidence intervals are wide, especially for the minority classes.

## 11. Recommended improvements

1. **Collect real photographs** with the target phone or camera, lighting and background, labelled by a grain inspector, and evaluate on them before any practical use.
2. Re-capture healthy-70-60 / 50-40 (and healthy) across several sessions to break the 03-22 confound, and obtain the definition of those classes.
3. Apply temperature scaling (T = 0.57, fitted on valid) after re-checking the threshold.
4. Pad images to a square instead of squashing them, choose this on valid, and retrain with blur, scale and white-balance augmentation.
5. If grain counting is needed, annotate multi-kernel photos with bounding boxes or masks and train a detector.
6. Decide what to do with the 12 history rows made with the wrong model. They are kept for now.

## 12. How to reproduce

```powershell
cd D:\project\wheat_quality_inspection
python -W ignore src\validation.py all              # load, evaluate, robustness, non-wheat inputs
python -W ignore src\validation.py speed --device cpu   # or --device cuda when the GPU is visible
python tests\test_system.py                         # 9 tests
```

Outputs are in `reports/validation/`.
