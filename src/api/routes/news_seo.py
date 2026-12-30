"""FastAPI Router for Enterprise News & Editorial Publishing SEO Engine."""

from __future__ import annotations

import logging
from fastapi import APIRouter, HTTPException, status

from src.news_seo import EnterpriseNewsSEOEngine
from src.api.schemas import (
    LiveBlogGenerateRequest,
    LiveBlogGenerateResponse,
    NewsArticleAuditRequest,
    NewsSEOAuditResponse,
    NewsSchemaGenerateRequest,
    NewsSchemaGenerateResponse,
    NewsStandardsResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.NewsSEO")
router = APIRouter(prefix="/api/v1/news", tags=["news-seo"])
_engine = EnterpriseNewsSEOEngine()


@router.post(
    "/audit",
    response_model=NewsSEOAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit news article for Google News and Google Discover readiness",
)
def audit_news_article_endpoint(payload: NewsArticleAuditRequest) -> NewsSEOAuditResponse:
    """Evaluates freshness, dateline, headline clickbait, Discover visuals, E-E-A-T, and paywall compliance."""
    try:
        return _engine.audit_news_seo(payload)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        logger.error("News SEO audit failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to audit news article.",
        )


@router.post(
    "/generate-schema",
    response_model=NewsSchemaGenerateResponse,
    status_code=status.HTTP_200_OK,
    summary="Synthesize Schema.org NewsArticle JSON-LD structured data",
)
def generate_news_schema_endpoint(payload: NewsSchemaGenerateRequest) -> NewsSchemaGenerateResponse:
    """Synthesizes compliant Schema.org NewsArticle JSON-LD with author, publisher, dateline, and paywall."""
    try:
        return _engine.generate_news_schema(payload)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        logger.error("News schema generation failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate news schema.",
        )


@router.post(
    "/generate-liveblog",
    response_model=LiveBlogGenerateResponse,
    status_code=status.HTTP_200_OK,
    summary="Synthesize Schema.org LiveBlogPosting JSON-LD structured data",
)
def generate_liveblog_schema_endpoint(payload: LiveBlogGenerateRequest) -> LiveBlogGenerateResponse:
    """Synthesizes compliant Schema.org LiveBlogPosting JSON-LD with live updates array."""
    try:
        return _engine.generate_liveblog_schema(payload)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        logger.error("LiveBlog schema generation failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate liveblog schema.",
        )


@router.get(
    "/standards",
    response_model=NewsStandardsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get authoritative Google News, Discover, and Publisher Center standards",
)
def get_standards_catalog_endpoint() -> NewsStandardsResponse:
    """Returns authoritative technical specifications for Google News, Discover feeds, and paywalls."""
    try:
        return _engine.get_standards_catalog()
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("News SEO standards retrieval failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve news SEO standards.",
        )
