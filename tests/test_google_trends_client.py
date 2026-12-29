"""Tests for GoogleTrendsClient in src/google_integration/trends_client.py."""

import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from src.google_integration.trends_client import GoogleTrendsClient


def test_init_defaults_and_env(monkeypatch):
    monkeypatch.setenv("GOOGLE_TRENDS_API_KEY", "env-trends-key")
    client = GoogleTrendsClient()
    assert client.api_key == "env-trends-key"
    assert client.base_url == "https://trends.google.com/trends/api"


def test_auth_headers_bearer_and_api_key():
    bearer_client = GoogleTrendsClient(api_key="Bearer ya29.test12345")
    headers = bearer_client._auth_headers()
    assert headers["Authorization"] == "Bearer ya29.test12345"

    token_client = GoogleTrendsClient(api_key="ya29.custom_token")
    headers_token = token_client._auth_headers()
    assert headers_token["Authorization"] == "Bearer ya29.custom_token"

    key_client = GoogleTrendsClient(api_key="apikey-12345")
    headers_key = key_client._auth_headers()
    assert headers_key["X-API-Key"] == "apikey-12345"


def test_parse_trends_response_valid():
    client = GoogleTrendsClient()
    raw = ")]}',\n{\"widgets\": [{\"id\": \"TIMESERIES\"}]}"
    parsed = client._parse_trends_response(raw)
    assert "widgets" in parsed
    assert parsed["widgets"][0]["id"] == "TIMESERIES"


def test_parse_trends_response_invalid():
    client = GoogleTrendsClient()
    with pytest.raises(ValueError, match="Failed to decode Google Trends JSON"):
        client._parse_trends_response(")]}',\nNOT_VALID_JSON")


@pytest.mark.asyncio
async def test_get_explore_data_empty_keyword():
    client = GoogleTrendsClient()
    with pytest.raises(ValueError, match="Keyword must not be empty."):
        await client.get_explore_data(keyword="   ")


@pytest.mark.asyncio
async def test_get_explore_data_success():
    client = GoogleTrendsClient(api_key="test-key")
    mock_response = {
        "widgets": [
            {"id": "TIMESERIES", "token": "tok1", "request": {}},
            {"id": "RELATED_QUERIES", "token": "tok2", "request": {}},
            {"id": "GEO_MAP", "token": "tok3", "request": {}},
        ]
    }
    client._request = AsyncMock(return_value=mock_response)

    res = await client.get_explore_data(keyword="seo optimization", geo="US")
    assert res == mock_response
    client._request.assert_called_once()


@pytest.mark.asyncio
async def test_get_interest_over_time_success():
    client = GoogleTrendsClient()
    client.get_explore_data = AsyncMock(
        return_value={
            "widgets": [
                {"id": "TIMESERIES", "token": "token_123", "request": {"comparisonItem": []}}
            ]
        }
    )
    client._request = AsyncMock(
        return_value={
            "default": {
                "timelineData": [
                    {"time": "1704067200", "value": [85]},
                    {"time": "1704672000", "value": [92]},
                ]
            }
        }
    )

    res = await client.get_interest_over_time("seo tools", timeframe="today 12-m", geo="US")
    assert res["status"] == "ok"
    assert res["keyword"] == "seo tools"
    assert len(res["timeline_data"]) == 2
    assert res["timeline_data"][1]["value"] == [92]


@pytest.mark.asyncio
async def test_get_interest_over_time_no_widget():
    client = GoogleTrendsClient()
    client.get_explore_data = AsyncMock(return_value={"widgets": []})

    res = await client.get_interest_over_time("obscure keyword")
    assert res["status"] == "empty"
    assert res["timeline_data"] == []


@pytest.mark.asyncio
async def test_get_related_queries_success():
    client = GoogleTrendsClient()
    client.get_explore_data = AsyncMock(
        return_value={
            "widgets": [
                {"id": "RELATED_QUERIES", "token": "token_queries", "request": {}}
            ]
        }
    )
    client._request = AsyncMock(
        return_value={
            "default": {
                "rankedList": [
                    {"rankedKeyword": [{"query": "best seo tools", "value": 100}]},
                    {"rankedKeyword": [{"query": "ai seo generator", "value": 500}]},
                ]
            }
        }
    )

    res = await client.get_related_queries("seo")
    assert res["status"] == "ok"
    assert len(res["top"]) == 1
    assert res["top"][0]["query"] == "best seo tools"
    assert len(res["rising"]) == 1
    assert res["rising"][0]["query"] == "ai seo generator"


@pytest.mark.asyncio
async def test_get_related_queries_no_widget():
    client = GoogleTrendsClient()
    client.get_explore_data = AsyncMock(return_value={"widgets": []})

    res = await client.get_related_queries("random query")
    assert res["status"] == "empty"
    assert res["top"] == []
    assert res["rising"] == []


@pytest.mark.asyncio
async def test_get_regional_interest_success():
    client = GoogleTrendsClient()
    client.get_explore_data = AsyncMock(
        return_value={
            "widgets": [
                {"id": "GEO_MAP", "token": "token_geo", "request": {}}
            ]
        }
    )
    client._request = AsyncMock(
        return_value={
            "default": {
                "geoMapData": [
                    {"geoCode": "US-CA", "geoName": "California", "value": [100]},
                    {"geoCode": "US-NY", "geoName": "New York", "value": [88]},
                ]
            }
        }
    )

    res = await client.get_regional_interest("local seo", geo="US")
    assert res["status"] == "ok"
    assert len(res["geo_map"]) == 2
    assert res["geo_map"][0]["geoCode"] == "US-CA"


@pytest.mark.asyncio
async def test_get_regional_interest_no_widget():
    client = GoogleTrendsClient()
    client.get_explore_data = AsyncMock(return_value={"widgets": []})

    res = await client.get_regional_interest("unknown")
    assert res["status"] == "empty"
    assert res["geo_map"] == []


@pytest.mark.asyncio
async def test_lazy_session_and_close():
    client = GoogleTrendsClient()
    assert client.session is None

    mock_resp = AsyncMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.text = AsyncMock(return_value=')]}[\n{"status": "ok"}')

    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.request.return_value.__aenter__.return_value = mock_resp
    mock_session.close = AsyncMock()

    with patch("aiohttp.ClientSession", return_value=mock_session):
        client._parse_trends_response = MagicMock(return_value={"status": "ok"})
        result = await client._request("GET", "explore")
        assert result == {"status": "ok"}
        assert client.session is not None

    await client.close()
    mock_session.close.assert_awaited_once()
    assert client.session is None
