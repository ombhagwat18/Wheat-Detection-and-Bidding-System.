"""API tests against a real PostgreSQL test database and the real deployed classifier (CPU or CUDA)."""
import csv
import io

import pytest

from app.ai.registry import registry
from app.services import inspections as svc
from .conftest import auth, dataset_image, png_bytes

API = "/api/v1"


# ---------- system ----------
def test_health(client):
    r = client.get(f"{API}/health")
    assert r.status_code == 200
    b = r.json()
    assert b["database"] is True and b["classification_model"] is True
    assert b["detection_model"] is False  # no YOLO weights configured
    assert "password" not in r.text.lower() and ".pt" not in r.text


def test_openapi_documents_all_routes(client):
    paths = client.get(f"{API}/openapi.json").json()["paths"]
    for p in ("/auth/register", "/auth/login", "/users/me", "/inspections", "/inspections/{inspection_id}",
              "/inspections/export.csv", "/reports", "/reports/{report_id}/pdf", "/models", "/models/status",
              "/health", "/dashboard", "/sensor-readings", "/admin/users", "/admin/audit-logs"):
        assert f"{API}{p}" in paths, p
    assert client.get("/docs").status_code == 200


# ---------- auth ----------
def test_register_roles_and_duplicates(client, tokens):
    me = client.get(f"{API}/users/me", headers=auth(tokens["admin"])).json()
    assert me["role"] == "admin" and "hashed_password" not in me
    assert client.get(f"{API}/users/me", headers=auth(tokens["inspector"])).json()["role"] == "inspector"
    r = client.post(f"{API}/auth/register", json={"email": "ADMIN@example.com", "full_name": "x", "password": "12345678"})
    assert r.status_code == 409


def test_login_failures_and_bad_tokens(client, tokens):
    assert client.post(f"{API}/auth/login", json={"email": "admin@example.com", "password": "wrong-pass"}).status_code == 401
    assert client.post(f"{API}/auth/login", json={"email": "nobody@example.com", "password": "x"}).status_code == 401
    assert client.get(f"{API}/users/me").status_code == 401
    assert client.get(f"{API}/users/me", headers=auth("not.a.jwt")).status_code == 401
    r = client.post(f"{API}/auth/token", data={"username": "admin@example.com", "password": "admin-Passw0rd"})
    assert r.status_code == 200 and r.json()["token_type"] == "bearer"


def test_short_password_rejected(client):
    r = client.post(f"{API}/auth/register", json={"email": "short@example.com", "full_name": "S", "password": "123"})
    assert r.status_code == 422


def test_role_enforcement(client, tokens):
    assert client.get(f"{API}/admin/users", headers=auth(tokens["inspector"])).status_code == 403
    assert client.get(f"{API}/admin/users", headers=auth(tokens["admin"])).status_code == 200
    files = [("files", ("a.png", png_bytes(), "image/png"))]
    assert client.post(f"{API}/inspections", files=files, headers=auth(tokens["viewer"])).status_code == 403
    r = client.patch(f"{API}/admin/users/{tokens['admin_id']}", json={"role": "viewer"}, headers=auth(tokens["admin"]))
    assert r.status_code == 400  # cannot demote self


# ---------- inspection workflow ----------
@pytest.fixture(scope="module")
def inspection(client, tokens):
    imgs = dataset_image("test", 2)
    files = [("files", (p.name, p.read_bytes(), "image/jpeg")) for p in imgs]
    r = client.post(f"{API}/inspections", files=files,
                    data={"mode": "classification", "explain": "true", "sample_label": "Lot-42 test"},
                    headers=auth(tokens["inspector"]))
    assert r.status_code == 201, r.text
    return r.json()


def test_classification_inspection_result(inspection):
    assert inspection["status"] == "completed" and inspection["n_images"] == 2
    classes = set(registry.classifier.info.classes)
    for img in inspection["images"]:
        c = img["classification"]
        assert c["kind"] == "classification" and img["detection"] is None
        assert c["label"] in classes
        assert set(c["probabilities"]) == classes
        assert abs(sum(c["probabilities"].values()) - 1) < 1e-3
        assert c["model"]["version"] == registry.classifier.info.version
        assert "Not a grain count" in c["note"]
        assert img["quality"] is not None and img["heatmap_image_url"]


