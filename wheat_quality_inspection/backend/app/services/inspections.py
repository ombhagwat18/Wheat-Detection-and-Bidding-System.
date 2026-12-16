"""Inspection workflow: validate → store original → run the selected model → persist → serialise."""
import hashlib
import logging
from datetime import datetime, timezone
from typing import List, Optional, Tuple

from fastapi import UploadFile
from sqlalchemy.orm import Session

from ..ai.detection import UNCLASSIFIED
from ..ai.registry import registry
from ..core.config import get_settings
from ..models import Detection, Inspection, InspectionImage, ModelVersion, Prediction, User
from .. import repositories as repo
from .. import schemas as S
from ..storage.local import get_storage
from .uploads import UploadError, validate_image_bytes

log = logging.getLogger("wheat.inspections")


class ModelUnavailable(RuntimeError):
    pass


def sync_model_versions(db: Session) -> None:
    """Record the loaded models in model_versions (metadata only; weights are never copied)."""
    if registry.classifier:
        i = registry.classifier.info
        repo.upsert_model_version(db, name=i.name, task=i.task, architecture=i.architecture, version=i.version,
                                  checkpoint_path=i.checkpoint_path, checkpoint_md5=i.checkpoint_md5,
                                  classes=i.classes, input_size=i.input_size, metrics=i.metrics, notes=i.notes)
    for det in (registry.detector, registry.grain_detector):
        if det and det.available:
            i = det.info
            repo.upsert_model_version(db, name=i.name, task=i.task, architecture=i.architecture, version=i.version,
                                      checkpoint_path=i.checkpoint_path, checkpoint_md5=i.checkpoint_md5,
                                      classes=i.classes, input_size=i.input_size, metrics=None, notes=None)
    db.commit()


def _active_model(db: Session, task: str) -> ModelVersion:
    from sqlalchemy import select
    mv = db.scalar(select(ModelVersion).where(ModelVersion.task == task, ModelVersion.is_active))
    if mv is None:
        sync_model_versions(db)
        mv = db.scalar(select(ModelVersion).where(ModelVersion.task == task, ModelVersion.is_active))
    if mv is None:
        raise ModelUnavailable(f"no active {task} model")
    return mv


def run_inspection(db: Session, user: User, files: List[UploadFile], mode: str, explain: bool,
                         sample_label: Optional[str], notes: Optional[str], ip: Optional[str]) -> Tuple[Inspection, List[int]]:
    """Returns the inspection and the HTTP-style status code of each failed image (413/415/400/500)."""
    s = get_settings()
    if mode == "classification" and registry.classifier is None:
        raise ModelUnavailable(f"Classification model is not loaded: {registry.classifier_error}")
    det = registry.detector_for(mode)
    if mode != "classification" and not (det and det.available):
        raise ModelUnavailable(det.info.reason if det else f"{mode} detector not initialised")
    mv = _active_model(db, mode)
    storage = get_storage()
    insp = Inspection(user_id=user.id, mode=mode, sample_label=sample_label, notes=notes, n_images=len(files))
    db.add(insp)
    db.flush()
    failed = 0
    error_codes: List[int] = []
    for f in files:
        name = (f.filename or "upload")[-255:]
        img_row = InspectionImage(inspection_id=insp.id, original_filename=name)
        db.add(img_row)
        # Sync on purpose: FastAPI runs it in a worker thread, so inference does not block the event loop.
        # Read at most one byte over the limit so oversized uploads are rejected without loading them fully.
        data = f.file.read(s.max_upload_bytes + 1)
        try:
            v = validate_image_bytes(data)
        except UploadError as e:
            img_row.status, img_row.error_message, img_row.size_bytes = "rejected", str(e), len(data)
            failed += 1
            error_codes.append(e.status_code)
            continue
        img_row.stored_path = storage.save("original", v.data, v.ext)
        img_row.content_type, img_row.width, img_row.height = v.content_type, v.width, v.height
        img_row.size_bytes, img_row.sha256 = len(v.data), hashlib.sha256(v.data).hexdigest()
        try:
            if mode == "classification":
                r = registry.classifier.predict(v.image, explain=explain)
                img_row.quality = r.quality
                if r.heatmap_png:
                    img_row.annotated_path = storage.save("annotated", r.heatmap_png, "png")
                db.add(Prediction(image=img_row, model_version_id=mv.id, label=r.label, confidence=r.confidence,
                                  probabilities=r.probabilities, uncertain=r.uncertain, inference_ms=r.inference_ms))
            else:
                r = det.predict(v.image)
                img_row.annotated_path = storage.save("annotated", r.annotated_png, "png")
                for o in r.objects:
                    db.add(Detection(image=img_row, model_version_id=mv.id, class_id=o.class_id,
                                     class_name=o.class_name, confidence=o.confidence, x1=o.box[0], y1=o.box[1],
                                     x2=o.box[2], y2=o.box[3], polygon=o.polygon, inference_ms=r.inference_ms))
                img_row.quality = {"detection_inference_ms": r.inference_ms, "n_objects_detected": len(r.objects),
                                   "detection_model_version_id": mv.id}
        except Exception as e:  # inference failure must not lose the rest of the batch
            log.exception("inference failed for image %s", name)
            img_row.status, img_row.error_message = "error", f"Inference failed: {type(e).__name__}"
            failed += 1
            error_codes.append(500)
    insp.status = "completed" if failed == 0 else ("failed" if failed == len(files) else "partial")
    insp.completed_at = datetime.now(timezone.utc)
    repo.audit(db, "inspection.create", user.id, "inspection", insp.id,
               {"mode": mode, "n_images": len(files), "failed": failed, "model_version": mv.version}, ip)
    db.commit()
    db.expire_all()  # reload relationships created in this request from the database
    return repo.get_inspection(db, insp.id), error_codes


