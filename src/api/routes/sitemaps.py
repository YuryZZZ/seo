"""
FastAPI Router for XML Sitemaps, Index Partitioning & Robots.txt Directives (TASK-085).
"""

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.schemas import (
    RobotsPathTestRequest,
    RobotsPathTestResponse,
    RobotsTxtGenerateRequest,
    RobotsTxtGenerateResponse,
    SitemapGenerateRequest,
    SitemapGenerateResponse,
)
from src.api.sitemap_engine import SitemapEngine

logger = logging.getLogger("SEO_GEO_Framework.Routes.Sitemaps")

sitemaps_router = APIRouter(tags=["XML Sitemaps & Robots.txt Directives"])


@sitemaps_router.post(
    "/api/v1/sitemaps/generate",
    response_model=SitemapGenerateResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate XML Sitemap or Partitioned Index",
    description=(
        "Compiles URL entries into standard Sitemaps 0.9 XML. Supports Google Image "
        "and Google News extensions, lastmod, changefreq, priority, and automatically "
        "partitions into a <sitemapindex> when exceeding partition limits."
    ),
)
def generate_sitemap(request: SitemapGenerateRequest) -> SitemapGenerateResponse:
    try:
        return SitemapEngine.partition_sitemap(request)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to generate XML sitemap: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate XML sitemap.",
        )


@sitemaps_router.post(
    "/api/v1/robots/generate",
    response_model=RobotsTxtGenerateResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate RFC 9309 Compliant robots.txt",
    description="Render a structured robots.txt string from user-agent groups, directives, and sitemaps.",
)
@sitemaps_router.post(
    "/api/v1/sitemaps/robots/generate",
    response_model=RobotsTxtGenerateResponse,
    status_code=status.HTTP_200_OK,
    include_in_schema=False,
)
def generate_robots_txt(request: RobotsTxtGenerateRequest) -> RobotsTxtGenerateResponse:
    try:
        content = SitemapEngine.generate_robots_txt(request)
        return RobotsTxtGenerateResponse(
            content=content,
            rule_count=len(request.rules),
            sitemap_count=len(request.sitemaps),
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to generate robots.txt: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate robots.txt.",
        )


@sitemaps_router.post(
    "/api/v1/robots/test",
    response_model=RobotsPathTestResponse,
    status_code=status.HTTP_200_OK,
    summary="Test Crawler Access for URL Path",
    description=(
        "Evaluates whether a given crawler user-agent is allowed or disallowed "
        "to access a specific URL path according to robots.txt RFC 9309 rules."
    ),
)
@sitemaps_router.post(
    "/api/v1/sitemaps/robots/test",
    response_model=RobotsPathTestResponse,
    status_code=status.HTTP_200_OK,
    include_in_schema=False,
)
def test_robots_path(request: RobotsPathTestRequest) -> RobotsPathTestResponse:
    try:
        return SitemapEngine.test_robots_path(request)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to evaluate robots.txt path: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to evaluate robots.txt path.",
        )
