"""Unit tests for AhrefsClient."""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from src.api.ahrefs_client import AhrefsClient


@pytest.mark.asyncio
async def test_init_with_key():
    client = AhrefsClient(api_key="test-ahrefs-token", rate_limit_rps=10.0, timeout=45)
    assert client.api_key == "test-ahrefs-token"
    assert client.base_url == "https://api.ahrefs.com/v3"
    assert client.timeout == 45


@pytest.mark.asyncio
async def test_init_env_fallback(monkeypatch):
    monkeypatch.setenv("AHREFS_API_KEY", "env-ahrefs-key")
    client = AhrefsClient()
    assert client.api_key == "env-ahrefs-key"


@pytest.mark.asyncio
async def test_missing_key_raises_error():
    client = AhrefsClient(api_key="")
    with pytest.raises(ValueError, match="Ahrefs API key is required"):
        await client.get_domain_rating(target="example.com")


@pytest.mark.asyncio
async def test_get_domain_rating_empty_target():
    client = AhrefsClient(api_key="valid-key")
    with pytest.raises(ValueError, match="Target domain cannot be empty"):
        await client.get_domain_rating(target="   ")


@pytest.mark.asyncio
async def test_get_backlinks_invalid_inputs():
    client = AhrefsClient(api_key="valid-key")
    with pytest.raises(ValueError, match="Target cannot be empty"):
        await client.get_backlinks(target="")

    with pytest.raises(ValueError, match="Limit must be greater than 0"):
        await client.get_backlinks(target="example.com", limit=0)


@pytest.mark.asyncio
async def test_get_referring_domains_invalid_inputs():
    client = AhrefsClient(api_key="valid-key")
    with pytest.raises(ValueError, match="Target cannot be empty"):
        await client.get_referring_domains(target="")

    with pytest.raises(ValueError, match="Limit must be greater than 0"):
        await client.get_referring_domains(target="example.com", limit=-5)


@pytest.mark.asyncio
async def test_get_metrics_empty_target():
    client = AhrefsClient(api_key="valid-key")
    with pytest.raises(ValueError, match="Target cannot be empty"):
        await client.get_metrics(target="")


@pytest.mark.asyncio
async def test_get_keyword_overview_empty_keyword():
    client = AhrefsClient(api_key="valid-key")
    with pytest.raises(ValueError, match="Keyword cannot be empty"):
        await client.get_keyword_overview(keyword="   ")


@pytest.mark.asyncio
async def test_get_domain_rating_success():
    client = AhrefsClient(api_key="valid-key")
    mock_data = {
        "domain_rating": {
            "domain_rating": 78.5,
            "ahrefs_rank": 12450,
        }
    }

    with patch.object(client, "_request", new_callable=AsyncMock) as mock_req:
        mock_req.return_value = mock_data
        res = await client.get_domain_rating(target="ahrefs.com", date="2026-03-01")

        assert res == mock_data
        mock_req.assert_awaited_once()
        call_args = mock_req.call_args
        assert call_args[0] == ("GET", "site-explorer/domain-rating")
        assert call_args[1]["params"] == {"target": "ahrefs.com", "date": "2026-03-01"}
        assert call_args[1]["headers"]["Authorization"] == "Bearer valid-key"


@pytest.mark.asyncio
async def test_get_backlinks_success():
    client = AhrefsClient(api_key="valid-key")
    mock_data = {
        "backlinks": [
            {
                "url_from": "https://source.com/page",
                "url_to": "https://example.com/",
                "anchor": "SEO Guide",
                "domain_rating_source": 65,
                "dofollow": True,
            }
        ]
    }

    with patch.object(client, "_request", new_callable=AsyncMock) as mock_req:
        mock_req.return_value = mock_data
        res = await client.get_backlinks(
            target="example.com",
            limit=25,
            mode="exact",
            order_by="domain_rating_source:desc",
        )

        assert res == mock_data
        mock_req.assert_awaited_once()
        call_args = mock_req.call_args
        assert call_args[0] == ("GET", "site-explorer/all-backlinks")
        assert call_args[1]["params"] == {
            "target": "example.com",
            "mode": "exact",
            "limit": 25,
            "order_by": "domain_rating_source:desc",
        }


@pytest.mark.asyncio
async def test_get_referring_domains_success():
    client = AhrefsClient(api_key="valid-key")
    mock_data = {
        "refdomains": [
            {"domain": "techcrunch.com", "domain_rating": 92, "backlinks": 120}
        ]
    }

    with patch.object(client, "_request", new_callable=AsyncMock) as mock_req:
        mock_req.return_value = mock_data
        res = await client.get_referring_domains(target="example.com", limit=10)

        assert res == mock_data
        mock_req.assert_awaited_once()
        call_args = mock_req.call_args
        assert call_args[0] == ("GET", "site-explorer/refdomains")
        assert call_args[1]["params"] == {
            "target": "example.com",
            "mode": "subdomains",
            "limit": 10,
        }


@pytest.mark.asyncio
async def test_get_metrics_success():
    client = AhrefsClient(api_key="valid-key")
    mock_data = {
        "metrics": {
            "org_traffic": 45000,
            "org_keywords": 3200,
            "backlinks": 150000,
            "refdomains": 1800,
        }
    }

    with patch.object(client, "_request", new_callable=AsyncMock) as mock_req:
        mock_req.return_value = mock_data
        res = await client.get_metrics(target="example.com", date="2026-03-01")

        assert res == mock_data
        mock_req.assert_awaited_once()
        call_args = mock_req.call_args
        assert call_args[0] == ("GET", "site-explorer/metrics")
        assert call_args[1]["params"] == {
            "target": "example.com",
            "mode": "subdomains",
            "date": "2026-03-01",
        }


@pytest.mark.asyncio
async def test_get_keyword_overview_success():
    client = AhrefsClient(api_key="valid-key")
    mock_data = {
        "overview": {
            "keyword": "technical seo",
            "volume": 8500,
            "difficulty": 45,
            "cpc": 4.50,
        }
    }

    with patch.object(client, "_request", new_callable=AsyncMock) as mock_req:
        mock_req.return_value = mock_data
        res = await client.get_keyword_overview(keyword="Technical SEO", country="US")

        assert res == mock_data
        mock_req.assert_awaited_once()
        call_args = mock_req.call_args
        assert call_args[0] == ("GET", "keywords-explorer/overview")
        assert call_args[1]["params"] == {
            "keyword": "Technical SEO",
            "country": "us",
        }


@pytest.mark.asyncio
async def test_lazy_session_and_close():
    client = AhrefsClient(api_key="valid-key")
    assert client.session is None

    mock_resp = AsyncMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json = AsyncMock(return_value={"status": "ok"})

    mock_ctx = AsyncMock()
    mock_ctx.__aenter__.return_value = mock_resp
    mock_ctx.__aexit__.return_value = None

    with patch("aiohttp.ClientSession") as mock_session_cls:
        mock_session_instance = MagicMock()
        mock_session_instance.request.return_value = mock_ctx
        mock_session_instance.close = AsyncMock()
        mock_session_cls.return_value = mock_session_instance

        res = await client._request("GET", "dummy-endpoint")
        assert res == {"status": "ok"}
        assert client._owns_session is True
        assert client.session == mock_session_instance

        await client.close()
        mock_session_instance.close.assert_awaited_once()
        assert client.session is None
