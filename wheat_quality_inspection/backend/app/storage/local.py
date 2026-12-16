"""Image storage behind a small interface, so cloud object storage can replace local disk later.

Keys look like "original/2026/12/<uuid>.jpg". User-supplied file names are never used in paths.
"""
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from ..core.config import get_settings

KINDS = ("original", "annotated", "reports")


class Storage(Protocol):
    def save(self, kind: str, data: bytes, ext: str) -> str: ...
    def read(self, key: str) -> bytes: ...
    def path(self, key: str) -> Path: ...
    def delete(self, key: str) -> None: ...


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root.resolve()
        for k in KINDS:
            (self.root / k).mkdir(parents=True, exist_ok=True)

    def _safe(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root not in p.parents or p.parts[len(self.root.parts)] not in KINDS:
            raise ValueError("invalid storage key")
        return p

    def save(self, kind: str, data: bytes, ext: str) -> str:
        if kind not in KINDS or not ext.isalnum():
            raise ValueError("invalid kind or extension")
        now = datetime.now(timezone.utc)
        key = f"{kind}/{now:%Y}/{now:%m}/{uuid.uuid4().hex}.{ext.lower()}"
        p = self._safe(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return key

    def read(self, key: str) -> bytes:
        return self._safe(key).read_bytes()

    def path(self, key: str) -> Path:
        return self._safe(key)

    def delete(self, key: str) -> None:
        p = self._safe(key)
        if p.is_file():
            p.unlink()


_storage = None


def get_storage() -> Storage:
    global _storage
    if _storage is None:
        s = get_settings()
        _storage = LocalStorage(s.resolve(s.storage_dir))
    return _storage
