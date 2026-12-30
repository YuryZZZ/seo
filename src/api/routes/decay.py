import logging
import math
from fastapi import APIRouter, HTTPException, Body, status
from typing import List, Dict, Any, Optional
from datetime import datetime, timezone
from pydantic import BaseModel, Field

from src.decay import (
    ContentDecayAnalyzer,
    ContentRefreshStrategy,
    DiffComparisonTool,
    EnterpriseContentDecayEngine,
)
from src.api.schemas import (
    PageDecayInput,
    DecayAuditRequest,
    DecayAuditResponse,
    RefreshStrategyRequest,
    RefreshStrategyResponse,
    ContentDiffRequest,
    ContentDiffResponse,
    DecayStandardsResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.Decay")

router = APIRouter(prefix="/api/v1/decay", tags=["decay"])

# Mock decaying pages repository for legacy endpoints
_decay_store: Dict[str, Dict[str, Any]] = {
    "https://example.com/blog/seo-trends-2024": {
        "url": "https://example.com/blog/seo-trends-2024",
        "title": "Top SEO Trends for 2024",
        "content": "In 2024, SEO is changing fast. Businesses must look at AI Search and SGE strategies.",
        "focus_keyword": "seo trends",
        "last_modified": "2024-01-15T12:00:00",
        "current_30_clicks": 150,
        "baseline_90_clicks": 1800,  # Adjusted 30-day baseline is 600, so a 75% drop
    },
    "https://example.com/blog/alloydb-containers-2025": {
        "url": "https://example.com/blog/alloydb-containers-2025",
        "title": "AlloyDB Omni Containers in 2025",
        "content": "Deploying AlloyDB Omni containers is the best way to run local databases in 2025.",
        "focus_keyword": "alloydb containers",
        "last_modified": "2025-01-01T08:00:00",
        "current_30_clicks": 400,
        "baseline_90_clicks": 1500,  # Adjusted 30-day baseline is 500, so a 20% drop
    }
}


class RefreshPayload(BaseModel):
    url: str = Field(..., description="Target page URL")
    missing_lsi: List[str] = Field(default_factory=list, description="Missing LSI entities/keywords to inject")
    target_year: int = Field(2026, description="Target year to update")


def _ensure_finite_floats(values: List[Optional[float]], field_context: str) -> None:
    """Reject NaN/Infinity float inputs with HTTP 422 before decay scoring."""
    for val in values:
        if val is not None and not math.isfinite(val):
            raise HTTPException(
                status_code=422,
                detail=f"{field_context} must contain finite numeric values.",
            )


# ==============================================================================
# Enterprise Endpoints (TASK-117)
# ==============================================================================

@router.post(
    "/audit",
    response_model=DecayAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit Content Decay & Freshness Across Multiple Pages",
)
async def audit_content_decay(payload: DecayAuditRequest = Body(...)) -> DecayAuditResponse:
    """
    Evaluates organic search traffic drop, exponential temporal decay, and outdated
    year markers across submitted URLs, returning a prioritized refresh queue.
    """
    if not payload.pages:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="At least one page input is required for decay audit.",
        )
    _ensure_finite_floats(
        [
            payload.custom_half_life_days,
            payload.traffic_weight,
            payload.time_weight,
            payload.minimum_decay_threshold,
            *[p.current_position for p in payload.pages],
            *[p.baseline_position for p in payload.pages],
        ],
        "Decay audit numeric parameters",
    )
    try:
        return EnterpriseContentDecayEngine.audit_decay(payload)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to execute decay audit: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to execute decay audit.",
        ) from exc


@router.post(
    "/refresh-strategy",
    response_model=RefreshStrategyResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate AI Content Refresh Strategy & Engineered Prompt",
)
async def generate_refresh_strategy_endpoint(
    payload: RefreshStrategyRequest = Body(...),
) -> RefreshStrategyResponse:
    """
    Generates a structured revision brief, LSI entity injection targets, and an
    engineered LLM rewrite prompt to modernize decayed content.
    """
    if not payload.current_content.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Current content cannot be empty.",
        )
    _ensure_finite_floats([payload.decay_score], "Refresh strategy numeric parameters")
    try:
        return EnterpriseContentDecayEngine.generate_refresh_strategy(payload)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to generate content refresh strategy: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate content refresh strategy.",
        ) from exc


