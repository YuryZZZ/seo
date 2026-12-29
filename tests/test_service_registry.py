"""Tests for service contract and cost registry."""

from unittest.mock import MagicMock

from src.apis import GoogleAnalyticsAPI, GoogleAnalyticsClient
from src.apis.service_registry import SERVICE_REGISTRY, estimate_service_cost, get_service_contract
from src.analytics.reporter import AnalyticsReporter, ReportConfig


def test_required_services_present():
    required = {
        "taskbus_postgres",
        "google_search_console",
        "google_analytics",
        "google_custom_search",
        "brave_search",
        "tavily_search",
        "perplexity_search",
        "glm_search",
        "youtube_data_api",
    }
    assert required.issubset(set(SERVICE_REGISTRY.keys()))


def test_contract_has_required_fields():
    contract = get_service_contract("brave_search")
    assert contract.owner
    assert contract.tier in {"tier_0", "tier_1", "tier_2"}
    assert contract.timeout_s > 0
    assert contract.retry_policy.max_attempts >= 1
    assert contract.cost_policy.unit


def test_cost_estimator():
    assert estimate_service_cost("google_search_console", 1000) == 0.0
    assert estimate_service_cost("google_analytics", 1000) == 0.0
    assert estimate_service_cost("perplexity_search", 50) == 1.0


def test_google_analytics_exports_and_contract():
    assert GoogleAnalyticsAPI is GoogleAnalyticsClient
    contract = get_service_contract("google_analytics")
    assert contract.module_path == "src/apis/google_analytics.py"
    assert contract.required_env == ["GA4_PROPERTY_ID"]
    assert contract.base_url == "https://analyticsdata.googleapis.com/v1beta"


def test_analytics_reporter_uses_ga4_client_and_falls_back(monkeypatch):
    for key in ("GA4_ACCESS_TOKEN", "GOOGLE_ANALYTICS_ACCESS_TOKEN", "GOOGLE_ANALYTICS_API_KEY", "GCP_ACCESS_TOKEN", "GOOGLE_APPLICATION_CREDENTIALS"):
        monkeypatch.delenv(key, raising=False)

    reporter_unconfigured = AnalyticsReporter(ReportConfig(property_id="987654"))
    fallback = reporter_unconfigured.fetch_ga4_metrics("https://example.com/seo-guide", days=14)
    assert fallback["status"] == "inferred_ga4_metrics"
    assert fallback["period_days"] == 14

    fake_client = MagicMock()
    fake_client._auth_mode = "bearer_token"
    fake_client.get_page_performance.return_value = {
        "status": "ok",
        "property_id": "properties/987654",
        "rows": [
            {
                "pagePath": "/seo-guide",
                "pageTitle": "SEO Guide",
                "screenPageViews": 420,
                "bounceRate": 0.31,
                "averageSessionDuration": 185.25,
            }
        ],
    }
    reporter_live = AnalyticsReporter(ReportConfig(property_id="987654"), ga4_client=fake_client)
    live = reporter_live.fetch_ga4_metrics("https://example.com/seo-guide", days=14)
    assert live["status"] == "ga4_live"
    assert live["pageviews"] == 420
    assert live["bounce_rate"] == 0.31
    assert live["average_engagement_time_sec"] == 185.25
    fake_client.get_page_performance.assert_called_once_with(
        property_id="987654",
        start_date="14daysAgo",
        end_date="today",
        limit=50,
        path_prefix="/seo-guide",
    )
