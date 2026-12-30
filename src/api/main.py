from datetime import datetime, timezone
from contextlib import asynccontextmanager
import json
from pathlib import Path
from typing import Any, Dict
from urllib.parse import urlparse
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
import logging
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

from src.api.config import settings
from src.api.exceptions import register_exception_handlers
from src.api.middleware import LoggingMiddleware, TimingMiddleware
from src.middleware_security import SecurityHeadersMiddleware, RateLimitingMiddleware

logging.basicConfig(level=getattr(logging, settings.log_level))
logger = logging.getLogger("seo_api")

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("SEO/GEO API starting up...")
    from src.api.worker_pool import get_worker_pool
    pool = get_worker_pool()
    auto_start = os.getenv("AUTO_START_WORKER_POOL", "false").lower() in ("true", "1", "yes")
    if auto_start:
        await pool.start()
    yield
    logger.info("SEO/GEO API shutting down...")
    if pool.is_running:
        await pool.stop()

app = FastAPI(
    title=settings.api_title,
    version=settings.api_version,
    description=settings.api_description,
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=settings.cors_allow_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(LoggingMiddleware)
app.add_middleware(TimingMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RateLimitingMiddleware, max_requests=100, window_seconds=60)

register_exception_handlers(app)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Global exception handler for consistent sanitized 500 responses (parity with src/main.py)."""
    logger.error("Unhandled exception: %s", exc, exc_info=True)
    request_time = getattr(request.state, "request_time", None)
    timestamp = str(request_time) if request_time else datetime.now(timezone.utc).isoformat()
    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal server error",
            "detail": "Internal server error",
            "timestamp": timestamp,
        },
    )

def include_routes():
    from src.api.routes import include_routers
    include_routers(app)

include_routes()

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DASHBOARD_PATH = _REPO_ROOT / "dashboard.html"
_FULL_SCALE_SUMMARY_PATH = _REPO_ROOT / "output" / "full_scale" / "summary.json"
DEFAULT_SEARCH_SILO_LOCAL_URL = "http://127.0.0.1:8081"
DEFAULT_WATERFALL_LOCAL_URL = "http://127.0.0.1:8082/v2/studio"


def _resolve_local_service_url(env_var: str, default: str) -> str:
    """Resolve an HTTP(S) local service URL from env, falling back to a safe 127.0.0.1 default."""
    raw = (os.getenv(env_var) or "").strip()
    if not raw or any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        return default
    try:
        parsed = urlparse(raw)
        _ = parsed.port
    except ValueError:
        return default
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return default
    return raw


def build_local_costs_contracts_summary(summary_path: Path | None = None) -> Dict[str, Any]:
    """Return read-only local Costs & Contracts metadata without network or GCP calls."""
    from src.full_scale_cost_contracts import FullScaleCostContractsBuilder

    clause_families = [
        {
            "id": family_id,
            "description": meta["description"],
            "signals": sorted(meta["signals"]),
        }
        for family_id, meta in FullScaleCostContractsBuilder.CLAUSE_FAMILIES.items()
    ]
    service_child_page_types = list(FullScaleCostContractsBuilder.SERVICE_CHILD_PAGE_TYPES)

    target_summary_path = summary_path if summary_path is not None else _FULL_SCALE_SUMMARY_PATH
    summary_artifact: Dict[str, Any] = {
        "present": False,
        "path": "output/full_scale/summary.json",
        "data": None,
    }
    if target_summary_path.is_file():
        summary_artifact["present"] = True
        try:
            parsed = json.loads(target_summary_path.read_text(encoding="utf-8"))
            summary_artifact["data"] = parsed
        except (OSError, json.JSONDecodeError):
            summary_artifact["error"] = "invalid_json"

    return {
        "status": "ok",
        "mode": "local",
        "clause_families": clause_families,
        "service_child_page_types": service_child_page_types,
        "counts": {
            "clause_families": len(clause_families),
            "service_child_page_types": len(service_child_page_types),
            "total_clause_signals": sum(len(item["signals"]) for item in clause_families),
        },
        "summary_artifact": summary_artifact,
        "local_services": {
            "search_silo_url": _resolve_local_service_url(
                "SEARCH_SILO_LOCAL_URL", DEFAULT_SEARCH_SILO_LOCAL_URL
            ),
            "waterfall_studio_url": _resolve_local_service_url(
                "WATERFALL_LOCAL_URL", DEFAULT_WATERFALL_LOCAL_URL
            ),
        },
    }


@app.get("/", tags=["root"])
async def root():
    return {
        "name": settings.api_title,
        "version": settings.api_version,
        "docs": "/docs",
        "openapi": "/openapi.json",
        "dashboard": "/dashboard",
    }


@app.get("/api/v1/local/costs-contracts/summary", tags=["local"])
async def local_costs_contracts_summary():
    """Read-only local summary of preloaded Costs & Contracts metadata and optional disk output."""
    return build_local_costs_contracts_summary(_FULL_SCALE_SUMMARY_PATH)


@app.get("/dashboard", tags=["ui"], include_in_schema=True)
@app.get("/dashboard.html", tags=["ui"], include_in_schema=False)
async def dashboard():
    """Serve local SEO/GEO API Dashboard UI when bundled."""
    if not _DASHBOARD_PATH.is_file():
        raise HTTPException(status_code=404, detail="Dashboard UI file not found")
    return FileResponse(_DASHBOARD_PATH, media_type="text/html")


@app.get("/health", tags=["health"])
async def health():
    return {
        "status": "healthy",
        "service": "seo-geo-framework",
        "version": settings.api_version,
        "timestamp": datetime.now(timezone.utc).isoformat()
    }


@app.get("/ready", tags=["health"])
async def ready():
    return {"status": "ready", "service": "seo-geo-framework"}


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port, log_level=settings.log_level.lower())
