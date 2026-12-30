"""FastAPI Router for Enterprise SEO & GEO Analytics Engine (TASK-116).

Provides endpoints for unified GSC + GA4 performance auditing, statistical anomaly
detection, Generative Engine Optimization (GEO) referral attribution, and authoritative
industry benchmarks. Preserves backward compatibility with legacy reporting.
"""

import logging
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Query, status

from src.api.analytics_engine import EnterpriseAnalyticsEngine
from src.api.schemas import (
    AnalyticsAuditRequest,
    AnalyticsAuditResponse,
    AnalyticsAnomalyRequest,
    AnalyticsAnomalyResponse,
    GeoAttributionRequest,
    GeoAttributionResponse,
    AnalyticsStandardsResponse,
)

from src.analytics.reporter import AnalyticsReporter, ReportConfig

logger = logging.getLogger("SEO_GEO_Framework.Routes.Analytics")

router = APIRouter(prefix="/api/v1", tags=["analytics"])


# ==============================================================================
# Legacy Compatibility Endpoint
# ==============================================================================

@router.get("/analytics", response_model=Dict[str, Any])
async def get_combined_analytics(
    url: str = Query(..., description="The target URL to fetch analytics for"),
    property_id: str = Query("123456", description="The GA4 property ID"),
    webhook_url: Optional[str] = Query(None, description="Optional alert notification webhook URL"),
) -> Dict[str, Any]:
    """Returns combined GA4 user behavioral metrics and GSC performance metrics.

    Automatically checks for traffic anomalies.
    """
    try:
        config = ReportConfig(property_id=property_id, webhook_url=webhook_url)
        reporter = AnalyticsReporter(config)

        # Simulating GSC data retrieval (or using query inputs in a real scenario)
        gsc_data = {
            "clicks": 120,
            "impressions": 2400,
            "ctr": 0.05,
            "position": 4.2,
        }

        # Baseline data for anomaly check
        baseline_data = {
            "clicks": 200,
            "pageviews": 2000,
        }

        ga4_metrics = reporter.fetch_ga4_metrics(url)
        merged = reporter.merge_ga4_and_gsc(ga4_metrics, gsc_data)
        anomalies = reporter.detect_traffic_anomalies(merged, baseline_data)

        # If webhook is active and anomaly exists, trigger alert
        alert_triggered = False
        if anomalies["anomaly_detected"] and webhook_url:
            alert_triggered = reporter.trigger_anomaly_alert(anomalies, url)

        return {
            "status": "success",
            "url": url,
            "metrics": merged,
            "anomalies": anomalies,
            "alert_triggered": alert_triggered,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Analytics retrieval and analysis failed: %s", e, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail="Analytics retrieval and analysis failed.",
        )


# ==============================================================================
# Enterprise Analytics Endpoints (TASK-116)
# ==============================================================================

@router.post(
    "/analytics/audit",
    response_model=AnalyticsAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Multi-channel SEO and GEO performance audit",
    description="Harmonizes GSC search queries, landing pages, GA4 engagement, and AI referrals. Classifies opportunities into performance quadrants and generates prioritized remediations.",
)
async def audit_analytics_performance(request: AnalyticsAuditRequest) -> AnalyticsAuditResponse:
    """Executes a multi-channel SEO & GEO audit."""
    if not request.site_url or not request.site_url.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="site_url must not be empty.",
        )

    try:
        response = EnterpriseAnalyticsEngine.audit_performance(request)
        return response
    except ValueError as ve:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to execute analytics audit: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to execute analytics audit.",
        )


@router.post(
    "/analytics/anomalies",
    response_model=AnalyticsAnomalyResponse,
    status_code=status.HTTP_200_OK,
    summary="Statistical time-series anomaly detection",
    description="Detects statistical anomalies across clicks, impressions, CTR, position, and engagement using Z-scores and cross-period comparisons.",
)
async def detect_analytics_anomalies(request: AnalyticsAnomalyRequest) -> AnalyticsAnomalyResponse:
    """Detects statistical metric anomalies in time-series data."""
    if not request.metrics:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one time series metric must be provided.",
        )

    try:
        response = EnterpriseAnalyticsEngine.detect_anomalies(request)
        return response
    except ValueError as ve:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to detect analytics anomalies: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to detect analytics anomalies.",
        )


@router.post(
    "/analytics/geo-attribution",
    response_model=GeoAttributionResponse,
    status_code=status.HTTP_200_OK,
    summary="Generative AI & GEO referral engine attribution",
    description="Attributes inbound sessions from Perplexity, ChatGPT, Claude, Copilot, Gemini, and detects AI crawler user agents.",
)
async def attribute_geo_analytics(request: GeoAttributionRequest) -> GeoAttributionResponse:
    """Attributes generative AI referrals and evaluates citation readiness."""
    if not request.referrals:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one referral record must be provided.",
        )

    try:
        response = EnterpriseAnalyticsEngine.attribute_geo_referrals(request)
        return response
    except ValueError as ve:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to attribute GEO analytics: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to attribute GEO analytics.",
        )


@router.get(
    "/analytics/standards",
    response_model=AnalyticsStandardsResponse,
    status_code=status.HTTP_200_OK,
    summary="Authoritative analytics benchmarks and anomaly rules",
    description="Returns industry-standard CTR curves by SERP position (1-10), GA4 engagement benchmarks, anomaly thresholds, and quadrant definitions.",
)
async def get_analytics_standards() -> AnalyticsStandardsResponse:
    """Retrieves authoritative analytics benchmarks and anomaly rules."""
    try:
        return EnterpriseAnalyticsEngine.get_analytics_standards()
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to retrieve analytics standards: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve analytics standards.",
        )
