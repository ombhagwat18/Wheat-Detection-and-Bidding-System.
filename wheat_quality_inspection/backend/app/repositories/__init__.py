"""Database access. All queries go through SQLAlchemy with bound parameters."""
from datetime import datetime
from typing import Optional, Sequence, Tuple

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..models import (AuditLog, Detection, Inspection, InspectionImage, ModelVersion, Prediction, QualityReport,
                      SensorReading, User)


# ---------- users ----------
def get_user(db: Session, user_id: int) -> Optional[User]:
    return db.get(User, user_id)


def get_user_by_email(db: Session, email: str) -> Optional[User]:
    return db.scalar(select(User).where(func.lower(User.email) == email.lower()))


def count_users(db: Session) -> int:
    return db.scalar(select(func.count(User.id))) or 0


def list_users(db: Session) -> Sequence[User]:
    return db.scalars(select(User).order_by(User.id)).all()


# ---------- model versions ----------
def upsert_model_version(db: Session, *, name, task, architecture, version, checkpoint_path, checkpoint_md5,
                         classes, input_size, metrics, notes) -> ModelVersion:
    mv = db.scalar(select(ModelVersion).where(ModelVersion.name == name, ModelVersion.version == version))
    if mv is None:
        mv = ModelVersion(name=name, task=task, architecture=architecture, version=version)
        db.add(mv)
    mv.checkpoint_path, mv.checkpoint_md5, mv.classes = checkpoint_path, checkpoint_md5, classes
    mv.input_size, mv.metrics, mv.notes = input_size, metrics, notes
    for other in db.scalars(select(ModelVersion).where(ModelVersion.task == task, ModelVersion.is_active)):
        other.is_active = False
    mv.is_active = True
    db.flush()
    return mv


def list_model_versions(db: Session) -> Sequence[ModelVersion]:
    return db.scalars(select(ModelVersion).order_by(ModelVersion.task, ModelVersion.created_at.desc())).all()


# ---------- inspections ----------
def _inspection_filters(q: Select, *, user_id=None, mode=None, label=None, search=None,
                        date_from: Optional[datetime] = None, date_to: Optional[datetime] = None,
                        uncertain: Optional[bool] = None) -> Select:
    if user_id is not None:
        q = q.where(Inspection.user_id == user_id)
    if mode:
        q = q.where(Inspection.mode == mode)
    if date_from:
        q = q.where(Inspection.created_at >= date_from)
    if date_to:
        q = q.where(Inspection.created_at <= date_to)
    if label or uncertain is not None:
        sub = select(InspectionImage.inspection_id).join(Prediction)
        if label:
            sub = sub.where(Prediction.label == label)
        if uncertain is not None:
            sub = sub.where(Prediction.uncertain == uncertain)
        q = q.where(Inspection.id.in_(sub))
    if search:
        like = f"%{search.replace('%', '').replace('_', '')}%"
        files = select(InspectionImage.inspection_id).where(InspectionImage.original_filename.ilike(like))
        q = q.where(or_(Inspection.sample_label.ilike(like), Inspection.notes.ilike(like), Inspection.id.in_(files)))
    return q


def search_inspections(db: Session, page: int, page_size: int, **filters) -> Tuple[Sequence[Inspection], int]:
    base = _inspection_filters(select(Inspection), **filters)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(base.options(selectinload(Inspection.user),
                                   selectinload(Inspection.images).selectinload(InspectionImage.predictions),
                                   selectinload(Inspection.images).selectinload(InspectionImage.detections))
                      .order_by(Inspection.created_at.desc(), Inspection.id.desc())
                      .offset((page - 1) * page_size).limit(page_size)).all()
    return rows, total


def get_inspection(db: Session, inspection_id: int) -> Optional[Inspection]:
    return db.scalar(select(Inspection).where(Inspection.id == inspection_id).options(
        selectinload(Inspection.user),
        selectinload(Inspection.images).selectinload(InspectionImage.predictions).selectinload(Prediction.model_version),
        selectinload(Inspection.images).selectinload(InspectionImage.detections)))


def get_image(db: Session, image_id: int) -> Optional[InspectionImage]:
    return db.scalar(select(InspectionImage).where(InspectionImage.id == image_id)
                     .options(selectinload(InspectionImage.inspection)))


def export_rows(db: Session, **filters):
    """One row per image prediction / detection, for CSV export."""
    ids = _inspection_filters(select(Inspection.id), **filters)
    pred = db.execute(
        select(Inspection.id, Inspection.created_at, Inspection.mode, Inspection.sample_label, User.email,
               InspectionImage.id, InspectionImage.original_filename, InspectionImage.status,
               InspectionImage.quality, Prediction.label, Prediction.confidence, Prediction.uncertain,
               Prediction.probabilities, Prediction.inference_ms, ModelVersion.name, ModelVersion.version)
        .join(InspectionImage, InspectionImage.inspection_id == Inspection.id)
        .outerjoin(User, User.id == Inspection.user_id)
        .outerjoin(Prediction, Prediction.image_id == InspectionImage.id)
        .outerjoin(ModelVersion, ModelVersion.id == Prediction.model_version_id)
        .where(Inspection.id.in_(ids)).order_by(Inspection.id.desc(), InspectionImage.id)).all()
    det = db.execute(
        select(InspectionImage.id, Detection.class_name, func.count(Detection.id))
        .join(Detection).join(Inspection).where(Inspection.id.in_(ids))
        .group_by(InspectionImage.id, Detection.class_name)).all()
    return pred, det


# ---------- audit ----------
def audit(db: Session, action: str, user_id: Optional[int] = None, entity_type: Optional[str] = None,
          entity_id: Optional[int] = None, details: Optional[dict] = None, ip: Optional[str] = None) -> None:
    db.add(AuditLog(user_id=user_id, action=action, entity_type=entity_type, entity_id=entity_id,
                    details=details, ip_address=ip))


def list_audit(db: Session, limit: int = 200) -> Sequence[AuditLog]:
    return db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)).all()


# ---------- reports / sensors ----------
def list_reports(db: Session, user_id: Optional[int] = None) -> Sequence[QualityReport]:
    q = select(QualityReport).order_by(QualityReport.created_at.desc())
    if user_id is not None:
        q = q.where(QualityReport.created_by == user_id)
    return db.scalars(q).all()


def list_sensor_readings(db: Session, device_id: Optional[str], limit: int) -> Sequence[SensorReading]:
    q = select(SensorReading).order_by(SensorReading.recorded_at.desc()).limit(limit)
    if device_id:
        q = q.where(SensorReading.device_id == device_id)
    return db.scalars(q).all()
