"""FastAPI Router for Enterprise Podcast & Audio SEO Engine."""

from __future__ import annotations

import logging
import math
from fastapi import APIRouter, HTTPException, status

from src.podcast_seo import EnterprisePodcastAudioSEOEngine
from src.api.schemas import (
    PodcastAudioSEOAuditResponse,
    PodcastEpisodeAuditRequest,
    PodcastRSSCheckRequest,
    PodcastRSSCheckResponse,
    PodcastSchemaGenerateRequest,
    PodcastSchemaGenerateResponse,
    PodcastStandardsResponse,
    PodcastWebVTTGenerateRequest,
    PodcastWebVTTGenerateResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.PodcastSEO")
router = APIRouter(prefix="/api/v1/podcast", tags=["podcast-seo"])
_engine = EnterprisePodcastAudioSEOEngine()


def _ensure_finite_segments(segments: list) -> None:
    """Reject non-finite float timestamps (NaN/Infinity) in transcript segments with HTTP 422."""
    for seg in segments:
        for field_name in ("start_time", "end_time"):
            val = getattr(seg, field_name, None)
            if isinstance(val, float) and not math.isfinite(val):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Segment {field_name} must be a finite numeric value.",
                )


@router.post(
    "/audit",
    response_model=PodcastAudioSEOAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit podcast episode and audio discoverability for Apple, Spotify & Google",
)
def audit_podcast_episode_endpoint(payload: PodcastEpisodeAuditRequest) -> PodcastAudioSEOAuditResponse:
    """Evaluates audio enclosure, square artwork, spoken transcript depth, metadata and directory eligibility."""
    _ensure_finite_segments(payload.transcript_segments)
    try:
        return _engine.audit_episode(payload)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        logger.error("Podcast episode audit failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to audit podcast episode.",
        )


@router.post(
    "/rss-check",
    response_model=PodcastRSSCheckResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit Podcast RSS 2.0 + Apple Podcasts (itunes:*) + Podcast Index (podcast:*) feed",
)
def check_podcast_rss_endpoint(payload: PodcastRSSCheckRequest) -> PodcastRSSCheckResponse:
    """Validates RSS 2.0 XML, itunes:* & podcast:* tags, GUID uniqueness, duration parsing, artwork, and distribution eligibility."""
    try:
        return _engine.audit_rss_feed(payload)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        logger.error("Podcast RSS check failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to audit podcast RSS feed.",
        )


@router.post(
    "/generate-schema",
    response_model=PodcastSchemaGenerateResponse,
    status_code=status.HTTP_200_OK,
    summary="Synthesize Schema.org PodcastEpisode & PodcastSeries JSON-LD structured data",
)
def generate_podcast_schema_endpoint(payload: PodcastSchemaGenerateRequest) -> PodcastSchemaGenerateResponse:
    """Synthesizes compliant Schema.org PodcastEpisode JSON-LD with associatedMedia AudioObject and series details."""
    try:
        return _engine.generate_schema(payload)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        logger.error("Podcast schema generation failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate podcast schema.",
        )


@router.post(
    "/generate-webvtt",
    response_model=PodcastWebVTTGenerateResponse,
    status_code=status.HTTP_200_OK,
    summary="Synthesize W3C WebVTT transcript file with speaker cue labels and timestamps",
)
def generate_podcast_webvtt_endpoint(payload: PodcastWebVTTGenerateRequest) -> PodcastWebVTTGenerateResponse:
    """Synthesizes W3C WebVTT transcript cues for audio player synchronization and speech indexing."""
    _ensure_finite_segments(payload.segments)
    try:
        return _engine.generate_webvtt(payload)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        logger.error("Podcast WebVTT generation failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate podcast WebVTT.",
        )


@router.get(
    "/standards",
    response_model=PodcastStandardsResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve authoritative podcast specifications for Apple, Spotify & Google",
)
def get_podcast_standards_endpoint() -> PodcastStandardsResponse:
    """Returns technical criteria for RSS feeds, enclosures, artwork, and Schema.org audio markup."""
    try:
        return _engine.get_standards()
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Podcast SEO standards retrieval failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve podcast SEO standards.",
        )
