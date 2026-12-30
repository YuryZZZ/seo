import logging
import re
from fastapi import APIRouter, HTTPException, status
from typing import List, Dict, Any, Optional

from src.visual_search import EnterpriseVisualSearchEngine
from src.api.schemas import (
    VisualSearchAuditRequest,
    VisualSearchAuditResponse,
    ImageSchemaGenRequest,
    ImageSchemaGenResponse,
    MultiSearchVariationsRequest,
    MultiSearchVariationsResponse,
    ContextAlignmentRequest,
    ContextAlignmentResponse,
    VisualSearchStandardsResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.VisualSearch")
router = APIRouter(prefix="/api/v1/visual-search", tags=["visual-search"])
_engine = EnterpriseVisualSearchEngine()

_SENSITIVE_ERROR_RE = re.compile(
    r"(traceback|file\s+\"|password\s*=|secret|api[_-]?key|token\s*=|bearer\s+|"
    r"postgres(?:ql)?://|mysql://|mongodb://|sk-[a-z0-9]|aiza[0-9a-z_-]|"
    r"[a-z]:\\|/etc/|/home/|/users/)",
    re.IGNORECASE,
)


def _sanitize_error_detail(exc: Exception, fallback: str) -> str:
    msg = str(exc).strip()
    if not msg or len(msg) > 240 or "\n" in msg or "\r" in msg or _SENSITIVE_ERROR_RE.search(msg):
        return fallback
    return msg


@router.post(
    "/audit",
    response_model=VisualSearchAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit image asset for Google Lens, Discover, and visual search readiness",
)
def audit_visual_search_endpoint(payload: VisualSearchAuditRequest) -> VisualSearchAuditResponse:
    """Evaluates image resolution, aspect ratio, Discover eligibility, semantic co-occurrence, entity extraction, and licensing."""
    try:
        return _engine.audit_visual_search(payload)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Visual search audit failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_sanitize_error_detail(exc, "Visual search audit failed."),
        )


@router.post(
    "/generate-schema",
    response_model=ImageSchemaGenResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate Schema.org ImageObject JSON-LD markup with Licensable badge metadata",
)
def generate_image_schema_endpoint(payload: ImageSchemaGenRequest) -> ImageSchemaGenResponse:
    """Generates complete Schema.org ImageObject markup with Google Images licensable badge properties."""
    try:
        return _engine.generate_image_object_schema(
            content_url=payload.content_url,
            name=payload.name,
            thumbnail_url=payload.thumbnail_url,
            caption=payload.caption,
            description=payload.description,
            width=payload.width,
            height=payload.height,
            creator_name=payload.creator_name,
            creator_type=payload.creator_type or "Organization",
            license_url=payload.license_url,
            acquire_license_page=payload.acquire_license_page,
            representative_of_page=payload.representative_of_page if payload.representative_of_page is not None else True,
            about_entities=payload.about_entities,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("ImageObject schema generation failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_sanitize_error_detail(exc, "Failed to generate image schema."),
        )


@router.post(
    "/multi-search-variations",
    response_model=MultiSearchVariationsResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate Google Lens multi-search query refinement combinations",
)
def generate_multi_search_variations_endpoint(payload: MultiSearchVariationsRequest) -> MultiSearchVariationsResponse:
    """Synthesizes combinations of visual focal entity + text attribute refinements for Google Lens multi-search."""
    try:
        variations = _engine.generate_multi_search_variations(
            primary_entity=payload.primary_entity,
            attributes=payload.attributes,
            target_query=payload.target_query,
        )
        return MultiSearchVariationsResponse(
            primary_entity=payload.primary_entity,
            multi_search_queries=variations,
            total_variations=len(variations),
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Multi-search variation generation failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_sanitize_error_detail(exc, "Failed to generate multi-search variations."),
        )


@router.post(
    "/align-context",
    response_model=ContextAlignmentResponse,
    status_code=status.HTTP_200_OK,
    summary="Evaluate and optimize semantic co-occurrence across image filename, alt text, and caption",
)
def align_context_endpoint(payload: ContextAlignmentRequest) -> ContextAlignmentResponse:
    """Evaluates contextual co-occurrence and returns optimized filenames, alt text, and captions."""
    try:
        return _engine.align_context(payload)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Visual context alignment failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_sanitize_error_detail(exc, "Failed to align visual context."),
        )


@router.get(
    "/standards",
    response_model=VisualSearchStandardsResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve authoritative visual search, Google Lens, and Discover standards",
)
def get_visual_standards_endpoint() -> VisualSearchStandardsResponse:
    """Returns official criteria for Google Discover, Google Lens multi-search, and Licensable badges."""
    try:
        return _engine.get_standards_catalog()
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Visual search standards retrieval failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve visual search standards.",
        )
