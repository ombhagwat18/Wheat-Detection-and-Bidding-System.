"""SQLAlchemy ORM models. All timestamps are timezone-aware (UTC)."""
from datetime import date, datetime
from typing import List, Optional

from sqlalchemy import (JSON, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint, func)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database.base import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")


def _ts(**kw):
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False, **kw)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    hashed_password: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(20), default="inspector")  # admin | inspector | viewer
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts(onupdate=func.now())
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    inspections: Mapped[List["Inspection"]] = relationship(back_populates="user")


class ModelVersion(Base):
    __tablename__ = "model_versions"
    __table_args__ = (UniqueConstraint("name", "version", name="uq_model_versions_name_version"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    task: Mapped[str] = mapped_column(String(20), index=True)  # classification | detection
    architecture: Mapped[str] = mapped_column(String(60))
    version: Mapped[str] = mapped_column(String(40))  # first 12 hex chars of the weights' MD5
    checkpoint_path: Mapped[str] = mapped_column(String(500))  # relative to project root, never served
    checkpoint_md5: Mapped[str] = mapped_column(String(32))
    classes: Mapped[list] = mapped_column(JSONType)
    input_size: Mapped[Optional[int]] = mapped_column(Integer)
    metrics: Mapped[Optional[dict]] = mapped_column(JSONType)
    notes: Mapped[Optional[str]] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _ts()


class Inspection(Base):
    """One inspection run: a set of images processed in one mode by one user or device."""
    __tablename__ = "inspections"
    __table_args__ = (Index("ix_inspections_user_created", "user_id", "created_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    mode: Mapped[str] = mapped_column(String(20), index=True)  # classification | detection
    status: Mapped[str] = mapped_column(String(20), default="completed")  # completed | partial | failed
    source: Mapped[str] = mapped_column(String(20), default="upload")  # upload | camera | machine (future)
    device_id: Mapped[Optional[str]] = mapped_column(String(100), index=True)  # future hardware
    sample_label: Mapped[Optional[str]] = mapped_column(String(200))
    notes: Mapped[Optional[str]] = mapped_column(Text)
    n_images: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = _ts(index=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    user: Mapped[Optional[User]] = relationship(back_populates="inspections")
    images: Mapped[List["InspectionImage"]] = relationship(back_populates="inspection", cascade="all, delete-orphan",
                                                           order_by="InspectionImage.id")
    sensor_readings: Mapped[List["SensorReading"]] = relationship(back_populates="inspection")


class InspectionImage(Base):
    __tablename__ = "inspection_images"
    id: Mapped[int] = mapped_column(primary_key=True)
    inspection_id: Mapped[int] = mapped_column(ForeignKey("inspections.id", ondelete="CASCADE"), index=True)
    original_filename: Mapped[str] = mapped_column(String(255))  # display only; never used as a path
    stored_path: Mapped[Optional[str]] = mapped_column(String(500))  # storage key, e.g. original/2026/12/<uuid>.jpg
    annotated_path: Mapped[Optional[str]] = mapped_column(String(500))
    content_type: Mapped[Optional[str]] = mapped_column(String(50))
    width: Mapped[Optional[int]] = mapped_column(Integer)
    height: Mapped[Optional[int]] = mapped_column(Integer)
    size_bytes: Mapped[Optional[int]] = mapped_column(Integer)
    sha256: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    quality: Mapped[Optional[dict]] = mapped_column(JSONType)  # brightness, sharpness, warnings, scene_ok ...
    status: Mapped[str] = mapped_column(String(20), default="ok")  # ok | rejected | error
    error_message: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()

    inspection: Mapped[Inspection] = relationship(back_populates="images")
    predictions: Mapped[List["Prediction"]] = relationship(back_populates="image", cascade="all, delete-orphan")
    detections: Mapped[List["Detection"]] = relationship(back_populates="image", cascade="all, delete-orphan")


class Prediction(Base):
    """Image-level classification result. One per image per classifier run."""
    __tablename__ = "predictions"
    id: Mapped[int] = mapped_column(primary_key=True)
    image_id: Mapped[int] = mapped_column(ForeignKey("inspection_images.id", ondelete="CASCADE"), index=True)
    model_version_id: Mapped[int] = mapped_column(ForeignKey("model_versions.id", ondelete="RESTRICT"), index=True)
    label: Mapped[str] = mapped_column(String(60), index=True)
    confidence: Mapped[float] = mapped_column(Float)
    probabilities: Mapped[dict] = mapped_column(JSONType)
    uncertain: Mapped[bool] = mapped_column(Boolean, index=True)
    inference_ms: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = _ts()

    image: Mapped[InspectionImage] = relationship(back_populates="predictions")
    model_version: Mapped[ModelVersion] = relationship()


class Detection(Base):
    """One object found by the detector. Kept separate from image-level predictions."""
    __tablename__ = "detections"
    id: Mapped[int] = mapped_column(primary_key=True)
    image_id: Mapped[int] = mapped_column(ForeignKey("inspection_images.id", ondelete="CASCADE"), index=True)
    model_version_id: Mapped[int] = mapped_column(ForeignKey("model_versions.id", ondelete="RESTRICT"), index=True)
    class_id: Mapped[int] = mapped_column(Integer)
    class_name: Mapped[str] = mapped_column(String(60), index=True)
    confidence: Mapped[float] = mapped_column(Float)
    x1: Mapped[float] = mapped_column(Float)  # pixel coordinates in the original image
    y1: Mapped[float] = mapped_column(Float)
    x2: Mapped[float] = mapped_column(Float)
    y2: Mapped[float] = mapped_column(Float)
    polygon: Mapped[Optional[list]] = mapped_column(JSONType)  # segmentation outline, if the model provides one
    inference_ms: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = _ts()

    image: Mapped[InspectionImage] = relationship(back_populates="detections")


class QualityReport(Base):
    __tablename__ = "quality_reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    period_start: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    filters: Mapped[Optional[dict]] = mapped_column(JSONType)
    summary: Mapped[dict] = mapped_column(JSONType)  # computed from the database at creation time
    pdf_path: Mapped[Optional[str]] = mapped_column(String(500))
    created_at: Mapped[datetime] = _ts(index=True)


class SensorReading(Base):
    """Reserved for future hardware (moisture meter, load cell, temperature/humidity, ...)."""
    __tablename__ = "sensor_readings"
    __table_args__ = (Index("ix_sensor_readings_device_time", "device_id", "recorded_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    inspection_id: Mapped[Optional[int]] = mapped_column(ForeignKey("inspections.id", ondelete="SET NULL"),
                                                         index=True)
    device_id: Mapped[str] = mapped_column(String(100))
    sensor_type: Mapped[str] = mapped_column(String(50), index=True)
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(20))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    extra: Mapped[Optional[dict]] = mapped_column(JSONType)
    created_at: Mapped[datetime] = _ts()

    inspection: Mapped[Optional[Inspection]] = relationship(back_populates="sensor_readings")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action: Mapped[str] = mapped_column(String(60), index=True)
    entity_type: Mapped[Optional[str]] = mapped_column(String(60))
    entity_id: Mapped[Optional[int]] = mapped_column(Integer)
    details: Mapped[Optional[dict]] = mapped_column(JSONType)
    ip_address: Mapped[Optional[str]] = mapped_column(String(45))
    created_at: Mapped[datetime] = _ts(index=True)


class MandiPrice(Base):
    """Cached daily APMC price record from data.gov.in (Agmarknet). Prices are Rs per quintal."""
    __tablename__ = "mandi_prices"
    __table_args__ = (UniqueConstraint("arrival_date", "state", "district", "market", "commodity", "variety", "grade",
                                       name="uq_mandi_prices_record"),
                      Index("ix_mandi_prices_commodity_date", "commodity", "arrival_date"))
    id: Mapped[int] = mapped_column(primary_key=True)
    arrival_date: Mapped[date] = mapped_column(Date)
    state: Mapped[str] = mapped_column(String(80))
    district: Mapped[str] = mapped_column(String(80))
    market: Mapped[str] = mapped_column(String(150))
    commodity: Mapped[str] = mapped_column(String(80))
    variety: Mapped[str] = mapped_column(String(80))
    grade: Mapped[str] = mapped_column(String(40))
    min_price: Mapped[Optional[float]] = mapped_column(Float)
    max_price: Mapped[Optional[float]] = mapped_column(Float)
    modal_price: Mapped[float] = mapped_column(Float)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
