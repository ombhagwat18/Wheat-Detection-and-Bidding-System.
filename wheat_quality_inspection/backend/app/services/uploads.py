"""Upload validation: size, real image content (not the extension), pixel count."""
import io
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

from ..core.config import get_settings

ALLOWED_FORMATS = {"JPEG": ("jpg", "image/jpeg"), "PNG": ("png", "image/png"),
                   "BMP": ("bmp", "image/bmp"), "WEBP": ("webp", "image/webp")}


class UploadError(ValueError):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


@dataclass
class ValidatedImage:
    image: Image.Image  # RGB, EXIF rotation applied
    data: bytes
    ext: str
    content_type: str
    width: int
    height: int


def validate_image_bytes(data: bytes) -> ValidatedImage:
    s = get_settings()
    if not data:
        raise UploadError("Empty file.")
    if len(data) > s.max_upload_bytes:
        raise UploadError(f"File is larger than {s.max_upload_mb:g} MB.", 413)
    max_px = int(s.max_image_megapixels * 1_000_000)
    Image.MAX_IMAGE_PIXELS = max_px * 2  # PIL raises DecompressionBombError beyond this
    try:
        with Image.open(io.BytesIO(data)) as probe:
            fmt = probe.format
            w, h = probe.size
            probe.verify()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as e:
        raise UploadError(f"Not a readable image ({type(e).__name__}).", 415 if isinstance(e, UnidentifiedImageError) else 400)
    if fmt not in ALLOWED_FORMATS:
        raise UploadError(f"Unsupported image format {fmt}. Allowed: JPEG, PNG, BMP, WEBP.", 415)
    if w * h > max_px:
        raise UploadError(f"Image is {w * h / 1e6:.1f} MP; the limit is {s.max_image_megapixels:g} MP.", 413)
    try:
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    except Exception as e:  # truncated or corrupt pixel data
        raise UploadError(f"Image data is corrupt ({type(e).__name__}).")
    ext, ctype = ALLOWED_FORMATS[fmt]
    return ValidatedImage(img, data, ext, ctype, img.width, img.height)
