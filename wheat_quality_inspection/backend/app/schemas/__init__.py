from datetime import datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field

Role = Literal["admin", "inspector", "viewer"]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True, protected_namespaces=())


# ---------- auth / users ----------
class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=72)  # bcrypt uses at most 72 bytes


class UserOut(ORM):
    id: int
    email: str
    full_name: str
    role: Role
    is_active: bool
    created_at: datetime
    last_login_at: Optional[datetime] = None


class UserUpdate(BaseModel):
    full_name: Optional[str] = Field(None, min_length=1, max_length=120)
    password: Optional[str] = Field(None, min_length=8, max_length=72)


class AdminUserUpdate(BaseModel):
    role: Optional[Role] = None
    is_active: Optional[bool] = None


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


# ---------- AI results ----------
class ModelRef(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    id: int
    name: str
    task: str
    architecture: str
    version: str


class ClassificationOut(BaseModel):
    """Image-level result: one label for the whole image (one kernel per image)."""
    kind: Literal["classification"] = "classification"
    model: ModelRef
    label: str
    confidence: float
    probabilities: Dict[str, float]
    uncertain: bool
    inference_ms: float
    note: str = "Image-level classification of one kernel. Not a grain count."


class DetectionBox(BaseModel):
    class_id: int
    class_name: str
    confidence: float
    box: List[float]
    polygon: Optional[List[List[float]]] = None


class DetectionOut(BaseModel):
    """Object-level result: boxes found in this image."""
    kind: Literal["detection"] = "detection"
    model: ModelRef
    objects: List[DetectionBox]
    counts: Dict[str, int]
    total_objects: int
    inference_ms: float
    annotated_image_url: Optional[str]
    note: str = "Counts are objects detected in this image, not physical grain counts of a sample."


class ImageQualityOut(BaseModel):
    brightness: float
    contrast: float
    sharpness: float
    n_objects: int
    foreground: float
    border_spread: float
    scene_ok: bool
    warnings: List[str]


class InspectionImageOut(BaseModel):
    id: int
    original_filename: str
    status: str
    error_message: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    size_bytes: Optional[int] = None
    original_image_url: Optional[str] = None
    heatmap_image_url: Optional[str] = None
    quality: Optional[ImageQualityOut] = None
    classification: Optional[ClassificationOut] = None
    detection: Optional[DetectionOut] = None


class InspectionOut(BaseModel):
    id: int
    mode: str
    status: str
    source: str
    sample_label: Optional[str]
    notes: Optional[str]
    n_images: int
    created_at: datetime
    completed_at: Optional[datetime]
    user: Optional[UserOut]
    images: List[InspectionImageOut]


class InspectionSummaryOut(BaseModel):
    id: int
    mode: str
    status: str
    sample_label: Optional[str]
    n_images: int
    n_failed: int
    created_at: datetime
    user_email: Optional[str]
    labels: Dict[str, int]  # classification labels in this inspection
    n_uncertain: int
    n_objects: int  # detection objects (0 for classification runs)


class Page(BaseModel):
    items: list
    total: int
    page: int
    page_size: int


class InspectionPage(Page):
    items: List[InspectionSummaryOut]


# ---------- reports / dashboard ----------
class SummaryOut(BaseModel):
    total_inspections: int
    total_images: int
    images_by_status: Dict[str, int]
    images_classified: int
    images_failed: int
    uncertain: int
    label_counts: Dict[str, int]  # images, confident predictions only
    label_counts_all: Dict[str, int]
    mean_confidence: Optional[float]
    images_with_quality_warnings: int
    detection_inspections: int
    detection_objects: int
    detection_counts: Dict[str, int]
    models_used: List[dict]
    note: str


class DashboardOut(SummaryOut):
    recent: List[InspectionSummaryOut]
    daily: List[dict]
    scope: Literal["all", "own"]


class ReportCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    period_start: Optional[datetime] = None
    period_end: Optional[datetime] = None
    mode: Optional[Literal["classification", "detection", "grain"]] = None


class ReportOut(ORM):
    id: int
    title: str
    period_start: Optional[datetime]
    period_end: Optional[datetime]
    filters: Optional[dict]
    summary: SummaryOut
    created_at: datetime
    created_by: Optional[int]


# ---------- models / system ----------
class ModelVersionOut(ORM):
    id: int
    name: str
    task: str
    architecture: str
    version: str
    checkpoint_md5: str
    classes: list
    input_size: Optional[int]
    metrics: Optional[dict]
    notes: Optional[str]
    is_active: bool
    created_at: datetime


class SensorReadingIn(BaseModel):
    device_id: str = Field(min_length=1, max_length=100)
    sensor_type: str = Field(min_length=1, max_length=50)
    value: float
    unit: str = Field(min_length=1, max_length=20)
    recorded_at: datetime
    inspection_id: Optional[int] = None
    extra: Optional[dict] = None


class SensorReadingOut(ORM, SensorReadingIn):
    id: int
    created_at: datetime


class AuditLogOut(ORM):
    id: int
    user_id: Optional[int]
    action: str
    entity_type: Optional[str]
    entity_id: Optional[int]
    details: Optional[dict]
    ip_address: Optional[str]
    created_at: datetime
