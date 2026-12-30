import logging
import math
from fastapi import APIRouter, HTTPException, status
from typing import Dict, Any

logger = logging.getLogger("SEO_GEO_Framework.Routes.PSEO")

try:
    from ...pseo_engine import PSEOEngine
    from ..schemas import PSEOBulkGenerateRequest, PSEOBulkGenerateResponse
except ImportError:
    # Handle import fallbacks for direct script run or integration scenarios
    import sys
    import os
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
    from pseo_engine import PSEOEngine
    from api.schemas import PSEOBulkGenerateRequest, PSEOBulkGenerateResponse

router = APIRouter(prefix="/api/v1", tags=["pseo"])


def _ensure_finite_dataset(value: Any) -> None:
    """Reject non-finite float values (NaN/Infinity) anywhere in dataset rows with HTTP 422."""
    if isinstance(value, float) and not math.isfinite(value):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Dataset must contain only finite numeric values.",
        )
    if isinstance(value, dict):
        for item in value.values():
            _ensure_finite_dataset(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _ensure_finite_dataset(item)


@router.post("/pseo/bulk", response_model=PSEOBulkGenerateResponse)
async def bulk_generate_pseo_pages(request: PSEOBulkGenerateRequest) -> PSEOBulkGenerateResponse:
    """
    Bulk generates programmatic SEO pages from a template configuration and a dataset.
    """
    _ensure_finite_dataset(request.dataset)
    try:
        engine = PSEOEngine(
            title_template=request.templates.title_template,
            meta_desc_template=request.templates.meta_description_template,
            h1_template=request.templates.h1_template,
            body_template=request.templates.body_template,
        )

        results = engine.bulk_render(
            dataset=request.dataset,
            spin=request.spin,
            seed_key=request.seed_key,
        )

        # Normalize results to match the Pydantic schema
        pages = []
        for r in results:
            pages.append({
                "row_index": r["row_index"],
                "data": r["data"],
                "rendered": {
                    "title": r["rendered"]["title"],
                    "meta_description": r["rendered"]["meta_description"],
                    "h1": r["rendered"]["h1"],
                    "body": r["rendered"]["body"],
                }
            })

        return PSEOBulkGenerateResponse(
            status="success",
            pages=pages
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Programmatic SEO bulk generation failed: %s", e, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail="Programmatic SEO bulk generation failed.",
        )
