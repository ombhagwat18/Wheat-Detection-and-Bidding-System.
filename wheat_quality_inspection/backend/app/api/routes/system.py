"""Dashboard, quality reports (JSON + PDF), model info, health, and sensor readings (future hardware)."""
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from ... import repositories as repo
from ... import schemas as S
from ...ai.registry import registry
from ...database.session import get_db
from ...models import QualityReport, SensorReading, User
from ...services import inspections as insp_svc
from ...services import stats
from ...storage.local import get_storage
from ..deps import client_ip, get_current_user, require_admin, require_writer

router = APIRouter()


# ---------- dashboard ----------
@router.get("/dashboard", response_model=S.DashboardOut, tags=["dashboard"])
def dashboard(days: int = Query(30, ge=1, le=365), user: User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    """Statistics computed from stored inspections. Inspectors see their own data; admins and viewers see all."""
    uid = insp_svc.visible_user_filter(user)
    summ = stats.compute_summary(db, uid)
    recent, _ = repo.search_inspections(db, 1, 8, user_id=uid)
    return S.DashboardOut(**summ, recent=[insp_svc.summarise_inspection(r) for r in recent],
                          daily=stats.daily_counts(db, uid, days), scope="own" if uid else "all")


# ---------- reports ----------
@router.post("/reports", response_model=S.ReportOut, status_code=201, tags=["reports"])
def create_report(body: S.ReportCreate, request: Request, user: User = Depends(require_writer),
                  db: Session = Depends(get_db)):
    if body.period_start and body.period_end and body.period_start > body.period_end:
        raise HTTPException(400, "period_start must be before period_end.")
    uid = insp_svc.visible_user_filter(user)
    summ = stats.compute_summary(db, uid, body.period_start, body.period_end, body.mode)
    filters = {"mode": body.mode, "scope": "own" if uid else "all"}
    rep = QualityReport(created_by=user.id, title=body.title.strip(), period_start=body.period_start,
                        period_end=body.period_end, filters=filters, summary=summ)
    db.add(rep)
    db.flush()
    pdf = stats.render_pdf(rep.title, summ, {**filters, "from": body.period_start, "to": body.period_end},
                           datetime.now(timezone.utc), user.email)
    rep.pdf_path = get_storage().save("reports", pdf, "pdf")
    repo.audit(db, "report.create", user.id, "quality_report", rep.id, filters, client_ip(request))
    db.commit()
    db.refresh(rep)
    return rep


@router.get("/reports", response_model=List[S.ReportOut], tags=["reports"])
def list_reports(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return repo.list_reports(db, insp_svc.visible_user_filter(user))


def _report_for(db: Session, user: User, report_id: int) -> QualityReport:
    rep = db.get(QualityReport, report_id)
    uid = insp_svc.visible_user_filter(user)
    if rep is None or (uid is not None and rep.created_by != uid):
        raise HTTPException(404, "Report not found.")
    return rep


@router.get("/reports/{report_id}", response_model=S.ReportOut, tags=["reports"])
def get_report(report_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _report_for(db, user, report_id)


@router.get("/reports/{report_id}/pdf", tags=["reports"], response_class=Response,
            responses={200: {"content": {"application/pdf": {}}}})
def report_pdf(report_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rep = _report_for(db, user, report_id)
    if not rep.pdf_path:
        raise HTTPException(404, "No PDF stored for this report.")
    try:
        data = get_storage().read(rep.pdf_path)
    except FileNotFoundError:
        raise HTTPException(404, "PDF file is missing from storage.")
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="quality_report_{rep.id}.pdf"'})


# ---------- models ----------
@router.get("/models", response_model=List[S.ModelVersionOut], tags=["models"])
def list_models(_: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Registered model versions. File paths of the weights are not exposed."""
    return repo.list_model_versions(db)


@router.get("/models/status", tags=["models"])
def model_status(_: User = Depends(get_current_user)):
    c, d = registry.classifier, registry.detector
    return {
        "classification": {"available": c is not None, "error": registry.classifier_error,
                           **({"name": c.info.name, "version": c.info.version, "architecture": c.info.architecture,
                               "classes": c.info.classes, "input_size": c.info.input_size,
                               "device": c.info.device, "min_confidence": c.info.min_confidence} if c else {})},
        "detection": _det_status(d),
        "grain": _det_status(registry.grain_detector),
    }


def _det_status(d):
    return {"available": bool(d and d.available), "reason": d.info.reason if d else "not initialised",
            **({"name": d.info.name, "version": d.info.version, "classes": d.info.classes}
               if d and d.available else {})}


@router.post("/models/reload", tags=["models"])
def reload_models(request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Reload model weights from the paths configured in the environment."""
    registry.load()
    insp_svc.sync_model_versions(db)
    repo.audit(db, "models.reload", admin.id, ip=client_ip(request))
    db.commit()
    return model_status(admin)


# ---------- health ----------
@router.get("/health", tags=["system"])
def health(db: Session = Depends(get_db)):
    """Liveness and readiness. No authentication; reveals no paths or credentials."""
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    clf = registry.classifier is not None
    det = bool(registry.detector and registry.detector.available)
    return {"status": "ok" if db_ok and clf else "degraded", "database": db_ok,
            "classification_model": clf, "detection_model": det,
            "time": datetime.now(timezone.utc).isoformat()}


# ---------- sensors (future hardware; storage only, no device control) ----------
@router.post("/sensor-readings", response_model=S.SensorReadingOut, status_code=201, tags=["sensors"])
def add_reading(body: S.SensorReadingIn, user: User = Depends(require_writer), db: Session = Depends(get_db)):
    if body.inspection_id is not None:
        insp = repo.get_inspection(db, body.inspection_id)
        if insp is None or not insp_svc.can_view(user, insp):
            raise HTTPException(404, "Inspection not found.")
    r = SensorReading(**body.model_dump())
    db.add(r)
    db.commit()
    db.refresh(r)
    return r


@router.get("/sensor-readings", response_model=List[S.SensorReadingOut], tags=["sensors"])
def list_readings(device_id: Optional[str] = Query(None, max_length=100), limit: int = Query(100, ge=1, le=1000),
                  _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return repo.list_sensor_readings(db, device_id, limit)
