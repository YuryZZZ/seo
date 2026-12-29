"""Tests for GoogleAnalyticsClient in src/google_integration/analytics_client.py."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from src.google_integration import GoogleAnalyticsClient


def test_init_defaults_and_env(monkeypatch):
    monkeypatch.setenv("GOOGLE_ANALYTICS_API_KEY", "env-analytics-key")
    client = GoogleAnalyticsClient()
    assert client.api_key == "env-analytics-key"
    assert client.base_url == "https://analyticsdata.googleapis.com/v1beta"


def test_init_env_fallbacks(monkeypatch):
    monkeypatch.delenv("GOOGLE_ANALYTICS_API_KEY", raising=False)
    monkeypatch.setenv("GOOGLE_API_KEY", "fallback-google-key")
    client = GoogleAnalyticsClient()
    assert client.api_key == "fallback-google-key"

    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("GCP_ACCESS_TOKEN", "gcp-access-token")
    client2 = GoogleAnalyticsClient()
    assert client2.api_key == "gcp-access-token"


def test_auth_headers_bearer_oauth_and_key():
    # Empty key raises ValueError
    empty_client = GoogleAnalyticsClient(api_key="")
    with pytest.raises(ValueError, match="Google Analytics API key or OAuth token is required"):
        empty_client._auth_headers()

    # Bearer token
    bearer_client = GoogleAnalyticsClient(api_key="Bearer ya29.ga4_token")
    headers = bearer_client._auth_headers()
    assert headers["Authorization"] == "Bearer ya29.ga4_token"
    assert headers["Accept"] == "application/json"

    # ya29 token directly
    token_client = GoogleAnalyticsClient(api_key="ya29.custom_oauth")
    headers_token = token_client._auth_headers()
    assert headers_token["Authorization"] == "Bearer ya29.custom_oauth"

    # Standard API Key
    key_client = GoogleAnalyticsClient(api_key="ai-analytics-key")
    key_headers = key_client._auth_headers()
    assert "Authorization" not in key_headers
    assert key_headers["X-goog-api-key"] == "ai-analytics-key"


def test_normalize_property_resource():
    client = GoogleAnalyticsClient(api_key="test-key")
    
    assert client._normalize_property_resource("123456789") == "properties/123456789"
    assert client._normalize_property_resource(987654321) == "properties/987654321"
    assert client._normalize_property_resource("properties/123456789") == "properties/123456789"

    with pytest.raises(ValueError, match="Property ID cannot be empty."):
        client._normalize_property_resource("")

    with pytest.raises(ValueError, match="Property ID cannot be empty after prefix."):
        client._normalize_property_resource("properties/   ")


@pytest.mark.asyncio
async def test_run_report_validation_and_success():
    client = GoogleAnalyticsClient(api_key="test-key")
    
    # Validation errors
    with pytest.raises(ValueError, match="date_ranges must be provided and cannot be empty."):
        await client.run_report(property_id="123", date_ranges=[], metrics=[{"name": "activeUsers"}])

    with pytest.raises(ValueError, match="metrics must be provided and cannot be empty."):
        await client.run_report(
            property_id="123",
            date_ranges=[{"startDate": "2026-01-01", "endDate": "2026-01-31"}],
            metrics=[],
        )

    mock_response = {
        "dimensionHeaders": [{"name": "pagePath"}],
        "metricHeaders": [{"name": "screenPageViews"}],
        "rows": [{"dimensionValues": [{"value": "/blog"}], "metricValues": [{"value": "1200"}]}],
    }
    client._request = AsyncMock(return_value=mock_response)

    res = await client.run_report(
        property_id="123456",
        date_ranges=[{"startDate": "2026-01-01", "endDate": "2026-01-31"}],
        dimensions=[{"name": "pagePath"}],
        metrics=[{"name": "screenPageViews"}],
        dimension_filter={"filter": {"fieldName": "pagePath", "stringFilter": {"value": "/blog"}}},
        metric_filter={"filter": {"fieldName": "screenPageViews", "numericFilter": {"value": {"int64Value": "100"}}}},
        order_bys=[{"desc": True, "metric": {"metricName": "screenPageViews"}}],
        keep_empty_rows=True,
    )
    assert res == mock_response
    client._request.assert_called_once_with(
        "POST",
        "properties/123456:runReport",
        json={
            "dateRanges": [{"startDate": "2026-01-01", "endDate": "2026-01-31"}],
            "metrics": [{"name": "screenPageViews"}],
            "limit": 10000,
            "offset": 0,
            "keepEmptyRows": True,
            "dimensions": [{"name": "pagePath"}],
            "dimensionFilter": {"filter": {"fieldName": "pagePath", "stringFilter": {"value": "/blog"}}},
            "metricFilter": {"filter": {"fieldName": "screenPageViews", "numericFilter": {"value": {"int64Value": "100"}}}},
            "orderBys": [{"desc": True, "metric": {"metricName": "screenPageViews"}}],
        },
    )


@pytest.mark.asyncio
async def test_run_realtime_report_validation_and_success():
    client = GoogleAnalyticsClient(api_key="test-key")

    with pytest.raises(ValueError, match="metrics must be provided and cannot be empty."):
        await client.run_realtime_report(property_id="123", metrics=[])

    mock_rt_response = {"rows": [{"metricValues": [{"value": "42"}]}]}
    client._request = AsyncMock(return_value=mock_rt_response)

    res = await client.run_realtime_report(
        property_id="properties/999",
        dimensions=[{"name": "country"}],
        metrics=[{"name": "activeUsers"}],
        dimension_filter={"filter": {"fieldName": "country", "stringFilter": {"value": "United States"}}},
        metric_filter={"filter": {"fieldName": "activeUsers", "numericFilter": {"value": {"int64Value": "5"}}}},
        minute_ranges=[{"startMinutesAgo": 29, "endMinutesAgo": 0}],
        limit=50,
    )
    assert res == mock_rt_response
    client._request.assert_called_once_with(
        "POST",
        "properties/999:runRealtimeReport",
        json={
            "metrics": [{"name": "activeUsers"}],
            "limit": 50,
            "dimensions": [{"name": "country"}],
            "dimensionFilter": {"filter": {"fieldName": "country", "stringFilter": {"value": "United States"}}},
            "metricFilter": {"filter": {"fieldName": "activeUsers", "numericFilter": {"value": {"int64Value": "5"}}}},
            "minuteRanges": [{"startMinutesAgo": 29, "endMinutesAgo": 0}],
        },
    )


@pytest.mark.asyncio
async def test_get_metadata():
    client = GoogleAnalyticsClient(api_key="test-key")
    mock_meta = {"dimensions": [{"apiName": "pagePath"}], "metrics": [{"apiName": "activeUsers"}]}
    client._request = AsyncMock(return_value=mock_meta)

    res = await client.get_metadata(property_id="12345")
    assert res == mock_meta
    client._request.assert_called_once_with("GET", "properties/12345/metadata")


@pytest.mark.asyncio
async def test_batch_run_reports_validation_and_success():
    client = GoogleAnalyticsClient(api_key="test-key")

    with pytest.raises(ValueError, match="requests list must not be empty."):
        await client.batch_run_reports(property_id="12345", requests=[])

    mock_batch = {"reports": [{"rows": []}, {"rows": []}]}
    client._request = AsyncMock(return_value=mock_batch)

    requests = [
        {"dateRanges": [{"startDate": "yesterday", "endDate": "today"}], "metrics": [{"name": "activeUsers"}]},
        {"dateRanges": [{"startDate": "7daysAgo", "endDate": "today"}], "metrics": [{"name": "sessions"}]},
    ]
    res = await client.batch_run_reports("12345", requests=requests)
    assert res == mock_batch
    client._request.assert_called_once_with("POST", "properties/12345:batchRunReports", json={"requests": requests})


@pytest.mark.asyncio
async def test_get_top_pages():
    client = GoogleAnalyticsClient(api_key="test-key")
    client.run_report = AsyncMock(return_value={"rows": []})

    res = await client.get_top_pages(property_id="555", start_date="14daysAgo", end_date="today", limit=10)
    assert res == {"rows": []}
    client.run_report.assert_called_once()
    kwargs = client.run_report.call_args[1]
    assert kwargs["property_id"] == "555"
    assert kwargs["date_ranges"] == [{"startDate": "14daysAgo", "endDate": "today"}]
    assert kwargs["limit"] == 10
    assert any(m["name"] == "screenPageViews" for m in kwargs["metrics"])


@pytest.mark.asyncio
async def test_get_organic_search_performance():
    client = GoogleAnalyticsClient(api_key="test-key")
    client.run_report = AsyncMock(return_value={"rows": []})

    res = await client.get_organic_search_performance(property_id="777", start_date="60daysAgo", limit=20)
    assert res == {"rows": []}
    client.run_report.assert_called_once()
    kwargs = client.run_report.call_args[1]
    assert kwargs["property_id"] == "777"
    assert kwargs["dimension_filter"]["filter"]["stringFilter"]["value"] == "Organic Search"


@pytest.mark.asyncio
async def test_request_and_session_lifecycle():
    client = GoogleAnalyticsClient(api_key="test-key")

    mock_resp = AsyncMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json = AsyncMock(return_value={"status": "ok"})

    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.request = MagicMock(return_value=AsyncMock(__aenter__=AsyncMock(return_value=mock_resp)))
    mock_session.close = AsyncMock()

    client.session = mock_session
    client._owns_session = True

    result = await client._request("POST", "properties/123:runReport", json={"foo": "bar"})
    assert result == {"status": "ok"}
    mock_session.request.assert_called_once()

    await client.close()
    mock_session.close.assert_called_once()
    assert client.session is None


@pytest.mark.asyncio
async def test_lazy_session_and_close():
    client = GoogleAnalyticsClient(api_key="test-key")
    assert client.session is None

    mock_resp = AsyncMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json = AsyncMock(return_value={"status": "lazy_ok"})

    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.request = MagicMock(return_value=AsyncMock(__aenter__=AsyncMock(return_value=mock_resp)))
    mock_session.close = AsyncMock()

    with patch("aiohttp.ClientSession", return_value=mock_session):
        res = await client._request("GET", "properties/123/metadata")
        assert res == {"status": "lazy_ok"}
        assert client.session is mock_session
        assert client._owns_session is True

    await client.close()
    mock_session.close.assert_called_once()
    assert client.session is None


def test_import_from_src_api():
    from src.api import GoogleAnalyticsClient as GAClientFromApi
    assert GAClientFromApi is GoogleAnalyticsClient

