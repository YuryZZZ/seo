"""Unit tests for AnalyticsIteration GA4 integration and Orchestrator Phase 4/9 wiring."""

import asyncio
from unittest.mock import MagicMock, patch

from src.analytics_iteration import AnalyticsIteration
from src.orchestrator import SEOGEOOrchestrator


def test_analytics_iteration_fetch_real_ga4_missing_config():
    tracker = AnalyticsIteration()
    res_no_prop = tracker.fetch_real_ga4_analytics()
    assert res_no_prop["status"] == "error"
    assert "property_id" in res_no_prop["error"]

    tracker_prop = AnalyticsIteration(config={"ga4_property_id": "123456"})
    res_no_creds = tracker_prop.fetch_real_ga4_analytics()
    assert res_no_creds["status"] == "error"
    assert "credentials" in res_no_creds["error"]


def test_analytics_iteration_fetch_real_ga4_success():
    tracker = AnalyticsIteration(
        config={
            "ga4_property_id": "123456",
            "ga4_access_token": "ya29.test-token",
        }
    )
    mock_client = MagicMock()
    mock_client.get_page_performance.return_value = {
        "status": "ok",
        "property_id": "properties/123456",
        "rows": [{"pagePath": "/seo", "screenPageViews": 250}],
        "row_count": 1,
    }
    mock_client.get_organic_traffic.return_value = {
        "status": "ok",
        "totals": {"sessions": 120, "ai_referral_sessions": 15},
    }

    with patch("src.apis.google_analytics.GoogleAnalyticsClient", return_value=mock_client) as mock_cls:
        res = tracker.fetch_real_ga4_analytics(path_prefix="/seo", include_organic_traffic=True)

    mock_cls.assert_called_once()
    mock_client.get_page_performance.assert_called_once_with(
        property_id="123456",
        start_date="30daysAgo",
        end_date="today",
        limit=50,
        path_prefix="/seo",
    )
    mock_client.get_organic_traffic.assert_called_once_with(
        property_id="123456",
        start_date="30daysAgo",
        end_date="today",
        limit=50,
    )
    assert res["status"] == "ok"
    assert res["page_performance"]["row_count"] == 1
    assert res["organic_traffic"]["totals"]["ai_referral_sessions"] == 15


def test_orchestrator_phase_4_and_phase_9_real_wiring():
    orch = SEOGEOOrchestrator()

    p4 = asyncio.run(
        orch.execute_phase(
            4,
            {
                "focus_keyword": "technical seo",
                "target_url": "https://example.com/technical-seo",
                "content": "Google Cloud SQL improves crawlability, indexing, and core web vitals.",
            },
        )
    )
    assert p4["status"] == "completed"
    assert p4["bluf_paragraph"]
    assert p4["meta_description"]
    assert isinstance(p4["ai_tells_detected"], list)
    assert isinstance(p4["optimization_suggestions"], list)

    p9 = asyncio.run(
        orch.execute_phase(
            9,
            {
                "target_url": "https://example.com/technical-seo",
                "target_keywords": ["technical seo"],
                "content_goal": "lead_gen",
                "content_type": "landing_page",
            },
        )
    )
    assert p9["status"] == "completed"
    assert p9["tracking_implemented"] is True
    assert p9["reporting_configured"] is True
    assert len(p9["ga4_events"]) >= 5
    assert p9["gsc_mapping"]["url"] == "https://example.com/technical-seo"
    assert p9["target_conversion_event"] == "generate_lead"
    assert p9["bounce_rate_benchmark"] == 40.0
    assert p9["validation_gates_run"] == 12
