from fastapi import APIRouter, Query
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import logging
import sys
import os
import threading
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..'))

from src.api.schemas import HealthResponse

logger = logging.getLogger("SEO_GEO_Framework.Routes.Health")
router = APIRouter(prefix="/api/v1", tags=["health"])


def get_runtime_profile() -> Dict[str, Any]:
    """Return process runtime metrics using psutil when installed, else stdlib fallbacks."""
    try:
        import psutil
        process = psutil.Process()
        memory_info = process.memory_info()
        return {
            "cpu_percent": float(psutil.cpu_percent()),
            "memory_rss_mb": round(memory_info.rss / (1024 * 1024), 2),
            "memory_vms_mb": round(memory_info.vms / (1024 * 1024), 2),
            "threads": int(process.num_threads()),
            "pid": os.getpid(),
            "psutil_available": True,
        }
    except ImportError:
        rss_mb = 0.0
        try:
            import resource
            usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            # macOS reports bytes, Linux reports kilobytes
            rss_mb = round(usage / (1024 * 1024) if sys.platform == "darwin" else usage / 1024, 2)
        except Exception:
            pass
        return {
            "cpu_percent": 0.0,
            "memory_rss_mb": rss_mb,
            "memory_vms_mb": 0.0,
            "threads": threading.active_count(),
            "pid": os.getpid(),
            "psutil_available": False,
        }


@router.get("/profile", status_code=200)
async def profile_endpoint() -> Dict[str, Any]:
    """Performance profiling endpoint with zero-dependency local fallback."""
    return get_runtime_profile()

@router.get("/health", response_model=HealthResponse, status_code=200)
async def health_check():
    return HealthResponse(
        status="healthy",
        version="1.0.0",
        timestamp=datetime.now(timezone.utc)
    )


@router.get("/ready", status_code=200)
async def readiness_probe():
    return {"status": "ready"}

@router.get("/metrics", status_code=200)
async def metrics(
    target: Optional[str] = Query(None, description="Target text to analyze"),
    reference: Optional[List[str]] = Query(None, description="Reference texts/competitor snippets to compare against")
):
    base_metrics = {
        "jobs_total": 0,
        "jobs_completed": 0,
        "jobs_failed": 0,
        "agents_available": 6
    }
    
    if target and reference:
        try:
            try:
                from ...ml.vector_search import VectorSearchEngine
            except ImportError:
                from ml.vector_search import VectorSearchEngine
                
            engine = VectorSearchEngine()
            gap_analysis = engine.analyze_semantic_gaps(reference, [target])
            base_metrics["semantic_similarity"] = gap_analysis
        except Exception as e:
            logger.warning("Semantic similarity metrics failed: %s", e)
            base_metrics["semantic_similarity_error"] = "Semantic similarity analysis unavailable."
            
    return base_metrics
