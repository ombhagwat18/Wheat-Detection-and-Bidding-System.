"""FastAPI application entry point. Run: uvicorn app.main:app (from backend/)."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .ai.registry import registry
from .api.routes import auth, inspections, market, system, users
from .core.config import get_settings
from .core.logging import setup_logging
from .database.session import SessionLocal
from .services.inspections import sync_model_versions

log = logging.getLogger("wheat.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    registry.load()
    try:
        with SessionLocal() as db:
            sync_model_versions(db)
    except Exception:
        log.exception("could not record model versions (is the database migrated?)")
    yield


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title=s.app_name, version="1.0.0", lifespan=lifespan,
                  description="Wheat kernel quality inspection. Classification gives one image-level label per "
                              "image; detection (when a model is configured) returns objects per image. "
                              "Neither output is a physical grain count or an official grade.",
                  docs_url="/docs", redoc_url="/redoc", openapi_url=f"{s.api_prefix}/openapi.json")
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origin_list, allow_credentials=False,
                       allow_methods=["GET", "POST", "PATCH", "DELETE"],
                       allow_headers=["Authorization", "Content-Type"],
                       expose_headers=["Content-Disposition"])

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        detail = exc.detail
        body = detail if isinstance(detail, dict) else {"message": detail}
        return JSONResponse({"detail": body}, status_code=exc.status_code, headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        errors = [{"loc": e.get("loc"), "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()]
        return JSONResponse({"detail": {"message": "Invalid request.", "errors": errors}}, status_code=422)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse({"detail": {"message": "Internal server error."}}, status_code=500)

    for r in (auth.router, users.router, inspections.router, system.router, market.router):
        app.include_router(r, prefix=s.api_prefix)
    return app


app = create_app()
