from datetime import datetime, timezone
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
import logging
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

from src.api.config import settings
from src.api.exceptions import register_exception_handlers
from src.api.middleware import LoggingMiddleware, TimingMiddleware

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
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(LoggingMiddleware)
app.add_middleware(TimingMiddleware)

register_exception_handlers(app)

def include_routes():
    from src.api.routes import include_routers
    include_routers(app)

include_routes()

_DASHBOARD_PATH = Path(__file__).resolve().parents[2] / "dashboard.html"


@app.get("/", tags=["root"])
async def root():
    return {
        "name": settings.api_title,
        "version": settings.api_version,
        "docs": "/docs",
        "openapi": "/openapi.json",
        "dashboard": "/dashboard",
    }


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
