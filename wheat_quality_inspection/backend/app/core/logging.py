import logging
import logging.handlers

from .config import get_settings


def setup_logging() -> None:
    s = get_settings()
    log_dir = s.resolve(s.log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger("wheat")
    if root.handlers:
        return
    root.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    fh = logging.handlers.RotatingFileHandler(log_dir / "backend.log", maxBytes=5_000_000, backupCount=3,
                                              encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    root.addHandler(fh)
    root.addHandler(sh)