# ---------- serialisation ----------
def _model_ref(mv: ModelVersion) -> S.ModelRef:
    return S.ModelRef(id=mv.id, name=mv.name, task=mv.task, architecture=mv.architecture, version=mv.version)


def image_url(image_id: int, kind: str) -> str:
    return f"{get_settings().api_prefix}/images/{image_id}/{kind}"


def serialise_image(img: InspectionImage) -> S.InspectionImageOut:
    out = S.InspectionImageOut(id=img.id, original_filename=img.original_filename, status=img.status,
                               error_message=img.error_message, width=img.width, height=img.height,
                               size_bytes=img.size_bytes,
                               original_image_url=image_url(img.id, "original") if img.stored_path else None)
    q = img.quality or {}
    if "warnings" in q:
        out.quality = S.ImageQualityOut(**{k: q[k] for k in S.ImageQualityOut.model_fields})
    if img.predictions:
        p = img.predictions[-1]
        out.classification = S.ClassificationOut(model=_model_ref(p.model_version), label=p.label,
                                                 confidence=p.confidence, probabilities=p.probabilities,
                                                 uncertain=p.uncertain, inference_ms=p.inference_ms)
        if img.annotated_path:
            out.heatmap_image_url = image_url(img.id, "annotated")
    if img.inspection.mode in ("detection", "grain") and img.status == "ok":
        counts: dict = {}
        for d in img.detections:
            counts[d.class_name] = counts.get(d.class_name, 0) + 1
        from sqlalchemy.orm import object_session
        mv_id = q.get("detection_model_version_id") or (img.detections[0].model_version_id if img.detections else None)
        mv = object_session(img).get(ModelVersion, mv_id) if mv_id else None
        if mv is not None:
            grain = img.inspection.mode == "grain"
            if not grain:
                note = S.DetectionOut.model_fields["note"].default
            elif set(counts) <= {UNCLASSIFIED}:
                note = ("Each box is one object found in the photo: a kernel or an impurity. Quality classes are "
                        "off because they were right on only half the kernels in testing. Counts are what is "
                        "visible in this photo, not the weight or grade of the lot.")
            else:
                note = ("Each box is one kernel found in the photo, with its predicted quality class. Counts are "
                        "kernels visible in this photo, not the weight or grade of the lot.")
            out.detection = S.DetectionOut(
                note=note,
                model=_model_ref(mv), counts=counts, total_objects=len(img.detections),
                inference_ms=q.get("detection_inference_ms", 0.0),
                annotated_image_url=image_url(img.id, "annotated") if img.annotated_path else None,
                objects=[S.DetectionBox(class_id=d.class_id, class_name=d.class_name, confidence=d.confidence,
                                        box=[d.x1, d.y1, d.x2, d.y2], polygon=d.polygon) for d in img.detections])
    return out


def serialise_inspection(insp: Inspection) -> S.InspectionOut:
    return S.InspectionOut(id=insp.id, mode=insp.mode, status=insp.status, source=insp.source,
                           sample_label=insp.sample_label, notes=insp.notes, n_images=insp.n_images,
                           created_at=insp.created_at, completed_at=insp.completed_at,
                           user=S.UserOut.model_validate(insp.user) if insp.user else None,
                           images=[serialise_image(i) for i in insp.images])


def summarise_inspection(insp: Inspection) -> S.InspectionSummaryOut:
    labels: dict = {}
    unc = objs = failed = 0
    for img in insp.images:
        if img.status != "ok":
            failed += 1
        for p in img.predictions:
            labels[p.label] = labels.get(p.label, 0) + 1
            unc += int(p.uncertain)
        objs += len(img.detections)
    return S.InspectionSummaryOut(id=insp.id, mode=insp.mode, status=insp.status, sample_label=insp.sample_label,
                                  n_images=insp.n_images, n_failed=failed, created_at=insp.created_at,
                                  user_email=insp.user.email if insp.user else None, labels=labels,
                                  n_uncertain=unc, n_objects=objs)


def can_view(user: User, insp: Inspection) -> bool:
    return user.role in ("admin", "viewer") or insp.user_id == user.id


def visible_user_filter(user: User) -> Optional[int]:
    """Inspectors see their own inspections; admins and viewers (read-only auditors) see all."""
    return None if user.role in ("admin", "viewer") else user.id


def split_files(files: List[UploadFile]) -> Tuple[bool, str]:
    s = get_settings()
    if not files:
        return False, "No files uploaded."
    if len(files) > s.max_files_per_request:
        return False, f"Too many files ({len(files)}); the limit is {s.max_files_per_request} per request."
    return True, ""