def test_prediction_matches_direct_model_call(inspection):
    """The API stores exactly what the existing KernelClassifier returns for the same file."""
    from PIL import Image, ImageOps
    p = dataset_image("test", 2)[0]
    direct = registry.classifier.clf.predict(ImageOps.exif_transpose(Image.open(p)).convert("RGB"))
    api = inspection["images"][0]["classification"]
    assert api["label"] == direct.label
    assert abs(api["confidence"] - direct.confidence) < 1e-5


def test_image_retrieval_and_access_control(client, tokens, inspection):
    img = inspection["images"][0]
    r = client.get(img["original_image_url"], headers=auth(tokens["inspector"]))
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/")
    r = client.get(img["heatmap_image_url"], headers=auth(tokens["inspector"]))
    assert r.status_code == 200 and r.content[:4] == b"\x89PNG"
    # another inspector cannot see it; viewer and admin can
    assert client.get(img["original_image_url"], headers=auth(tokens["inspector2"])).status_code == 404
    assert client.get(f"{API}/inspections/{inspection['id']}", headers=auth(tokens["inspector2"])).status_code == 404
    assert client.get(img["original_image_url"], headers=auth(tokens["viewer"])).status_code == 200
    assert client.get(img["original_image_url"]).status_code == 401


def test_history_filters_and_pagination(client, tokens, inspection):
    h = auth(tokens["inspector"])
    page = client.get(f"{API}/inspections", params={"page_size": 1}, headers=h).json()
    assert page["total"] >= 1 and len(page["items"]) == 1
    assert client.get(f"{API}/inspections", params={"search": "lot-42"}, headers=h).json()["total"] == 1
    assert client.get(f"{API}/inspections", params={"search": "no-such"}, headers=h).json()["total"] == 0
    lab = inspection["images"][0]["classification"]["label"]
    assert client.get(f"{API}/inspections", params={"label": lab}, headers=h).json()["total"] >= 1
    assert client.get(f"{API}/inspections", params={"mode": "detection"}, headers=h).json()["total"] == 0
    assert client.get(f"{API}/inspections", params={"date_from": "2999-01-01T00:00:00Z"}, headers=h).json()["total"] == 0
    assert client.get(f"{API}/inspections", headers=auth(tokens["inspector2"])).json()["total"] == 0
    s = client.get(f"{API}/inspections", headers=h).json()["items"][0]
    assert sum(s["labels"].values()) == 2 and s["n_objects"] == 0


def test_csv_export(client, tokens, inspection):
    r = client.get(f"{API}/inspections/export.csv", headers=auth(tokens["inspector"]))
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(r.text)))
    mine = [x for x in rows if int(x["inspection_id"]) == inspection["id"]]
    assert len(mine) == 2
    assert {x["cls_label"] for x in mine} == {i["classification"]["label"] for i in inspection["images"]}
    assert all(x["det_objects_total"] == "" for x in mine)  # classification rows carry no detection counts


def test_dashboard_from_database(client, tokens, inspection):
    d = client.get(f"{API}/dashboard", headers=auth(tokens["inspector"])).json()
    assert d["scope"] == "own"
    assert d["total_inspections"] >= 1 and d["images_classified"] >= 2
    assert sum(d["label_counts_all"].values()) == d["images_classified"]
    assert d["detection_objects"] == 0
    assert d["recent"][0]["id"] == inspection["id"]
    empty = client.get(f"{API}/dashboard", headers=auth(tokens["inspector2"])).json()
    assert empty["total_inspections"] == 0 and empty["label_counts_all"] == {}


# ---------- invalid uploads ----------
def test_rejects_non_image(client, tokens):
    files = [("files", ("evil.jpg", b"#!/bin/sh\necho hi\n", "image/jpeg"))]
    r = client.post(f"{API}/inspections", files=files, headers=auth(tokens["inspector"]))
    assert r.status_code == 415, r.text
    assert "readable" in r.json()["detail"]["message"]


def test_rejects_empty_and_unsupported(client, tokens):
    h = auth(tokens["inspector"])
    assert client.post(f"{API}/inspections", files=[("files", ("e.png", b"", "image/png"))], headers=h).status_code == 400
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (64, 64)).save(buf, format="GIF")
    r = client.post(f"{API}/inspections", files=[("files", ("x.gif", buf.getvalue(), "image/gif"))], headers=h)
    assert r.status_code == 415 and "GIF" in r.json()["detail"]["message"]


