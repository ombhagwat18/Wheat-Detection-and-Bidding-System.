"""Settings loaded from environment variables and the project-root .env file."""
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

# backend/app/core/config.py -> project root is three levels up from app/
PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Wheat Quality Inspection API"
    api_prefix: str = "/api/v1"

    postgres_user: str
    postgres_password: str
    postgres_db: str = "wheat_quality"
    postgres_host: str = "localhost"
    postgres_port: int = 5432

    jwt_secret: str = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 120
    cors_origins: str = "http://localhost:5173"
    registration_default_role: str = "inspector"

    classifier_checkpoint: str = "models/mobilenet_v3_small_320/best.pt"
    detector_weights: str = ""
    detector_min_confidence: float = 0.25
    # Multi-grain tray detector (GrainDet, CC BY-NC-SA: non-commercial). Empty disables grain mode.
    grain_detector_weights: str = ""
    grain_min_confidence: float = 0.3
    grain_tile_px: int = 1500
    grain_imgsz: int = 1024
    # Off: boxes and counts only. The quality classes scored 50% on test photos from new capture days.
    grain_report_classes: bool = False

    storage_dir: str = "storage"
    log_dir: str = "logs"
    max_upload_mb: float = 25  # raw tray photos (20 MP PNG) are 8-15 MB
    max_image_megapixels: float = 40
    max_files_per_request: int = 20

    # data.gov.in Open Government Data API key (free). Empty disables the Market page data.
    mandi_api_key: str = ""
    mandi_refresh_minutes: int = 180

    @property
    def database_url(self) -> URL:
        # URL.create escapes the password, so special characters are safe.
        return URL.create("postgresql+psycopg", username=self.postgres_user, password=self.postgres_password,
                          host=self.postgres_host, port=self.postgres_port, database=self.postgres_db)

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def resolve(self, p: str) -> Path:
        path = Path(p)
        return path if path.is_absolute() else PROJECT_ROOT / path

    @property
    def max_upload_bytes(self) -> int:
        return int(self.max_upload_mb * 1024 * 1024)


@lru_cache
def get_settings() -> Settings:
    return Settings()
