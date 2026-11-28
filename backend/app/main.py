"""FastAPI application entry point."""

from __future__ import annotations

import logging
import mimetypes
import secrets
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .ai import get_ai_provider
from .config import get_settings
from .db import SessionLocal, init_db
from .frontend import mount_frontend
from .routers import (
    accounts,
    activity,
    memories,
    onboarding,
    profiles,
    reports,
    rooms,
    safety,
    sessions,
)

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
logger = logging.getLogger("harmony")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    # Settings already refuse a placeholder key in production; this is a second
    # gate in case a future code path builds Settings differently.
    if settings.is_production and settings.uses_development_secret:
        raise RuntimeError("Refusing to start: HARMONY_SECRET_KEY is a development value")
    if settings.uses_development_secret:
        logger.warning(
            "Using the built-in development signing key (HARMONY_ENV=%s). "
            "Never use it for a deployment.",
            settings.env,
        )
    init_db()
    logger.info("Harmony API ready (provider=%s, db=%s)", get_ai_provider().name, settings.database_url.split("@")[-1])
    yield


def docs_urls(settings) -> dict:
    """The interactive docs describe every route and schema.

    They are a development aid, so a public deployment switches them off.
    """
    if settings.is_production:
        return {"docs_url": None, "redoc_url": None, "openapi_url": None}
    return {}



app = FastAPI(
    title="Harmony API",
    version="0.1.0",
    description="Relationship-support platform API. Not a medical device or therapy service.",
    lifespan=lifespan,
    **docs_urls(get_settings()),
)

settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


VISITOR_COOKIE = "harmony_visitor"
VISITOR_COOKIE_MAX_AGE = 60 * 60 * 24 * 365


def _looks_like_visitor_key(value: str | None) -> bool:
    if not value or not 20 <= len(value) <= 128:
        return False
    return value.replace("-", "").replace("_", "").isalnum()


@app.middleware("http")
async def visitor_identity(request: Request, call_next):
    """Give every browser its own identity.

    Harmony began as a shared-device app: one database, one couple. Served on a
    public address that would hand every visitor the same spaces, so a space is
    now owned by the browser that created it. The key is opaque and unguessable
    (32 random bytes); it identifies a space, it does not authorise anything —
    profile tokens and PINs still gate every private row.
    """
    key = request.cookies.get(VISITOR_COOKIE)
    fresh = not _looks_like_visitor_key(key)
    if fresh:
        key = secrets.token_urlsafe(32)
    request.state.visitor_key = key
    response = await call_next(request)
    if fresh:
        response.set_cookie(
            VISITOR_COOKIE,
            key,
            max_age=VISITOR_COOKIE_MAX_AGE,
            httponly=True,
            samesite="lax",
            secure=get_settings().is_production,
            path="/",
        )
    return response


# The app loads nothing from another origin: fonts and assets are served by this
# process. 'unsafe-inline' is limited to styles, which React's style attributes
# need; scripts are same-origin files only.
# Python's mimetypes table predates woff2 on some systems; without this the
# fonts ship as application/octet-stream.
mimetypes.add_type("font/woff2", ".woff2")

CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "media-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)

PERMISSIONS_POLICY = (
    "accelerometer=(), camera=(), geolocation=(), gyroscope=(), microphone=(), "
    "payment=(), usb=(), interest-cohort=()"
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
    response.headers["Permissions-Policy"] = PERMISSIONS_POLICY
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    response.headers["X-Permitted-Cross-Domain-Policies"] = "none"
    if request.url.path == "/api" or request.url.path.startswith("/api/"):
        # Personal content must not sit in a shared browser cache or a proxy.
        response.headers["Cache-Control"] = "no-store"
    if get_settings().is_production:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.exception_handler(Exception)
async def unhandled_exception(request: Request, exc: Exception):
    """Never return internals to a client in production (audit finding M2).

    The log line carries a request id, the method and the path: enough to
    correlate a support report, without recording request bodies that can hold
    private relationship content.
    """
    request_id = uuid.uuid4().hex
    logger.exception(
        "Unhandled error request_id=%s method=%s path=%s",
        request_id,
        request.method,
        request.url.path,
    )
    if get_settings().is_production:
        body = {"detail": "Internal server error", "request_id": request_id}
    else:
        body = {"detail": f"{type(exc).__name__}: {exc}", "request_id": request_id}
    return JSONResponse(status_code=500, content=body)


@app.get("/api/health", tags=["system"])
def health():
    db_ok = True
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "database": "ok" if db_ok else "unavailable",
        "ai_provider": get_ai_provider().name,
        "version": app.version,
        "disclaimer": "Harmony is not a therapist and does not provide diagnosis or treatment.",
    }


for module in (
    accounts,
    profiles,
    rooms,
    onboarding,
    sessions,
    reports,
    memories,
    safety,
    activity,
):
    app.include_router(module.router, prefix="/api")

# Optional single-origin local run: serve the built frontend if present. The
# mount keeps API routes first and falls back to index.html for client routes.
FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if (FRONTEND_DIST / "index.html").is_file():
    mount_frontend(app, FRONTEND_DIST)
else:
    logger.info("No built frontend at %s; serving the API only", FRONTEND_DIST)
