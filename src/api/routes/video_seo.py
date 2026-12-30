"""FastAPI Router for Video SEO, VideoObject Schema & Key Moments Engine (TASK-110).

Exposes endpoints for auditing on-page video indexing and primary video eligibility,
synthesizing and validating Schema.org VideoObject JSON-LD markup with Key Moments
(Clip and SeekToAction), normalizing duration strings into ISO 8601 format,
and accessing authoritative Google Video Rich Result guidelines.
"""

from __future__ import annotations

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.schemas import (
    VideoAuditRequest,
    VideoAuditResponse,
    VideoDurationParseRequest,
    VideoDurationParseResponse,
    VideoSchemaRequest,
    VideoSchemaResponse,
    VideoStandardsResponse,
)
from src.api.video_seo_engine import VideoSeoEngine

logger = logging.getLogger("SEO_GEO_Framework.Routes.VideoSeo")

router = APIRouter(
    prefix="/api/v1/video-seo",
    tags=["Video SEO & Key Moments Engine"],
)

engine = VideoSeoEngine()


@router.post(
    "/audit",
    response_model=VideoAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit On-Page Video SEO & Google Video Page Indexing Eligibility",
    description=(
        "Audits video SEO health against Google Video Page Indexing standards: "
        "primary video content requirement, minimum player dimensions (256x144px), "
        "thumbnail validity, Schema.org presence, captions/transcript availability, "
        "and Key Moments readiness."
    ),
)
async def audit_video_endpoint(request: VideoAuditRequest) -> VideoAuditResponse:
    """Audit on-page video signals and return readiness score and diagnostic guidance."""
    try:
        if not request.page_url.strip():
            raise ValueError("page_url cannot be empty.")
        if not request.video_title.strip():
            raise ValueError("video_title cannot be empty.")

        return engine.audit_video(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning("Validation error in video SEO audit: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error("Unexpected error in video SEO audit: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Video SEO audit failed.",
        )


@router.post(
    "/generate-schema",
    response_model=VideoSchemaResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate and Validate Schema.org VideoObject JSON-LD",
    description=(
        "Generates Google-compliant Schema.org VideoObject structured data with "
        "Key Moments (Clip or SeekToAction), duration formatting, transcript indexing, "
        "and HTML script tag synthesis."
    ),
)
async def generate_schema_endpoint(request: VideoSchemaRequest) -> VideoSchemaResponse:
    """Generate Schema.org VideoObject JSON-LD with validation diagnostics."""
    try:
        if not request.name.strip():
            raise ValueError("name cannot be empty.")
        if not request.description.strip():
            raise ValueError("description cannot be empty.")
        if not request.thumbnail_url.strip():
            raise ValueError("thumbnail_url cannot be empty.")
        if not request.upload_date.strip():
            raise ValueError("upload_date cannot be empty.")

        return engine.generate_schema(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning("Validation error in VideoObject schema generation: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error("Unexpected error in VideoObject schema generation: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="VideoObject schema generation failed.",
        )


@router.post(
    "/parse-duration",
    response_model=VideoDurationParseResponse,
    status_code=status.HTTP_200_OK,
    summary="Parse & Normalize Video Duration to ISO 8601",
    description=(
        "Parses duration strings (e.g. 'PT1M33S', '05:30', '1:23:45', '93s', or raw seconds) "
        "into standard ISO 8601 duration format, integer seconds, and human-friendly display."
    ),
)
async def parse_duration_endpoint(
    request: VideoDurationParseRequest,
) -> VideoDurationParseResponse:
    """Parse and normalize video duration string."""
    try:
        if not request.input_duration.strip():
            raise ValueError("input_duration cannot be empty.")

        return engine.parse_duration_request(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning("Validation error in duration parsing: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error("Unexpected error in duration parsing: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Duration parsing failed.",
        )


@router.get(
    "/standards",
    response_model=VideoStandardsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Authoritative Google Video SEO Standards & Guidelines",
    description=(
        "Returns authoritative Google requirements for Video Page Indexing, "
        "Key Moments specification (Clip vs SeekToAction), Video sitemaps, "
        "and SERP snippet best practices."
    ),
)
async def get_standards_endpoint() -> VideoStandardsResponse:
    """Return authoritative Google Video SEO reference standards."""
    try:
        return engine.get_standards()
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to retrieve video SEO standards: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve video SEO standards.",
        )
