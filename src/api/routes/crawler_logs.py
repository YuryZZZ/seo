"""FastAPI router for Search Engine Bot Log File & Crawl Budget Intelligence Engine (TASK-091)."""

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.crawler_log_engine import CrawlerLogEngine
from src.api.schemas import (
    BotVerificationRequest,
    BotVerificationResponse,
    CrawlerCatalogResponse,
    CrawlerLogAnalyzeRequest,
    CrawlerLogAnalyzeResponse,
)

logger = logging.getLogger(__name__)

crawler_logs_router = APIRouter(prefix="/api/v1/crawler-logs", tags=["Crawler Logs"])
router = crawler_logs_router


@crawler_logs_router.post(
    "/analyze",
    response_model=CrawlerLogAnalyzeResponse,
    status_code=status.HTTP_200_OK,
    summary="Analyze server access logs for bot crawl activity and budget efficiency",
    description="Parses Combined/Common/JSON log lines or structured entries, profiles bot behavior, detects crawl waste, and calculates crawl health.",
)
async def analyze_crawler_logs(request: CrawlerLogAnalyzeRequest) -> CrawlerLogAnalyzeResponse:
    """Analyze server logs for search engine bots and AI scrapers."""
    if not request.raw_logs and not request.entries:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one of 'raw_logs' or 'entries' must be provided.",
        )
    try:
        return CrawlerLogEngine.analyze_logs(request)
    except ValueError as ve:
        logger.warning(f"Crawler log analysis validation error: {ve}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as e:
        logger.error(f"Unexpected error during crawler log analysis: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to analyze crawler logs: {str(e)}",
        )


@crawler_logs_router.post(
    "/verify-ip",
    response_model=BotVerificationResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify authenticity of an IP address claiming to be a search bot",
    description="Performs reverse DNS and hostname signature verification to confirm genuine Googlebot, Bingbot, or AI crawler origin vs spoofers.",
)
async def verify_bot_ip(request: BotVerificationRequest) -> BotVerificationResponse:
    """Verify crawler IP authenticity against reverse DNS signatures."""
    if not request.ip.strip() or not request.user_agent.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Both 'ip' and 'user_agent' are required fields.",
        )
    try:
        return CrawlerLogEngine.verify_bot_authenticity(request.ip, request.user_agent)
    except ValueError as ve:
        logger.warning(f"Bot verification validation error: {ve}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as e:
        logger.error(f"Unexpected error during bot IP verification: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to verify bot IP: {str(e)}",
        )


@crawler_logs_router.get(
    "/bots",
    response_model=CrawlerCatalogResponse,
    status_code=status.HTTP_200_OK,
    summary="Get catalog of recognized search crawlers and robots.txt directives",
    description="Returns metadata on search engine spiders, AI scrapers, SEO audit bots, and recommended robots.txt rules.",
)
async def get_crawler_catalog() -> CrawlerCatalogResponse:
    """Retrieve recognized crawlers catalog and control directives."""
    try:
        return CrawlerLogEngine.get_catalog()
    except Exception as e:
        logger.error(f"Unexpected error fetching crawler catalog: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch crawler catalog: {str(e)}",
        )
