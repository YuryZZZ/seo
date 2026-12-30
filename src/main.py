"""
Main application entry point for SEO/GEO Framework
FastAPI server with all agent endpoints
"""
import os
import logging
from datetime import datetime, timezone
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
import uvicorn

from src.api.config import settings
from src.api.exceptions import register_exception_handlers
from src.api.routes import include_routers
from src.middleware_security import SecurityHeadersMiddleware, RateLimitingMiddleware

_REPO_ROOT = Path(__file__).resolve().parents[1]
_DASHBOARD_PATH = _REPO_ROOT / "dashboard.html"
_FULL_SCALE_SUMMARY_PATH = _REPO_ROOT / "output" / "full_scale" / "summary.json"

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("SEO_GEO_Framework")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler for startup/shutdown events."""
    # Startup
    logger.info("🚀 Starting SEO/GEO Framework API...")

    # Initialize database pool only when an external database URL is configured
    if os.getenv("DATABASE_URL"):
        try:
            from src.database import init_db_pool
            await init_db_pool()
            logger.info("✅ Database pool initialized")
        except Exception as e:
            logger.warning(f"Database pool not initialized: {e}")
    else:
        logger.info("Running in local mode without external DATABASE_URL; using local storage fallback")

    yield

    # Shutdown
    logger.info("🛑 Shutting down SEO/GEO Framework API...")

    if os.getenv("DATABASE_URL"):
        try:
            from src.database import close_db_pool
            await close_db_pool()
            logger.info("✅ Database pool closed")
        except Exception as e:
            logger.warning(f"Error closing database pool: {e}")


app = FastAPI(
    title="SEO/GEO Framework API",
    description="""
    Comprehensive SEO and GEO optimization framework with 10 specialized agents:
    
    ## Agents
    - **ORCHESTRATOR**: Coordinates all workflow phases (0-9)
    - **POLICY_RESEARCHER**: Google guidelines, helpful content policies
    - **GEO_RESEARCHER**: SERP snapshots, PAA extraction, entity mapping
    - **IA_ARCHITECT**: H2 questions (>50%), citable blocks
    - **MASTER_COPYWRITER**: BLUF paragraphs, snippet bait, AI tell removal
    - **MEDIA_STUDIO**: Image prompts, alt text, SEO filenames
    - **SCHEMA_ENGINEER**: JSON-LD generation, DOM validation
    - **QA_GATEKEEPER**: 12 validation gates
    - **SYNDICATION_BROADCASTER**: Pinterest, YouTube payloads
    - **ANALYTICS_ITERATION**: GSC/GA4 tracking, iteration cycles
    
    ## Endpoints
    - `/api/v1/orchestrate` - Run full workflow
    - `/api/v1/research/geo` - GEO research
    - `/api/v1/research/policy` - Policy research
    - `/api/v1/copywrite` - Content generation
    - `/api/v1/schema` - JSON-LD generation
    - `/api/v1/validate` - Validation gates
    - `/api/v1/syndicate` - Content syndication
    """,
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=settings.cors_allow_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Security and Rate Limiting
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RateLimitingMiddleware, max_requests=100, window_seconds=60)


# Exception handlers
register_exception_handlers(app)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Global exception handler for consistent error responses."""
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    request_time = getattr(request.state, "request_time", None)
    timestamp = str(request_time) if request_time else datetime.now(timezone.utc).isoformat()
    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal server error",
            "detail": "Internal server error",
            "timestamp": timestamp
        }
    )


# Include API routes
include_routers(app)


@app.get("/")
async def root():
    """Root endpoint with API information."""
    return {
        "name": "SEO/GEO Framework API",
        "version": "1.0.0",
        "status": "operational",
        "docs": "/docs",
        "dashboard": "/dashboard",
        "agents": 10,
        "validation_gates": 12,
        "core_columns": 80,
        "extended_columns": 80
    }


@app.get("/dashboard")
@app.get("/dashboard.html", include_in_schema=False)
async def dashboard():
    """Serve local SEO/GEO API Dashboard UI when bundled."""
    if not _DASHBOARD_PATH.is_file():
        raise HTTPException(status_code=404, detail="Dashboard UI file not found")
    return FileResponse(_DASHBOARD_PATH, media_type="text/html")


@app.get("/api/v1/local/costs-contracts/summary", tags=["local"])
async def local_costs_contracts_summary():
    """Read-only local summary of preloaded Costs & Contracts metadata and optional disk output."""
    from src.api.main import build_local_costs_contracts_summary

    return build_local_costs_contracts_summary(_FULL_SCALE_SUMMARY_PATH)


@app.get("/health")
async def health_check():
    """Health check endpoint for Cloud Run."""
    return {
        "status": "healthy",
        "service": "seo-geo-framework"
    }


@app.get("/ready")
async def readiness_check():
    """Readiness check endpoint with local fallback when DATABASE_URL is unset."""
    if os.getenv("DATABASE_URL"):
        db_ready = False
        try:
            from src.database import check_db_connection
            db_ready = bool(await check_db_connection())
        except Exception:
            db_ready = False
        return {
            "ready": db_ready,
            "mode": "database",
            "checks": {
                "database": "ok" if db_ready else "error"
            }
        }

    job_store_ok = False
    try:
        from src.api.job_store import get_job_store
        job_store_ok = get_job_store() is not None
    except Exception:
        job_store_ok = False

    return {
        "ready": job_store_ok,
        "mode": "local",
        "checks": {
            "database": "local_fallback",
            "job_store": "ok" if job_store_ok else "error",
        }
    }


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=port,
        log_level="info"
    )