@router.post(
    "/diff",
    response_model=ContentDiffResponse,
    status_code=status.HTTP_200_OK,
    summary="Compute Content Refresh Diffs & Structural Metrics",
)
async def compute_content_diff_endpoint(
    payload: ContentDiffRequest = Body(...),
) -> ContentDiffResponse:
    """
    Analyzes lexical differences, word count deltas, change density percentage, and
    unified diff lines between original and updated content drafts.
    """
    try:
        return EnterpriseContentDecayEngine.compute_content_diff(payload)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to compute content diff: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to compute content diff.",
        ) from exc


@router.get(
    "/standards",
    response_model=DecayStandardsResponse,
    status_code=status.HTTP_200_OK,
    summary="Authoritative Decay Velocity Half-Lives and Risk Thresholds",
)
async def get_decay_standards_endpoint() -> DecayStandardsResponse:
    """
    Returns authoritative industry vertical half-lives, risk tier thresholds,
    mathematical decay formulas, and recommended refresh schedules.
    """
    try:
        return EnterpriseContentDecayEngine.get_decay_standards()
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to retrieve decay standards: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve decay standards.",
        ) from exc


# ==============================================================================
# Legacy Endpoints (Backward Compatible)
# ==============================================================================

def _days_since_iso(last_modified_iso: str) -> int:
    """Compute non-negative whole days elapsed since an ISO-8601 timestamp (naive, `Z`, or offset-aware)."""
    cleaned = last_modified_iso.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return max(0, (datetime.now(timezone.utc) - dt).days)


@router.get("/queue", status_code=200)
async def get_decay_queue():
    """
    Returns list of decaying pages that need a content refresh.
    Excludes pages with low decay score (<= 0.5).
    """
    try:
        analyzer = ContentDecayAnalyzer()
        queue = []

        for url, info in _decay_store.items():
            score = analyzer.calculate_decay_score(
                last_modified_iso=info["last_modified"],
                current_30_clicks=info["current_30_clicks"],
                baseline_90_clicks=info["baseline_90_clicks"]
            )

            # Only queue if decay score is greater than 0.5
            if score > 0.5:
                queue.append({
                    "url": url,
                    "title": info["title"],
                    "decay_score": score,
                    "last_modified": info["last_modified"],
                    "days_since_modification": _days_since_iso(info["last_modified"])
                })

        # Sort queue by decay score descending
        queue.sort(key=lambda x: x["decay_score"], reverse=True)
        return queue
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to retrieve decay queue: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve decay queue.",
        ) from exc


@router.post("/refresh", status_code=200)
async def refresh_content(payload: RefreshPayload = Body(...)):
    """
    Triggers refresh of old/decayed page, generating updated content and a side-by-side diff.
    """
    url = payload.url
    if url not in _decay_store:
        raise HTTPException(status_code=404, detail=f"Page with URL '{url}' not found in decay store.")

    try:
        info = _decay_store[url]
        refresher = ContentRefreshStrategy()

        old_content = info["content"]
        refreshed_content = refresher.refresh_page_content(
            current_content=old_content,
            focus_keyword=info["focus_keyword"],
            missing_lsi=payload.missing_lsi,
            target_year=payload.target_year
        )

        # Generate HTML diff
        html_diff = DiffComparisonTool.generate_html_diff(old_content, refreshed_content)

        # Update in-memory DB
        info["content"] = refreshed_content
        info["last_modified"] = datetime.now(timezone.utc).isoformat()
        info["current_30_clicks"] = info["baseline_90_clicks"] // 3 # reset clicks to match baseline (simulated)

        return {
            "url": url,
            "old_content": old_content,
            "refreshed_content": refreshed_content,
            "html_diff": html_diff,
            "last_modified": info["last_modified"]
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to refresh content for %s: %s", url, exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to refresh content.",
        ) from exc

