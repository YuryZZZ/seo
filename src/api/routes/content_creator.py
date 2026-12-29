"""FastAPI routes for Content Creation, Programmatic Brief-to-Draft & Readability Auditing.

Satisfies docs/PROJECT_SPEC.md Section 5 Phase 8 (CONTENT CREATION).
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from src.api.content_creator_engine import ContentCreatorEngine
from src.api.schemas import (
    ArticleBriefRequest,
    ArticleDraftResponse,
    ContentCreatorStandardsResponse,
    MetadataGenerationRequest,
    MetadataGenerationResponse,
    ReadabilityAuditRequest,
    ReadabilityAuditResponse,
)

content_creator_router = APIRouter(
    prefix="/api/v1/content-creator",
    tags=["Content Creation & Readability Engine"],
)


@content_creator_router.post(
    "/synthesize",
    response_model=ArticleDraftResponse,
    summary="Synthesize programmatic article draft from content brief",
)
def synthesize_draft(request: ArticleBriefRequest) -> ArticleDraftResponse:
    """Synthesize a complete programmatic Markdown article draft from an editorial brief."""
    try:
        return ContentCreatorEngine.synthesize_draft(request)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Content synthesis error: {str(exc)}",
        ) from exc


@content_creator_router.post(
    "/audit-readability",
    response_model=ReadabilityAuditResponse,
    summary="Audit text readability and editorial metrics",
)
def audit_readability(request: ReadabilityAuditRequest) -> ReadabilityAuditResponse:
    """Audit content readability (Flesch Ease, Grade Level, sentence length, passive voice)."""
    try:
        return ContentCreatorEngine.audit_readability(request)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Readability audit error: {str(exc)}",
        ) from exc


@content_creator_router.post(
    "/generate-metadata",
    response_model=MetadataGenerationResponse,
    summary="Generate high-CTR SEO title and meta description candidates",
)
def generate_metadata(request: MetadataGenerationRequest) -> MetadataGenerationResponse:
    """Generate SEO title tags and meta descriptions with pixel width and CTR metrics."""
    try:
        return ContentCreatorEngine.generate_metadata(request)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Metadata generation error: {str(exc)}",
        ) from exc


@content_creator_router.get(
    "/standards",
    response_model=ContentCreatorStandardsResponse,
    summary="Retrieve authoritative standards and benchmarks for content creation",
)
def get_standards() -> ContentCreatorStandardsResponse:
    """Return authoritative guidelines on readability, heading structure, and SEO metadata."""
    try:
        return ContentCreatorEngine.get_standards()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Standards retrieval error: {str(exc)}",
        ) from exc
