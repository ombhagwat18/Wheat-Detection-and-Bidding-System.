"""Upload & inspection, history, detail, image retrieval and CSV export."""
import csv
import io
from datetime import datetime
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session

from ... import repositories as repo
from ... import schemas as S
from ...database.session import get_db
from ...models import User
from ...services import inspections as svc
from ...storage.local import get_storage
from ..deps import client_ip, get_current_user, require_writer

router = APIRouter(tags=["inspections"])

Mode = Literal["classification", "detection", "grain"]


@router.post("/inspections", response_model=S.InspectionOut, status_code=201)
def create_inspection(request: Request,
                      files: List[UploadFile] = File(..., description="One or more JPEG/PNG/BMP/WEBP images"),
                      mode: Mode = Form("classification"),
                      explain: bool = Form(False, description="Classification only: also produce a Grad-CAM heatmap"),
                      sample_label: Optional[str] = Form(None, max_length=200),
                      notes: Optional[str] = Form(None, max_length=2000),
                      user: User = Depends(require_writer), db: Session = Depends(get_db)):
    """Validate, store and analyse uploaded images.

    * `classification` gives one image-level label per image (one kernel per image). Not a grain count.
    * `detection` returns objects found in the image. It answers 503 while no detection model is configured.

    Invalid files in a batch are recorded as `rejected` and do not stop the others.
    """
    ok, msg = svc.split_files(files)
    if not ok:
        raise HTTPException(400, msg)
    try:
        insp, codes = svc.run_inspection(db, user, files, mode, explain, sample_label, notes, client_ip(request))
    except svc.ModelUnavailable as e:
        db.rollback()
        raise HTTPException(503, f"{mode.capitalize()} is unavailable: {e}")
    if insp.status == "failed" and len(files) == 1:
        # Single-file request: report the specific reason with a matching status code (the run stays in history).
        raise HTTPException(codes[0], {"message": insp.images[0].error_message, "inspection_id": insp.id})
    return svc.serialise_inspection(insp)


def _filters(user: User, mode, label, search, date_from, date_to, uncertain, mine: bool) -> dict:
    uid = svc.visible_user_filter(user)
    if mine:
        uid = user.id
    return dict(user_id=uid, mode=mode, label=label, search=search, date_from=date_from, date_to=date_to,
                uncertain=uncertain)


@router.get("/inspections", response_model=S.InspectionPage)
def history(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
            mode: Optional[Mode] = None, label: Optional[str] = Query(None, max_length=60),
            search: Optional[str] = Query(None, max_length=100),
            date_from: Optional[datetime] = None, date_to: Optional[datetime] = None,
            uncertain: Optional[bool] = None, mine: bool = False,
            user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Inspection history. Inspectors see their own runs; admins and viewers see all (or only theirs with `mine`)."""
    rows, total = repo.search_inspections(db, page, page_size,
                                          **_filters(user, mode, label, search, date_from, date_to, uncertain, mine))
    return S.InspectionPage(items=[svc.summarise_inspection(r) for r in rows], total=total, page=page,
                            page_size=page_size)


@router.get("/inspections/export.csv")
def export_csv(mode: Optional[Mode] = None, label: Optional[str] = Query(None, max_length=60),
               search: Optional[str] = Query(None, max_length=100),
               date_from: Optional[datetime] = None, date_to: Optional[datetime] = None,
               uncertain: Optional[bool] = None, mine: bool = False,
               user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """CSV with one row per image. Classification and detection columns are kept separate."""
    pred, det = repo.export_rows(db, **_filters(user, mode, label, search, date_from, date_to, uncertain, mine))
    det_by_img: dict = {}
    for img_id, cls, n in det:
        det_by_img.setdefault(img_id, {})[cls] = n
    classes = sorted({k for r in pred if r[12] for k in r[12]})
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["inspection_id", "created_at", "mode", "sample_label", "user", "image_id", "filename", "image_status",
                "cls_label", "cls_confidence", "cls_uncertain", *[f"cls_prob_{c}" for c in classes],
                "cls_inference_ms", "model_name", "model_version", "quality_warnings",
                "det_objects_total", "det_counts"])
    for r in pred:
        (iid, created, m, sample, email, img_id, fname, istatus, quality, lab, conf, unc, probs, ms, mname, mver) = r
        d = det_by_img.get(img_id, {})
        w.writerow([iid, created.isoformat(), m, _csv_safe(sample), email, img_id, _csv_safe(fname), istatus,
                    lab or "", f"{conf:.4f}" if conf is not None else "", "" if unc is None else unc,
                    *[f"{probs[c]:.4f}" if probs and c in probs else "" for c in classes],
                    f"{ms:.1f}" if ms is not None else "", mname or "", mver or "",
                    _csv_safe("; ".join((quality or {}).get("warnings", []))),
                    sum(d.values()) if m != "classification" else "",
                    "; ".join(f"{k}={v}" for k, v in sorted(d.items())) if m != "classification" else ""])
    repo.audit(db, "inspection.export_csv", user.id, details={"rows": len(pred)})
    db.commit()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="inspections_{stamp}.csv"'})


def _csv_safe(v):
    """Prevent spreadsheet formula injection from user-supplied text."""
    if v is None:
        return ""
    v = str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


@router.get("/inspections/{inspection_id}", response_model=S.InspectionOut)
def detail(inspection_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    insp = repo.get_inspection(db, inspection_id)
    if insp is None or not svc.can_view(user, insp):
        raise HTTPException(404, "Inspection not found.")
    return svc.serialise_inspection(insp)


@router.delete("/inspections/{inspection_id}", status_code=204)
def delete_inspection(inspection_id: int, request: Request, user: User = Depends(require_writer),
                      db: Session = Depends(get_db)):
    insp = repo.get_inspection(db, inspection_id)
    if insp is None or not svc.can_view(user, insp):
        raise HTTPException(404, "Inspection not found.")
    if user.role != "admin" and insp.user_id != user.id:
        raise HTTPException(403, "Only the owner or an admin can delete an inspection.")
    keys = [k for i in insp.images for k in (i.stored_path, i.annotated_path) if k]
    db.delete(insp)
    repo.audit(db, "inspection.delete", user.id, "inspection", inspection_id, {"files": len(keys)}, client_ip(request))
    db.commit()
    st = get_storage()
    for k in keys:
        st.delete(k)


@router.get("/images/{image_id}/{kind}", response_class=FileResponse)
def get_image(image_id: int, kind: Literal["original", "annotated"], user: User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    """Original upload or the annotated image (Grad-CAM heatmap for classification, boxes for detection)."""
    img = repo.get_image(db, image_id)
    if img is None or not svc.can_view(user, img.inspection):
        raise HTTPException(404, "Image not found.")
    key = img.stored_path if kind == "original" else img.annotated_path
    if not key:
        raise HTTPException(404, f"No {kind} image stored.")
    path = get_storage().path(key)
    if not path.is_file():
        raise HTTPException(404, "Image file is missing from storage.")
    media = img.content_type if kind == "original" else "image/png"
    return FileResponse(path, media_type=media, headers={"Cache-Control": "private, max-age=3600"})