def test_rejects_oversized(client, tokens, monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "max_upload_mb", 0.01)
    r = client.post(f"{API}/inspections", files=[("files", ("big.png", png_bytes((800, 800)) + b"\0" * 20000, "image/png"))],
                    headers=auth(tokens["inspector"]))
    assert r.status_code == 413


def test_partial_batch(client, tokens):
    good = dataset_image("test", 1)[0]
    files = [("files", (good.name, good.read_bytes(), "image/jpeg")), ("files", ("bad.jpg", b"garbage", "image/jpeg"))]
    r = client.post(f"{API}/inspections", files=files, headers=auth(tokens["inspector"]))
    assert r.status_code == 201
    b = r.json()
    assert b["status"] == "partial"
    assert [i["status"] for i in b["images"]] == ["ok", "rejected"]
    assert b["images"][1]["classification"] is None


def test_too_many_files(client, tokens, monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "max_files_per_request", 1)
    files = [("files", (f"{i}.png", png_bytes(), "image/png")) for i in range(2)]
    assert client.post(f"{API}/inspections", files=files, headers=auth(tokens["inspector"])).status_code == 400


def test_inference_failure_is_recorded(client, tokens, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("simulated")
    monkeypatch.setattr(registry.classifier, "predict", boom)
    r = client.post(f"{API}/inspections", files=[("files", ("a.png", png_bytes(), "image/png"))],
                    headers=auth(tokens["inspector"]))
    assert r.status_code == 500
    assert "Inference failed" in r.json()["detail"]["message"]
    iid = r.json()["detail"]["inspection_id"]
    d = client.get(f"{API}/inspections/{iid}", headers=auth(tokens["inspector"])).json()
    assert d["status"] == "failed" and d["images"][0]["status"] == "error"


# ---------- detection ----------
def test_detection_unavailable_returns_503(client, tokens):
    r = client.post(f"{API}/inspections", files=[("files", ("a.png", png_bytes(), "image/png"))],
                    data={"mode": "detection"}, headers=auth(tokens["inspector"]))
    assert r.status_code == 503
    assert "No detection model configured" in r.json()["detail"]["message"]


def test_detection_path_with_stub_model(client, tokens, monkeypatch):
    """Exercises the detection storage/serialisation path with a stub detector (no real YOLO weights exist).
    The stub's boxes are test fixtures, not model output."""
    from app.ai.detection import DetectedObject, DetectionResult, DetectorInfo, draw_detections

    class Stub:
        available = True
        info = DetectorInfo(True, "stub", name="stub-detector", architecture="stub", version="stub00000000",
                            checkpoint_path="stub", checkpoint_md5="0" * 32, classes=["a", "b"], input_size=640)

        def predict(self, image):
            objs = [DetectedObject(0, "a", 0.9, [1, 1, 20, 20]), DetectedObject(1, "b", 0.6, [30, 30, 60, 60]),
                    DetectedObject(0, "a", 0.7, [5, 40, 25, 60])]
            return DetectionResult(objs, {"a": 2, "b": 1}, 12.5, draw_detections(image, objs))

    monkeypatch.setattr(registry, "detector", Stub())
    r = client.post(f"{API}/inspections", files=[("files", ("a.png", png_bytes(), "image/png"))],
                    data={"mode": "detection"}, headers=auth(tokens["inspector"]))
    assert r.status_code == 201, r.text
    img = r.json()["images"][0]
    assert img["classification"] is None
    d = img["detection"]
    assert d["kind"] == "detection" and d["counts"] == {"a": 2, "b": 1} and d["total_objects"] == 3
    assert d["model"]["name"] == "stub-detector" and "not physical grain counts" in d["note"]
    assert client.get(d["annotated_image_url"], headers=auth(tokens["inspector"])).status_code == 200
    # restore: the classifier must still be the active classification model
    monkeypatch.undo()
    from app.database.session import SessionLocal
    from sqlalchemy import delete
    from app.models import ModelVersion
    with SessionLocal() as db:
        svc.sync_model_versions(db)


# ---------- reports, models, sensors, audit ----------
def test_report_create_and_pdf(client, tokens, inspection):
    h = auth(tokens["inspector"])
    r = client.post(f"{API}/reports", json={"title": "Weekly <b>QA</b>"}, headers=h)
    assert r.status_code == 201, r.text
    rep = r.json()
    assert rep["summary"]["images_classified"] >= 2
    pdf = client.get(f"{API}/reports/{rep['id']}/pdf", headers=h)
    assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-"
    assert client.get(f"{API}/reports/{rep['id']}/pdf", headers=auth(tokens["inspector2"])).status_code == 404
    bad = client.post(f"{API}/reports", json={"title": "x", "period_start": "2026-02-01T00:00:00Z",
                                               "period_end": "2026-01-01T00:00:00Z"}, headers=h)
    assert bad.status_code == 400


def test_models_listing_hides_paths(client, tokens):
    r = client.get(f"{API}/models", headers=auth(tokens["viewer"]))
    assert r.status_code == 200
    active = [m for m in r.json() if m["task"] == "classification" and m["is_active"]]
    assert len(active) == 1 and active[0]["version"] == registry.classifier.info.version
    # the weights path is never returned (notes may mention report files such as models/model_selection_valid.csv)
    assert all("checkpoint_path" not in m for m in r.json()) and "best.pt" not in r.text
    st = client.get(f"{API}/models/status", headers=auth(tokens["viewer"])).json()
    assert st["classification"]["available"] and not st["detection"]["available"]


def test_sensor_readings(client, tokens):
    body = {"device_id": "moist-01", "sensor_type": "moisture", "value": 12.4, "unit": "%",
            "recorded_at": "2026-12-13T10:00:00Z"}
    assert client.post(f"{API}/sensor-readings", json=body, headers=auth(tokens["viewer"])).status_code == 403
    r = client.post(f"{API}/sensor-readings", json=body, headers=auth(tokens["inspector"]))
    assert r.status_code == 201
    lst = client.get(f"{API}/sensor-readings", params={"device_id": "moist-01"}, headers=auth(tokens["viewer"])).json()
    assert len(lst) == 1 and lst[0]["value"] == 12.4


def test_delete_inspection_removes_files(client, tokens):
    from app.storage.local import get_storage
    h = auth(tokens["inspector"])
    r = client.post(f"{API}/inspections", files=[("files", ("d.png", png_bytes(), "image/png"))], headers=h).json()
    from app.database.session import SessionLocal
    from app import repositories as repo
    with SessionLocal() as db:
        key = repo.get_inspection(db, r["id"]).images[0].stored_path
    assert get_storage().path(key).is_file()
    assert client.delete(f"{API}/inspections/{r['id']}", headers=auth(tokens["inspector2"])).status_code == 404
    assert client.delete(f"{API}/inspections/{r['id']}", headers=h).status_code == 204
    assert not get_storage().path(key).is_file()
    assert client.get(f"{API}/inspections/{r['id']}", headers=h).status_code == 404


def test_audit_log(client, tokens):
    logs = client.get(f"{API}/admin/audit-logs", headers=auth(tokens["admin"])).json()
    actions = {l["action"] for l in logs}
    assert {"user.register", "auth.login", "inspection.create", "auth.login_failed"} <= actions


def test_csv_formula_injection_escaped():
    from app.api.routes.inspections import _csv_safe
    assert _csv_safe("=cmd()") == "'=cmd()" and _csv_safe("ok") == "ok"


# ---------- market (mandi prices; no network: rows are inserted directly) ----------
def test_market_prices_from_stored_rows(client, tokens, monkeypatch):
    from datetime import date, datetime, timezone
    from app.database.session import SessionLocal
    from app.models import MandiPrice
    from app.services import mandi
    monkeypatch.setattr(mandi, "refresh_in_background", lambda: False)  # never call data.gov.in from tests
    now = datetime.now(timezone.utc)
    rows = [("Punjab", "Khanna", 2400.0, date(2026, 12, 14)), ("Punjab", "Khanna", 2450.0, date(2026, 12, 15)),
            ("Punjab", "Rajpura", 2500.0, date(2026, 12, 15)), ("Gujarat", "Rajkot", 2900.0, date(2026, 12, 15))]
    with SessionLocal() as db:
        for st, mk, modal, d in rows:
            db.add(MandiPrice(arrival_date=d, state=st, district=mk, market=mk, commodity="Wheat", variety="Lokwan",
                              grade="FAQ", min_price=modal - 100, max_price=modal + 100, modal_price=modal, fetched_at=now))
        db.commit()
    h = auth(tokens["viewer"])
    ov = client.get(f"{API}/market", headers=h).json()
    w = next(c for c in ov["commodities"] if c["commodity"] == "Wheat")
    assert w["date"] == "2026-12-15" and w["markets"] == 3 and w["median_modal"] == 2500.0
    assert w["previous_date"] == "2026-12-14" and w["previous_median_modal"] == 2400.0
    assert any("enam.gov.in" in l["url"] for l in ov["official_links"])
    st = client.get(f"{API}/market/states", params={"commodity": "Wheat"}, headers=h).json()
    assert {s["state"]: s["markets"] for s in st} == {"Gujarat": 1, "Punjab": 2}
    pr = client.get(f"{API}/market/prices", params={"commodity": "Wheat", "state": "Punjab"}, headers=h).json()
    assert [p["modal_price"] for p in pr] == [2500.0, 2450.0]
    tr = client.get(f"{API}/market/trend", params={"commodity": "Wheat", "days": 730}, headers=h).json()
    assert [t["date"] for t in tr] == ["2026-12-14", "2026-12-15"]
    assert client.get(f"{API}/market/prices", params={"commodity": "Gold"}, headers=h).status_code == 400
    assert client.post(f"{API}/market/refresh", headers=auth(tokens["inspector"])).status_code == 403
    assert client.get(f"{API}/market").status_code == 401


def test_grain_mode_unavailable_without_weights(client, tokens):
    r = client.post(f"{API}/inspections", data={"mode": "grain"},
                    files=[("files", ("t.png", png_bytes(), "image/png"))], headers=auth(tokens["inspector"]))
    assert r.status_code == 503
    assert client.get(f"{API}/models/status", headers=auth(tokens["viewer"])).json()["grain"]["available"] is False


def test_grain_tiling_and_cross_tile_merge():
    from app.ai.detection import DetectedObject, _merge, _starts
    assert _starts(1000, 1500) == [0]
    xs = _starts(5480, 1500)
    assert xs[0] == 0 and xs[-1] == 5480 - 1500 and all(b - a <= 1200 for a, b in zip(xs, xs[1:]))
    a = DetectedObject(0, "normal", 0.9, [100, 100, 300, 260])
    dup = DetectedObject(0, "normal", 0.6, [102, 98, 301, 262])  # same kernel seen from the neighbouring tile
    other = DetectedObject(5, "broken", 0.8, [400, 100, 560, 240])
    assert _merge([a, dup, other]) == [a, other]



def test_grain_tiling_returns_each_border_kernel_once_and_whole():
    """Each tile sees the part of a kernel inside it (stub detector below). A kernel on a tile border must come out
    once and whole: duplicates merged, a cut copy dropped when the other tile saw the kernel whole, and pieces
    joined when the kernel is wider than the overlap. A kernel touching the photo's own border is kept."""
    import numpy as np
    from app.ai.detection import DetectedObject, DetectionService

    # Photo 180 x 100, tile 100: tiles start at x = 0 and x = 80, overlap x 80-100.
    kernels = [[85, 10, 95, 30],    # inside the overlap: whole in both tiles
               [92, 40, 108, 60],   # cut by tile 1, whole in tile 2
               [70, 70, 110, 90],   # wider than the overlap: cut in both tiles
               [0, 10, 20, 30]]     # on the photo's left border

    def run(arr, ox=0, oy=0):
        seen = []
        for x1, y1, x2, y2 in kernels:
            b = [max(x1, ox), max(y1, oy), min(x2, ox + 100), min(y2, oy + 100)]
            if b[2] > b[0] and b[3] > b[1]:
                seen.append(DetectedObject(0, "normal", 0.9, b))
        return seen

    svc = DetectionService.__new__(DetectionService)
    svc.tile, svc._run, svc.report_classes = 100, run, True
    out = svc.detect(np.zeros((100, 180, 3), np.uint8))
    assert sorted(o.box for o in out) == sorted(kernels)


def test_grain_classes_off_reports_unclassified():
    """With GRAIN_REPORT_CLASSES off, every box is reported as "unclassified" so no quality class reaches users."""
    import numpy as np
    from app.ai.detection import UNCLASSIFIED, DetectedObject, DetectionService

    svc = DetectionService.__new__(DetectionService)
    svc.tile, svc.report_classes = 0, False
    svc._run = lambda arr, ox=0, oy=0: [DetectedObject(1, "sprouted", 0.9, [0, 0, 5, 5]),
                                        DetectedObject(7, "impurity", 0.8, [9, 9, 15, 15])]
    out = svc.detect(np.zeros((20, 20, 3), np.uint8))
    assert [(o.class_id, o.class_name) for o in out] == [(0, UNCLASSIFIED), (0, UNCLASSIFIED)]
