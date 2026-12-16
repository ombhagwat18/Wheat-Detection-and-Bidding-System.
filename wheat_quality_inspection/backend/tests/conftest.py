"""Test setup: a dedicated PostgreSQL database (<POSTGRES_DB>_test), migrated with Alembic, and a
temporary storage directory. The real database and storage are never touched.
"""
import io
import os
import shutil
import tempfile
from pathlib import Path

import pytest

# Configure the environment before any app module reads settings.
_TMP = Path(tempfile.mkdtemp(prefix="wheat_test_"))
os.environ["STORAGE_DIR"] = str(_TMP / "storage")
os.environ["LOG_DIR"] = str(_TMP / "logs")
# Tests start with no detection models, whatever the developer .env points at.
os.environ["DETECTOR_WEIGHTS"] = ""
os.environ["GRAIN_DETECTOR_WEIGHTS"] = ""

from app.core.config import get_settings  # noqa: E402

_base = get_settings()
TEST_DB = f"{_base.postgres_db}_test"
os.environ["POSTGRES_DB"] = TEST_DB
get_settings.cache_clear()

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import URL  # noqa: E402


def _admin_url() -> URL:
    s = get_settings()
    return URL.create("postgresql+psycopg", username=s.postgres_user, password=s.postgres_password,
                      host=s.postgres_host, port=s.postgres_port, database="postgres")


def _recreate_test_db():
    eng = create_engine(_admin_url(), isolation_level="AUTOCOMMIT")
    with eng.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{TEST_DB}" WITH (FORCE)'))
        c.execute(text(f'CREATE DATABASE "{TEST_DB}"'))
    eng.dispose()


_recreate_test_db()

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402

_cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
_cfg.attributes["url"] = get_settings().database_url
command.upgrade(_cfg, "head")

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app.main import app  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:  # runs lifespan: loads models, records model versions
        yield c
    shutil.rmtree(_TMP, ignore_errors=True)


@pytest.fixture(scope="session")
def tokens(client):
    """admin = first registered user; inspector and viewer created afterwards."""
    out = {}
    for name in ("admin", "inspector", "viewer", "inspector2"):
        r = client.post("/api/v1/auth/register", json={"email": f"{name}@example.com", "full_name": name.title(),
                                                        "password": f"{name}-Passw0rd"})
        assert r.status_code == 201, r.text
        out[name + "_id"] = r.json()["id"]
    for name in ("admin", "inspector", "viewer", "inspector2"):
        r = client.post("/api/v1/auth/login", json={"email": f"{name}@example.com", "password": f"{name}-Passw0rd"})
        assert r.status_code == 200, r.text
        out[name] = r.json()["access_token"]
    r = client.patch(f"/api/v1/admin/users/{out['viewer_id']}", json={"role": "viewer"},
                     headers={"Authorization": f"Bearer {out['admin']}"})
    assert r.status_code == 200, r.text
    return out


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def dataset_image(split="test", n=1):
    """Real WheatVision test images (read-only), listed from split.csv if present, else by globbing."""
    root = Path(r"D:\project\WheatVision  A Dataset of Wheat Seed Quality Asses\dataset") / split / "images"
    files = sorted(p for p in root.rglob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
    if not files:
        pytest.skip("dataset images not available")
    return files[:n]


def png_bytes(size=(256, 256), color=(200, 180, 120)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()
