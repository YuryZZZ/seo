"""Unit and integration tests for GoogleSearchClient."""

import pytest
responses = pytest.importorskip("responses")
import requests
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock

from src.api.google_search_client import GoogleSearchClient


@pytest.fixture
def mock_search_response():
    return {
        "searchInformation": {
            "totalResults": "1520000",
            "searchTime": 0.35,
            "formattedTotalResults": "1,520,000",
            "formattedSearchTime": "0.35"
        },
        "items": [
            {
                "title": "Example Result 1",
                "link": "https://example.com/page1",
                "snippet": "Snippet 1"
            },
            {
                "title": "Example Result 2",
                "link": "https://example.com/page2",
                "snippet": "Snippet 2"
            }
        ]
    }


def test_init_explicit_keys():
    client = GoogleSearchClient(api_key="test_api_key", search_engine_id="test_cx")
    assert client.api_key == "test_api_key"
    assert client.search_engine_id == "test_cx"
    assert client.is_configured() is True


def test_init_env_fallback(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "env_key")
    monkeypatch.setenv("GOOGLE_SEARCH_ENGINE_ID", "env_cx")
    client = GoogleSearchClient()
    assert client.api_key == "env_key"
    assert client.search_engine_id == "env_cx"
    assert client.is_configured() is True


def test_init_missing_keys(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_SEARCH_ENGINE_ID", raising=False)
    client = GoogleSearchClient()
    assert client.api_key is None
    assert client.search_engine_id is None
    assert client.is_configured() is False


def test_search_unconfigured_raises_value_error():
    client = GoogleSearchClient(api_key=None, search_engine_id=None)
    with pytest.raises(ValueError, match="Google API key and Search Engine ID required"):
        client.search("test query")


@responses.activate
def test_search_success(mock_search_response):
    client = GoogleSearchClient(api_key="test_key", search_engine_id="test_cx")
    client._min_delay = 0.0

    responses.add(
        responses.GET,
        GoogleSearchClient.BASE_URL,
        json=mock_search_response,
        status=200
    )

    res = client.search("seo strategy", num_results=5)
    assert "items" in res
    assert len(res["items"]) == 2
    assert len(client._request_times) == 1
    assert client._last_request_time is not None


@responses.activate
def test_search_clamping(mock_search_response):
    client = GoogleSearchClient(api_key="test_key", search_engine_id="test_cx")
    client._min_delay = 0.0

    responses.add(
        responses.GET,
        GoogleSearchClient.BASE_URL,
        json=mock_search_response,
        status=200
    )

    # Clamped to max 10
    client.search("test", num_results=20)
    assert responses.calls[0].request.params["num"] == "10"


@responses.activate
def test_get_serp_links(mock_search_response):
    client = GoogleSearchClient(api_key="test_key", search_engine_id="test_cx")
    client._min_delay = 0.0

    responses.add(
        responses.GET,
        GoogleSearchClient.BASE_URL,
        json=mock_search_response,
        status=200
    )

    links = client.get_serp_links("seo rankings")
    assert links == ["https://example.com/page1", "https://example.com/page2"]


@responses.activate
def test_get_search_metadata(mock_search_response):
    client = GoogleSearchClient(api_key="test_key", search_engine_id="test_cx")
    client._min_delay = 0.0

    responses.add(
        responses.GET,
        GoogleSearchClient.BASE_URL,
        json=mock_search_response,
        status=200
    )

    meta = client.get_search_metadata("seo trends")
    assert meta["query"] == "seo trends"
    assert meta["total_results"] == "1520000"
    assert meta["search_time"] == 0.35
    assert meta["requests_today"] == 1
    assert meta["remaining_quota"] == 99


def test_rate_limit_exceeded():
    client = GoogleSearchClient(api_key="test_key", search_engine_id="test_cx")
    client._min_delay = 0.0
    now = datetime.now()
    # Fill daily quota
    client._request_times = [now for _ in range(client.RATE_LIMIT)]

    with pytest.raises(RuntimeError, match="Rate limit exceeded"):
        client.search("test")


def test_rate_limit_window_cleanup():
    client = GoogleSearchClient(api_key="test_key", search_engine_id="test_cx")
    old_time = datetime.now() - timedelta(days=2)
    client._request_times = [old_time for _ in range(client.RATE_LIMIT)]
    # Old requests should be purged
    assert client._check_rate_limit() is True
    assert len(client._request_times) == 0


def test_rate_limit_min_delay_sleep():
    client = GoogleSearchClient(api_key="test_key", search_engine_id="test_cx")
    client._min_delay = 2.0
    client._last_request_time = datetime.now()

    with patch("time.sleep") as mock_sleep:
        client._check_rate_limit()
        assert mock_sleep.called


@responses.activate
def test_search_http_error_429():
    client = GoogleSearchClient(api_key="test_key", search_engine_id="test_cx")
    client._min_delay = 0.0

    responses.add(
        responses.GET,
        GoogleSearchClient.BASE_URL,
        status=429
    )

    with pytest.raises(requests.exceptions.HTTPError):
        client.search("test")


@responses.activate
def test_search_http_error_403():
    client = GoogleSearchClient(api_key="test_key", search_engine_id="test_cx")
    client._min_delay = 0.0

    responses.add(
        responses.GET,
        GoogleSearchClient.BASE_URL,
        status=403
    )

    with pytest.raises(requests.exceptions.HTTPError):
        client.search("test")


def test_get_quota_status():
    client = GoogleSearchClient(api_key="test_key", search_engine_id="test_cx")
    now = datetime.now()
    client._request_times = [now, now]

    quota = client.get_quota_status()
    assert quota["limit"] == 100
    assert quota["used"] == 2
    assert quota["remaining"] == 98
    assert quota["window_hours"] == 24
