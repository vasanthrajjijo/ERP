import json
import logging
import time
import uuid
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from app.core.config import settings
from app.core.database import Base, engine, SessionLocal
from app.core.limiter import limiter
import app.models  # noqa: F401  (register all models)
from app.routers import (auth, masters, products, boms, sales, purchase,
                         manufacturing, audit, dashboard, ai, reports,
                         admin_users, analytics, quality, invoices, artisans,
                         public_passport)

logger = logging.getLogger("shiv_erp")
if not logger.handlers:
    logging.basicConfig(level=logging.INFO, format="%(message)s")

app = FastAPI(title=settings.APP_NAME, version="1.0.0")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def structured_request_logging(request: Request, call_next):
    req_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        logger.exception(json.dumps({
            "event": "unhandled_exception",
            "request_id": req_id,
            "method": request.method,
            "path": request.url.path,
            "duration_ms": duration_ms,
        }))
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "request_id": req_id},
            headers={"X-Request-ID": req_id},
        )
    duration_ms = round((time.perf_counter() - start) * 1000, 2)
    response.headers["X-Request-ID"] = req_id
    logger.info(json.dumps({
        "event": "http_request",
        "request_id": req_id,
        "method": request.method,
        "path": request.url.path,
        "status_code": response.status_code,
        "duration_ms": duration_ms,
    }))
    return response

if settings.ENV.lower() != "production":
    Base.metadata.create_all(bind=engine)

# Build in-memory permission cache from roles/permissions tables.
# Runs once at startup; refreshes on TTL.
# Gracefully no-ops if tables are empty (pre-seed state — Admin bypass still works).
from app.core.permissions import build_permission_cache
try:
    with SessionLocal() as _startup_db:
        build_permission_cache(_startup_db)
except Exception:
    pass

for r in (auth, masters, products, boms, sales, purchase, manufacturing,
          audit, dashboard, ai, reports, admin_users, analytics, quality, invoices, artisans,
          public_passport):
    app.include_router(r.router)


@app.get("/")
def root():
    return {"status": "ok", "app": settings.APP_NAME, "docs": "/docs", "health": "/api/health"}


@app.get("/api/health")
def health():
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        return {"status": "ok", "app": settings.APP_NAME, "database": "ok"}
    except Exception:
        return JSONResponse(
            status_code=503,
            content={"status": "degraded", "app": settings.APP_NAME, "database": "error"},
        )
