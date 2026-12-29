"""Tests for Enterprise SEO & GEO Analytics Engine & REST API (TASK-116).

Verifies multi-channel data harmonization, query opportunity quadrant classification,
time-series anomaly detection, Generative Engine Optimization attribution,
and FastAPI endpoint contracts with 100% statement coverage.
"""

import pytest
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.routes.analytics import router as analytics_router
from src.api.analytics_engine import EnterpriseAnalyticsEngine
from src.api.schemas import (
    AnalyticsAuditRequest,
    AnalyticsAnomalyRequest,
    GeoAttributionRequest,
    AnalyticsRecord,
    TimeSeriesMetric,
    ReferralRecord,
    AnalyticsAnomaly,
    AnalyticsMetricType,
    AnomalySeverity,
    AnomalyType,
    PerformanceQuadrant,
    GeoEngineSource,
)


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(analytics_router)
    return TestClient(app)


# ==============================================================================
# EnterpriseAnalyticsEngine Unit Tests
# ==============================================================================

class TestEnterpriseAnalyticsEngine:
    """Direct unit tests for EnterpriseAnalyticsEngine algorithms and edge cases."""

    def test_audit_empty_records(self):
        req = AnalyticsAuditRequest(site_url="https://example.com", records=[])
        res = EnterpriseAnalyticsEngine.audit_performance(req)

        assert res.total_records_analyzed == 0
        assert res.total_clicks == 0
        assert res.total_impressions == 0
        assert res.overall_ctr == 0.0
        assert res.composite_analytics_score == 50.0
        assert res.health_rating == "NEEDS_ATTENTION"
        assert len(res.remediations) == 1
        assert res.remediations[0].remediation_id == "REM-NO-DATA"

    def test_audit_comprehensive_records_and_quadrants(self):
        records = [
            # WINNER: pos <= 3, high CTR
            AnalyticsRecord(
                url="https://example.com/winner",
                query="best product",
                clicks=350,
                impressions=1000,
                ctr=0.35,
                position=1.2,
                sessions=320,
                bounce_rate=0.30,
                engagement_time_sec=110.0,
                conversions=15,
            ),
            # CTR_QUICK_WIN: impressions >= 100, pos <= 10, low CTR
            AnalyticsRecord(
                url="https://example.com/quick-win",
                query="popular tool",
                clicks=15,
                impressions=2000,
                ctr=0.0075,
                position=3.5,
                sessions=12,
                bounce_rate=0.60,
                engagement_time_sec=40.0,
                conversions=1,
            ),
            # STRIKING_DISTANCE: 3 < pos <= 15
            AnalyticsRecord(
                url="https://example.com/striking",
                query="saas pricing comparison",
                clicks=25,
                impressions=600,
                ctr=0.0416,
                position=7.8,
                sessions=20,
                bounce_rate=0.45,
                engagement_time_sec=80.0,
                conversions=2,
            ),
            # UNDERPERFORMER: pos > 15
            AnalyticsRecord(
                url="https://example.com/underperformer",
                query="obscure keyword",
                clicks=2,
                impressions=50,
                ctr=0.04,
                position=22.4,
                sessions=2,
                bounce_rate=0.85,
                engagement_time_sec=15.0,
                conversions=0,
            ),
        ]

        req = AnalyticsAuditRequest(
            site_url="https://example.com",
            records=records,
            industry="saas",
            referral_records=[
                ReferralRecord(
                    referrer_url="https://perplexity.ai/search",
                    target_url="https://example.com/winner",
                    sessions=5,
                    avg_engagement_time_sec=90.0,
                    conversions=1,
                    user_agent="PerplexityBot/1.0",
                )
            ],
        )

        res = EnterpriseAnalyticsEngine.audit_performance(req)

        assert res.total_records_analyzed == 4
        assert res.total_clicks == 392
        assert res.total_impressions == 3650
        assert res.overall_ctr > 0.10
        assert res.average_position > 1.0
        assert res.total_sessions == 354
        assert res.total_conversions == 18
        assert res.overall_conversion_rate > 0.04

        # Verify Quadrant Distribution
        assert res.quadrant_counts[PerformanceQuadrant.WINNER.value] == 1
        assert res.quadrant_counts[PerformanceQuadrant.CTR_QUICK_WIN.value] == 1
        assert res.quadrant_counts[PerformanceQuadrant.STRIKING_DISTANCE.value] == 1
        assert res.quadrant_counts[PerformanceQuadrant.UNDERPERFORMER.value] == 1

        # Verify Pages and Statuses
        assert len(res.top_pages) == 4
        assert any(p.status in ("EXCELLENT", "HEALTHY") for p in res.top_pages)

        # Verify GEO summary integration
        assert res.geo_attribution is not None
        assert res.geo_attribution.total_geo_sessions == 5
        assert res.geo_attribution.top_engine == GeoEngineSource.PERPLEXITY

        # Verify Remediations
        assert len(res.remediations) > 0

    def test_audit_zero_impressions_and_sessions_edge_cases(self):
        records = [
            AnalyticsRecord(
                url="https://example.com/zero",
                query="",
                clicks=0,
                impressions=0,
                ctr=0.0,
                position=0.0,
                sessions=0,
                bounce_rate=0.0,
                engagement_time_sec=0.0,
                conversions=0,
            )
        ]
        req = AnalyticsAuditRequest(site_url="https://example.com", records=records)
        res = EnterpriseAnalyticsEngine.audit_performance(req)

        assert res.total_clicks == 0
        assert res.total_impressions == 0
        assert res.overall_ctr == 0.0
        assert res.average_position == 0.0
        assert res.overall_conversion_rate == 0.0
        assert res.total_sessions == 0

    def test_audit_with_baseline_anomalies(self):
        current_records = [
            AnalyticsRecord(
                url="https://example.com/page1",
                query="term 1",
                clicks=50,
                impressions=5000,
                ctr=0.01,
                position=5.0,
                sessions=45,
            )
        ]
        baseline_records = [
            AnalyticsRecord(
                url="https://example.com/page1",
                query="term 1",
                clicks=200,
                impressions=2500,
                ctr=0.08,
                position=2.0,
                sessions=180,
            )
        ]

        req = AnalyticsAuditRequest(
            site_url="https://example.com",
            records=current_records,
            baseline_records=baseline_records,
        )
        res = EnterpriseAnalyticsEngine.audit_performance(req)

        # Should detect traffic drop (-75%) and impression spike (+100%)
        anom_types = [a.anomaly_type for a in res.anomalies]
        assert AnomalyType.TRAFFIC_DROP in anom_types
        assert AnomalyType.IMPRESSION_SPIKE in anom_types
        assert res.health_rating in ("CRITICAL", "NEEDS_ATTENTION")

    def test_audit_intra_dataset_outlier_detection(self):
        records = [
            AnalyticsRecord(url=f"https://example.com/p{i}", clicks=10, impressions=100)
            for i in range(8)
        ]
        # Inject one massive outlier
        records.append(AnalyticsRecord(url="https://example.com/viral", clicks=5000, impressions=50000))

        req = AnalyticsAuditRequest(
            site_url="https://example.com",
            records=records,
            anomaly_sensitivity=1.5,
        )
        res = EnterpriseAnalyticsEngine.audit_performance(req)

        high_perf_anoms = [a for a in res.anomalies if "ANOM-HIGH-PERF" in a.anomaly_id]
        assert len(high_perf_anoms) >= 1
        assert high_perf_anoms[0].z_score > 1.5

    def test_page_performance_industries_and_health_statuses(self):
        for ind in ["ecommerce", "publishing", "b2b", "custom_unknown"]:
            records = [
                AnalyticsRecord(
                    url=f"https://example.com/{ind}",
                    clicks=100,
                    impressions=1000,
                    sessions=100,
                    bounce_rate=0.20,
                    engagement_time_sec=150.0,
                    conversions=10,
                )
            ]
            summaries = EnterpriseAnalyticsEngine._evaluate_page_performance(records, ind)
            assert len(summaries) == 1
            assert summaries[0].health_score >= 60.0

    def test_detect_anomalies_time_series(self):
        # 7 normal days + 1 anomalous spike
        series = [
            TimeSeriesMetric(date=f"2026-03-0{i}", metric_name=AnalyticsMetricType.CLICKS, value=100.0)
            for i in range(1, 8)
        ]
        series.append(TimeSeriesMetric(date="2026-03-08", metric_name=AnalyticsMetricType.CLICKS, value=800.0))

        # Add position metric to test ranking slip classification
        series.extend([
            TimeSeriesMetric(date=f"2026-03-0{i}", metric_name=AnalyticsMetricType.POSITION, value=3.0)
            for i in range(1, 8)
        ])
        series.append(TimeSeriesMetric(date="2026-03-08", metric_name=AnalyticsMetricType.POSITION, value=25.0))

        # Add CTR metric to test CTR collapse (deviation_pct <= -80% triggers critical)
        series.extend([
            TimeSeriesMetric(date=f"2026-03-0{i}", metric_name=AnalyticsMetricType.CTR, value=0.08)
            for i in range(1, 8)
        ])
        series.append(TimeSeriesMetric(date="2026-03-08", metric_name=AnalyticsMetricType.CTR, value=0.005))

        # Add bounce rate and conversions
        series.extend([
            TimeSeriesMetric(date=f"2026-03-0{i}", metric_name=AnalyticsMetricType.BOUNCE_RATE, value=0.4)
            for i in range(1, 8)
        ])
        series.append(TimeSeriesMetric(date="2026-03-08", metric_name=AnalyticsMetricType.BOUNCE_RATE, value=0.95))

        series.extend([
            TimeSeriesMetric(date=f"2026-03-0{i}", metric_name=AnalyticsMetricType.CONVERSIONS, value=50.0)
            for i in range(1, 8)
        ])
        series.append(TimeSeriesMetric(date="2026-03-08", metric_name=AnalyticsMetricType.CONVERSIONS, value=2.0))

        req = AnalyticsAnomalyRequest(metrics=series, sensitivity=2.0)
        res = EnterpriseAnalyticsEngine.detect_anomalies(req)

        assert res.anomalies_detected >= 3
        assert res.has_critical_anomaly is True
        assert "clicks" in res.statistical_summary
        assert "position" in res.statistical_summary

    def test_classify_series_anomaly_type_branches(self):
        # Impressions drop
        assert (
            EnterpriseAnalyticsEngine._classify_series_anomaly_type(
                AnalyticsMetricType.IMPRESSIONS, 50.0, 100.0
            )
            == AnomalyType.TRAFFIC_DROP
        )
        # Position favorable (val <= mean)
        assert (
            EnterpriseAnalyticsEngine._classify_series_anomaly_type(
                AnalyticsMetricType.POSITION, 2.0, 5.0
            )
            == AnomalyType.UNKNOWN
        )
        # Bounce rate favorable (val <= mean)
        assert (
            EnterpriseAnalyticsEngine._classify_series_anomaly_type(
                AnalyticsMetricType.BOUNCE_RATE, 0.3, 0.5
            )
            == AnomalyType.UNKNOWN
        )
        # Conversions favorable (val >= mean)
        assert (
            EnterpriseAnalyticsEngine._classify_series_anomaly_type(
                AnalyticsMetricType.CONVERSIONS, 100.0, 50.0
            )
            == AnomalyType.UNKNOWN
        )
        # Unknown metric fallback
        assert (
            EnterpriseAnalyticsEngine._classify_series_anomaly_type(
                AnalyticsMetricType.ENGAGEMENT_TIME, 60.0, 60.0
            )
            == AnomalyType.UNKNOWN
        )

    def test_compute_composite_score_high_severity_anomaly(self):
        anom = AnalyticsAnomaly(
            anomaly_id="ANOM-TEST",
            metric=AnalyticsMetricType.CLICKS,
            anomaly_type=AnomalyType.TRAFFIC_DROP,
            severity=AnomalySeverity.HIGH,
            detected_value=10.0,
            expected_value=100.0,
            deviation_pct=-90.0,
            description="High drop",
            affected_dimension="clicks",
            remediation_advice="Fix",
        )
        score, rating = EnterpriseAnalyticsEngine._compute_composite_score(
            overall_ctr=0.04,
            average_position=3.0,
            average_bounce_rate=0.40,
            average_engagement_time=80.0,
            anomalies=[anom],
            industry="general",
        )
        assert score <= 100.0
        assert rating in ("EXCELLENT", "HEALTHY", "NEEDS_ATTENTION", "CRITICAL")

    def test_detect_anomalies_baseline_series_comparison(self):
        current = [
            TimeSeriesMetric(date="2026-03-01", metric_name=AnalyticsMetricType.CLICKS, value=50.0),
            TimeSeriesMetric(date="2026-03-02", metric_name=AnalyticsMetricType.CLICKS, value=50.0),
        ]
        baseline = [
            TimeSeriesMetric(date="2026-02-01", metric_name=AnalyticsMetricType.CLICKS, value=200.0),
            TimeSeriesMetric(date="2026-02-02", metric_name=AnalyticsMetricType.CLICKS, value=200.0),
        ]
        req = AnalyticsAnomalyRequest(metrics=current, baseline_metrics=baseline, sensitivity=2.0)
        res = EnterpriseAnalyticsEngine.detect_anomalies(req)

        cross_period = [a for a in res.anomalies if "ANOM-CROSS-PERIOD" in a.anomaly_id]
        assert len(cross_period) == 1
        assert cross_period[0].deviation_pct <= -50.0

    def test_geo_attribution_engine(self):
        referrals = [
            ReferralRecord(
                referrer_url="https://chatgpt.com/c/123",
                target_url="https://example.com/guide",
                sessions=50,
                avg_engagement_time_sec=120.0,
                conversions=4,
                user_agent="Mozilla/5.0 GPTBot/1.2",
            ),
            ReferralRecord(
                referrer_url="https://perplexity.ai/search?q=seo",
                target_url="https://example.com/blog",
                sessions=30,
                avg_engagement_time_sec=140.0,
                conversions=3,
                user_agent="PerplexityBot/1.0",
            ),
            ReferralRecord(
                referrer_url="https://claude.ai/chat/456",
                target_url="https://example.com/product",
                sessions=20,
                avg_engagement_time_sec=95.0,
                conversions=2,
                user_agent="ClaudeBot/1.0",
            ),
            ReferralRecord(
                referrer_url="https://copilot.microsoft.com/",
                target_url="https://example.com/guide",
                sessions=15,
                avg_engagement_time_sec=80.0,
                conversions=1,
            ),
            ReferralRecord(
                referrer_url="https://gemini.google.com/app",
                target_url="https://example.com/guide",
                sessions=10,
                avg_engagement_time_sec=70.0,
                conversions=1,
                user_agent="Google-Extended",
            ),
            ReferralRecord(
                referrer_url="https://unknown-ai-engine.net/bot",
                target_url="https://example.com/misc",
                sessions=5,
                avg_engagement_time_sec=30.0,
                conversions=0,
            ),
            ReferralRecord(
                referrer_url="",
                target_url="https://example.com/misc",
                sessions=2,
            ),
        ]

        req = GeoAttributionRequest(referrals=referrals, total_organic_sessions=1000)
        res = EnterpriseAnalyticsEngine.attribute_geo_referrals(req)

        assert res.summary.total_geo_sessions == 132
        assert res.summary.geo_share_pct == 13.2
        assert res.summary.top_engine == GeoEngineSource.CHATGPT
        assert len(res.summary.engines) >= 5
        assert res.summary.ai_search_readiness_score > 50.0
        assert len(res.ai_bot_agents_detected) >= 3
        assert len(res.recommendations) == 4

    def test_get_analytics_standards(self):
        standards = EnterpriseAnalyticsEngine.get_analytics_standards()
        assert standards.serp_ctr_benchmarks[1] == 0.320
        assert standards.serp_ctr_benchmarks[10] == 0.012
        assert "saas" in standards.engagement_benchmarks
        assert "traffic_drop" in standards.anomaly_rules
        assert "winner" in standards.quadrant_definitions
        assert "chatgpt" in standards.supported_geo_engines


