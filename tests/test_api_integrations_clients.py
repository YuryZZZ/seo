"""Tests for contract-backed API integration clients."""

from unittest.mock import MagicMock

from src.apis import GoogleAnalyticsAPI, GoogleAnalyticsClient
from src.apis.brave_search import BraveSearchAPI
from src.apis.google_custom_search import GoogleCustomSearchAPI
from src.apis.google_search_console import GoogleSearchConsoleAPI
from src.apis.glm_search import GLMSearchAPI
from src.apis.perplexity_search import PerplexitySearchAPI
from src.apis.tavily_search import TavilySearchAPI
from src.apis.youtube import YouTubeDataAPI
from src.apis.service_registry import reset_service_budget


def _mock_ok_payload(client, payload):
    client.client.rate_limiter.wait = lambda: None
    response = MagicMock()
    response.raise_for_status.return_value = None
    response.text = "ok"
    response.json.return_value = payload
    client.client.session.request = MagicMock(return_value=response)


def test_google_custom_search_query():
    reset_service_budget("google_custom_search")
    api = GoogleCustomSearchAPI(api_key="test-key", search_engine_id="test-cx")
    _mock_ok_payload(api, {"items": []})
    result = api.search("best seo tools")
    assert result["status"] == "ok"
    assert result["query"] == "best seo tools"
    assert result["budget"]["service_name"] == "google_custom_search"


def test_brave_search_query():
    reset_service_budget("brave_search")
    api = BraveSearchAPI(api_key="test-key")
    _mock_ok_payload(api, {"web": {"results": []}})
    result = api.search_web("seo automation")
    assert result["status"] == "ok"
    assert result["query"] == "seo automation"
    assert result["budget"]["service_name"] == "brave_search"


def test_tavily_search_query():
    reset_service_budget("tavily_search")
    api = TavilySearchAPI(api_key="test-key")
    _mock_ok_payload(api, {"results": []})
    result = api.search("seo automation")
    assert result["status"] == "ok"
    assert result["query"] == "seo automation"
    assert result["budget"]["service_name"] == "tavily_search"


def test_perplexity_search_query():
    reset_service_budget("perplexity_search")
    api = PerplexitySearchAPI(api_key="test-key")
    _mock_ok_payload(api, {"choices": [{"message": {"content": "ok"}}]})
    result = api.search("seo automation")
    assert result["status"] == "ok"
    assert result["query"] == "seo automation"
    assert result["budget"]["service_name"] == "perplexity_search"


def test_glm_search_query():
    reset_service_budget("glm_search")
    api = GLMSearchAPI(api_key="test-key")
    _mock_ok_payload(api, {"choices": [{"message": {"content": "ok"}}]})
    result = api.search("seo automation")
    assert result["status"] == "ok"
    assert result["query"] == "seo automation"
    assert result["budget"]["service_name"] == "glm_search"


def test_youtube_video_details():
    reset_service_budget("youtube_data_api")
    api = YouTubeDataAPI(api_key="test-key")
    _mock_ok_payload(api, {"items": []})
    result = api.get_video_details("abc123")
    assert result["status"] == "ok"
    assert result["video_id"] == "abc123"
    assert result["budget"]["service_name"] == "youtube_data_api"


def test_gsc_search_analytics():
    reset_service_budget("google_search_console")
    api = GoogleSearchConsoleAPI(api_key="test-key")
    _mock_ok_payload(api, {"rows": []})
    result = api.get_search_analytics("https://example.com", "2026-01-01", "2026-01-31")
    assert result["status"] == "ok"
    assert result["site_url"] == "https://example.com"
    assert result["budget"]["service_name"] == "google_search_console"


def test_google_analytics_registry_export_and_budget():
    reset_service_budget("google_analytics")
    assert GoogleAnalyticsAPI is GoogleAnalyticsClient
    client = GoogleAnalyticsAPI(access_token="ya29.test-token", property_id="123456")
    client.rate_limiter.wait = lambda: None
    response = MagicMock()
    response.status_code = 200
    response.text = '{"rows": []}'
    response.json.return_value = {"rows": []}
    client.session.request = MagicMock(return_value=response)

    result = client.get_page_performance()
    assert result["status"] == "empty"
    assert client.contract is not None
    assert client.contract.service_name == "google_analytics"
    assert client.last_budget_event is not None
    assert client.last_budget_event.service_name == "google_analytics"
