"""Loads each model once per process and shares it between requests."""
import logging
from typing import Optional

from ..core.config import get_settings
from .classification import ClassificationService
from .detection import DetectionService

log = logging.getLogger("wheat.ai")


class ModelRegistry:
    def __init__(self):
        self.classifier: Optional[ClassificationService] = None
        self.classifier_error: Optional[str] = None
        self.detector: Optional[DetectionService] = None
        self.grain_detector: Optional[DetectionService] = None

    def load(self) -> None:
        s = get_settings()
        try:
            self.classifier = ClassificationService(s.classifier_checkpoint)
            log.info("classifier loaded: %s on %s", self.classifier.info.checkpoint_path, self.classifier.info.device)
        except Exception as e:
            self.classifier_error = f"{type(e).__name__}: {e}"
            log.exception("classifier failed to load")
        self.detector = DetectionService(s.detector_weights, s.detector_min_confidence)
        log.info("detector available=%s (%s)", self.detector.available, self.detector.info.reason)
        self.grain_detector = DetectionService(s.grain_detector_weights, s.grain_min_confidence, task="grain",
                                               weights_env="GRAIN_DETECTOR_WEIGHTS", tile=s.grain_tile_px,
                                               imgsz=s.grain_imgsz, report_classes=s.grain_report_classes)
        log.info("grain detector available=%s (%s)", self.grain_detector.available, self.grain_detector.info.reason)

    def detector_for(self, mode: str) -> Optional[DetectionService]:
        return {"detection": self.detector, "grain": self.grain_detector}.get(mode)


registry = ModelRegistry()