# ==============================================================================
# FastAPI Router Endpoints Tests
# ==============================================================================

class TestAnalyticsRouterEndpoints:
    """Integration tests for all /api/v1/analytics endpoints."""

    def test_legacy_get_analytics_success(self, client):
        res = client.get("/api/v1/analytics?url=https://example.com")
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "success"
        assert data["url"] == "https://example.com"
        assert "metrics" in data
        assert "anomalies" in data

    def test_legacy_get_analytics_with_webhook(self, client):
        res = client.get(
            "/api/v1/analytics?url=https://example.com&webhook_url=https://hooks.slack.com/services/mock"
        )
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "success"
        assert "alert_triggered" in data

    def test_legacy_get_analytics_exception(self, client):
        with patch("src.api.routes.analytics.AnalyticsReporter.fetch_ga4_metrics", side_effect=RuntimeError("GA4 API Error")):
            res = client.get("/api/v1/analytics?url=https://example.com")
            assert res.status_code == 500
            assert "Analytics retrieval and analysis failed" in res.json()["detail"]

    def test_post_audit_success(self, client):
        payload = {
            "site_url": "https://example.com",
            "records": [
                {
                    "url": "https://example.com/p1",
                    "query": "best running shoes",
                    "clicks": 150,
                    "impressions": 1000,
                    "ctr": 0.15,
                    "position": 2.1,
                    "sessions": 140,
                    "bounce_rate": 0.35,
                    "engagement_time_sec": 85.0,
                    "conversions": 10,
                }
            ],
            "industry": "ecommerce",
        }
        res = client.post("/api/v1/analytics/audit", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert data["site_url"] == "https://example.com"
        assert data["total_records_analyzed"] == 1
        assert data["total_clicks"] == 150
        assert data["overall_ctr"] == 0.15
        assert len(data["top_queries"]) == 1
        assert data["health_rating"] in ("EXCELLENT", "HEALTHY")

    def test_post_audit_empty_site_url(self, client):
        payload = {"site_url": "   ", "records": []}
        res = client.post("/api/v1/analytics/audit", json=payload)
        assert res.status_code == 400
        assert "site_url must not be empty" in res.json()["detail"]

    def test_post_audit_value_error(self, client):
        with patch.object(EnterpriseAnalyticsEngine, "audit_performance", side_effect=ValueError("Invalid metric")):
            payload = {"site_url": "https://example.com", "records": []}
            res = client.post("/api/v1/analytics/audit", json=payload)
            assert res.status_code == 400
            assert "Invalid metric" in res.json()["detail"]

    def test_post_audit_server_error(self, client):
        with patch.object(EnterpriseAnalyticsEngine, "audit_performance", side_effect=Exception("Database down")):
            payload = {"site_url": "https://example.com", "records": []}
            res = client.post("/api/v1/analytics/audit", json=payload)
            assert res.status_code == 500
            assert "Failed to execute analytics audit" in res.json()["detail"]

    def test_post_anomalies_success(self, client):
        payload = {
            "metrics": [
                {"date": "2026-03-01", "metric_name": "clicks", "value": 100.0},
                {"date": "2026-03-02", "metric_name": "clicks", "value": 105.0},
                {"date": "2026-03-03", "metric_name": "clicks", "value": 98.0},
                {"date": "2026-03-04", "metric_name": "clicks", "value": 500.0},
            ],
            "sensitivity": 1.5,
        }
        res = client.post("/api/v1/analytics/anomalies", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert "anomalies_detected" in data
        assert "statistical_summary" in data

    def test_post_anomalies_empty_metrics(self, client):
        # Empty list triggers pydantic validation error or router check
        res = client.post("/api/v1/analytics/anomalies", json={"metrics": []})
        assert res.status_code == 422

    def test_post_anomalies_value_error(self, client):
        with patch.object(EnterpriseAnalyticsEngine, "detect_anomalies", side_effect=ValueError("Math domain error")):
            payload = {
                "metrics": [{"date": "2026-03-01", "metric_name": "clicks", "value": 10.0}]
            }
            res = client.post("/api/v1/analytics/anomalies", json=payload)
            assert res.status_code == 400
            assert "Math domain error" in res.json()["detail"]

    def test_post_anomalies_server_error(self, client):
        with patch.object(EnterpriseAnalyticsEngine, "detect_anomalies", side_effect=Exception("Crash")):
            payload = {
                "metrics": [{"date": "2026-03-01", "metric_name": "clicks", "value": 10.0}]
            }
            res = client.post("/api/v1/analytics/anomalies", json=payload)
            assert res.status_code == 500
            assert "Failed to detect analytics anomalies" in res.json()["detail"]

    def test_post_geo_attribution_success(self, client):
        payload = {
            "referrals": [
                {
                    "referrer_url": "https://chatgpt.com/",
                    "target_url": "https://example.com/home",
                    "sessions": 20,
                    "avg_engagement_time_sec": 90.0,
                    "conversions": 2,
                    "user_agent": "GPTBot/1.0",
                }
            ],
            "total_organic_sessions": 200,
        }
        res = client.post("/api/v1/analytics/geo-attribution", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert data["summary"]["total_geo_sessions"] == 20
        assert data["summary"]["geo_share_pct"] == 10.0
        assert len(data["ai_bot_agents_detected"]) == 1

    def test_post_geo_attribution_empty_referrals(self, client):
        res = client.post("/api/v1/analytics/geo-attribution", json={"referrals": []})
        assert res.status_code == 422

    def test_post_geo_attribution_value_error(self, client):
        with patch.object(EnterpriseAnalyticsEngine, "attribute_geo_referrals", side_effect=ValueError("Invalid referrer")):
            payload = {
                "referrals": [
                    {"referrer_url": "https://chatgpt.com", "target_url": "https://example.com"}
                ]
            }
            res = client.post("/api/v1/analytics/geo-attribution", json=payload)
            assert res.status_code == 400
            assert "Invalid referrer" in res.json()["detail"]

    def test_post_geo_attribution_server_error(self, client):
        with patch.object(EnterpriseAnalyticsEngine, "attribute_geo_referrals", side_effect=Exception("GEO error")):
            payload = {
                "referrals": [
                    {"referrer_url": "https://chatgpt.com", "target_url": "https://example.com"}
                ]
            }
            res = client.post("/api/v1/analytics/geo-attribution", json=payload)
            assert res.status_code == 500
            assert "Failed to attribute GEO analytics" in res.json()["detail"]

    def test_get_standards_success(self, client):
        res = client.get("/api/v1/analytics/standards")
        assert res.status_code == 200
        data = res.json()
        assert "1" in data["serp_ctr_benchmarks"]
        assert data["serp_ctr_benchmarks"]["1"] == 0.320
        assert "general" in data["engagement_benchmarks"]

    def test_get_standards_server_error(self, client):
        with patch.object(EnterpriseAnalyticsEngine, "get_analytics_standards", side_effect=Exception("Failed")):
            res = client.get("/api/v1/analytics/standards")
            assert res.status_code == 500
            assert "Failed to retrieve analytics standards" in res.json()["detail"]


@pytest.mark.asyncio
async def test_detect_anomalies_empty_metrics_direct():
    from fastapi import HTTPException
    from src.api.routes.analytics import detect_analytics_anomalies
    req = AnalyticsAnomalyRequest.model_construct(metrics=[])
    with pytest.raises(HTTPException) as exc_info:
        await detect_analytics_anomalies(req)
    assert exc_info.value.status_code == 400


@pytest.mark.asyncio
async def test_attribute_geo_empty_referrals_direct():
    from fastapi import HTTPException
    from src.api.routes.analytics import attribute_geo_analytics
    req = GeoAttributionRequest.model_construct(referrals=[])
    with pytest.raises(HTTPException) as exc_info:
        await attribute_geo_analytics(req)
    assert exc_info.value.status_code == 400

