"""
FastAPI router for Edge / CDN Dynamic Prerendering & Anti-Cloaking Crawler Routing (TASK-099).

Provides endpoints for:
- Crawler User-Agent detection and classification
- Edge routing evaluation (pass-through vs prerender upstream)
- Google Anti-Cloaking content parity audits
- Edge/CDN proxy configuration generation (Cloudflare, Fastly, Nginx, Apache, Next.js)
- Authoritative standards and guidelines catalog
"""

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.edge_prerender_engine import EdgePrerenderEngine
from src.api.schemas import (
    BotDetectionRequest,
    BotDetectionResponse,
    ContentParityRequest,
    ContentParityResponse,
    EdgePrerenderCatalogResponse,
    EdgeRuleGenerateRequest,
    EdgeRuleGenerateResponse,
    PrerenderDecisionRequest,
    PrerenderDecisionResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.EdgePrerender")

edge_prerender_router = APIRouter(
    prefix="/api/v1/edge-prerender",
    tags=["edge-prerender"],
)
router = edge_prerender_router



@edge_prerender_router.post(
    "/detect-bot",
    response_model=BotDetectionResponse,
    summary="Detect and classify crawler User-Agent",
    status_code=status.HTTP_200_OK,
)
async def detect_bot_endpoint(request: BotDetectionRequest) -> BotDetectionResponse:
    """Classifies incoming User-Agent into search engine, AI crawler, social bot, SEO tool, or browser."""
    try:
        return EdgePrerenderEngine.detect_crawler(request.user_agent)
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error classifying user agent '%s': %s", request.user_agent, e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to classify User-Agent.",
        )


@edge_prerender_router.post(
    "/evaluate-route",
    response_model=PrerenderDecisionResponse,
    summary="Evaluate Edge/CDN routing decision",
    status_code=status.HTTP_200_OK,
)
async def evaluate_route_endpoint(request: PrerenderDecisionRequest) -> PrerenderDecisionResponse:
    """Evaluates request URL, User-Agent, and headers to decide between edge pass-through and prerender upstream."""
    try:
        if not request.url or not request.url.strip():
            raise ValueError("URL cannot be empty.")
        return EdgePrerenderEngine.evaluate_routing(request)
    except HTTPException:
        raise
    except ValueError as ve:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as e:
        logger.error("Error evaluating edge prerender route for '%s': %s", request.url, e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to evaluate edge routing.",
        )


@edge_prerender_router.post(
    "/audit-parity",
    response_model=ContentParityResponse,
    summary="Audit pre-rendered vs client HTML for Google Anti-Cloaking compliance",
    status_code=status.HTTP_200_OK,
)
async def audit_parity_endpoint(request: ContentParityRequest) -> ContentParityResponse:
    """Audits DOM differential parity between bot snapshot and human client HTML to detect cloaking violations."""
    try:
        if not request.url or not request.url.strip():
            raise ValueError("URL cannot be empty.")
        if not request.prerendered_html or not request.client_html:
            raise ValueError("Both prerendered_html and client_html must be provided.")
        return EdgePrerenderEngine.audit_parity(request)
    except HTTPException:
        raise
    except ValueError as ve:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as e:
        logger.error("Error auditing anti-cloaking content parity for '%s': %s", request.url, e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to audit content parity.",
        )


@edge_prerender_router.post(
    "/generate-rules",
    response_model=EdgeRuleGenerateResponse,
    summary="Generate Edge/CDN reverse proxy configuration",
    status_code=status.HTTP_200_OK,
)
async def generate_rules_endpoint(request: EdgeRuleGenerateRequest) -> EdgeRuleGenerateResponse:
    """Generates production-ready proxy code for Cloudflare Workers, Fastly VCL, Nginx, Apache, or Next.js."""
    try:
        return EdgePrerenderEngine.generate_rules(request)
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error generating edge proxy rules for '%s': %s", request.platform, e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate edge rules.",
        )


@edge_prerender_router.get(
    "/catalog",
    response_model=EdgePrerenderCatalogResponse,
    summary="Authoritative catalog of crawlers, platforms, and cloaking guidelines",
    status_code=status.HTTP_200_OK,
)
async def catalog_endpoint() -> EdgePrerenderCatalogResponse:
    """Returns recognized crawlers, ignored static extensions, and Google Anti-Cloaking policy rules."""
    try:
        return EdgePrerenderEngine.get_catalog()
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error retrieving edge prerender catalog: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve catalog.",
        )
