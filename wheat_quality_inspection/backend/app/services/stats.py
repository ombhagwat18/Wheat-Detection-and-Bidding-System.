"""Aggregate statistics computed from the database (dashboard and quality reports).

Every number here is a count of stored images, predictions or detected objects. Nothing is
hard-coded, and no official grade is assigned: no grading thresholds have been defined.
"""
import io
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import Date, cast, func, select
from sqlalchemy.orm import Session

from ..models import Detection, Inspection, InspectionImage, ModelVersion, Prediction


def _scope(q, user_id: Optional[int], date_from=None, date_to=None, mode=None):
    if user_id is not None:
        q = q.where(Inspection.user_id == user_id)
    if date_from:
        q = q.where(Inspection.created_at >= date_from)
    if date_to:
        q = q.where(Inspection.created_at <= date_to)
    if mode:
        q = q.where(Inspection.mode == mode)
    return q


def compute_summary(db: Session, user_id: Optional[int] = None, date_from: Optional[datetime] = None,
                    date_to: Optional[datetime] = None, mode: Optional[str] = None) -> dict:
    sc = lambda q: _scope(q, user_id, date_from, date_to, mode)  # noqa: E731
    n_insp = db.scalar(sc(select(func.count(Inspection.id)))) or 0
    img_status = dict(db.execute(sc(select(InspectionImage.status, func.count(InspectionImage.id))
                                    .join(Inspection)).group_by(InspectionImage.status)).all())
    pred_base = select(Prediction.label, Prediction.uncertain, func.count(Prediction.id)) \
        .join(InspectionImage, Prediction.image_id == InspectionImage.id).join(Inspection)
    by_label_unc = db.execute(sc(pred_base).group_by(Prediction.label, Prediction.uncertain)).all()
    label_all: dict = {}
    label_conf: dict = {}
    uncertain = 0
    for lab, unc, n in by_label_unc:
        label_all[lab] = label_all.get(lab, 0) + n
        if unc:
            uncertain += n
        else:
            label_conf[lab] = label_conf.get(lab, 0) + n
    n_pred = sum(label_all.values())
    avg_conf = db.scalar(sc(select(func.avg(Prediction.confidence))
                            .join(InspectionImage, Prediction.image_id == InspectionImage.id).join(Inspection)))
    det_insp = db.scalar(_scope(select(func.count(Inspection.id)).where(Inspection.mode.in_(("detection", "grain"))),
                                user_id, date_from, date_to)) or 0
    det_counts = dict(db.execute(sc(select(Detection.class_name, func.count(Detection.id))
                                    .join(InspectionImage, Detection.image_id == InspectionImage.id)
                                    .join(Inspection)).group_by(Detection.class_name)).all())
    models_used = [{"name": n, "version": v, "task": t, "predictions": c} for n, v, t, c in db.execute(
        sc(select(ModelVersion.name, ModelVersion.version, ModelVersion.task, func.count(Prediction.id))
           .join(Prediction, Prediction.model_version_id == ModelVersion.id)
           .join(InspectionImage, Prediction.image_id == InspectionImage.id).join(Inspection))
        .group_by(ModelVersion.name, ModelVersion.version, ModelVersion.task)).all()]
    warn_imgs = 0
    for (q,) in db.execute(sc(select(InspectionImage.quality).join(Inspection)
                              .where(InspectionImage.quality.is_not(None)))):
        if q and q.get("warnings"):
            warn_imgs += 1
    return {
        "total_inspections": n_insp,
        "total_images": sum(img_status.values()),
        "images_by_status": img_status,
        "images_classified": n_pred,
        "images_failed": img_status.get("rejected", 0) + img_status.get("error", 0),
        "uncertain": uncertain,
        "label_counts": label_conf,
        "label_counts_all": label_all,
        "mean_confidence": round(float(avg_conf), 4) if avg_conf is not None else None,
        "images_with_quality_warnings": warn_imgs,
        "detection_inspections": det_insp,
        "detection_objects": sum(det_counts.values()),
        "detection_counts": det_counts,
        "models_used": models_used,
        "note": "Counts are images (classification) or detected objects (detection), not physical grain counts. "
                "No official grade is assigned.",
    }


def daily_counts(db: Session, user_id: Optional[int], days: int = 30) -> list:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    day = cast(Inspection.created_at, Date)
    rows = db.execute(_scope(select(day, Prediction.label, func.count(Prediction.id))
                             .join(InspectionImage, Inspection.id == InspectionImage.inspection_id)
                             .join(Prediction, Prediction.image_id == InspectionImage.id), user_id, since)
                      .group_by(day, Prediction.label).order_by(day)).all()
    out: dict = {}
    for d, lab, n in rows:
        out.setdefault(d.isoformat(), {"date": d.isoformat()})[lab] = n
    return list(out.values())


# ---------- PDF ----------
def render_pdf(title: str, summary: dict, filters: dict, created_at: datetime, author: str) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=16 * mm, title=title)
    st = getSampleStyleSheet()
    story = [Paragraph(escape(title), st["Title"]),
             Paragraph(f"Generated {created_at:%Y-%m-%d %H:%M UTC} by {escape(author)}", st["Normal"]),
             Paragraph("Filters: " + escape(", ".join(f"{k}={v}" for k, v in filters.items() if v) or "none"),
                       st["Normal"]), Spacer(1, 8)]

    def table(rows, widths=None):
        t = Table(rows, colWidths=widths, hAlign="LEFT")
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2f4f3a")),
                               ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                               ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#b8b8b8")),
                               ("FONTSIZE", (0, 0), (-1, -1), 9), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        return t

    s = summary
    story += [Paragraph("Overview", st["Heading2"]), table([
        ["Measure", "Value"],
        ["Inspections", s["total_inspections"]], ["Images received", s["total_images"]],
        ["Images classified", s["images_classified"]], ["Images rejected or failed", s["images_failed"]],
        ["Uncertain predictions", s["uncertain"]],
        ["Mean confidence", "-" if s["mean_confidence"] is None else f"{s['mean_confidence']:.3f}"],
        ["Images with quality warnings", s["images_with_quality_warnings"]],
        ["Detection inspections", s["detection_inspections"]], ["Detected objects", s["detection_objects"]],
    ], [80 * mm, 50 * mm])]
    labels = sorted(s["label_counts_all"])
    if labels:
        tot = max(1, s["images_classified"])
        story += [Spacer(1, 8), Paragraph("Classification results (images)", st["Heading2"]), table(
            [["Label", "All predictions", "Share", "Confident only"]] +
            [[l, s["label_counts_all"][l], f"{100 * s['label_counts_all'][l] / tot:.1f}%",
              s["label_counts"].get(l, 0)] for l in labels])]
    if s["detection_counts"]:
        story += [Spacer(1, 8), Paragraph("Detection results (objects)", st["Heading2"]), table(
            [["Class", "Objects"]] + [[k, v] for k, v in sorted(s["detection_counts"].items())])]
    if s["models_used"]:
        story += [Spacer(1, 8), Paragraph("Models used", st["Heading2"]), table(
            [["Model", "Version", "Task", "Predictions"]] +
            [[m["name"], m["version"], m["task"], m["predictions"]] for m in s["models_used"]])]
    story += [Spacer(1, 12), Paragraph(escape(s["note"]), st["Italic"]),
              Paragraph("Predictions come from a model evaluated on the WheatVision test split. It has not been "
                        "validated on real-world photographs taken outside that dataset.", st["Italic"])]
    doc.build(story)
    return buf.getvalue()
