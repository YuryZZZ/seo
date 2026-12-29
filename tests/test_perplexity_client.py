"""Unit tests for PerplexityClient."""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from src.api.perplexity_client import PerplexityClient


@pytest.mark.asyncio
async def test_init_with_key():
    client = PerplexityClient(api_key="test-api-key")
    assert client.api_key == "test-api-key"
    assert client.base_url == "https://api.perplexity.ai"


@pytest.mark.asyncio
async def test_init_env_fallback(monkeypatch):
    monkeypatch.setenv("PERPLEXITY_API_KEY", "env-key-123")
    client = PerplexityClient()
    assert client.api_key == "env-key-123"


@pytest.mark.asyncio
async def test_chat_completion_missing_key():
    client = PerplexityClient(api_key="")
    with pytest.raises(ValueError, match="Perplexity API key is required"):
        await client.chat_completion(messages=[{"role": "user", "content": "hello"}])


@pytest.mark.asyncio
async def test_chat_completion_empty_messages():
    client = PerplexityClient(api_key="valid-key")
    with pytest.raises(ValueError, match="Messages list cannot be empty"):
        await client.chat_completion(messages=[])


@pytest.mark.asyncio
async def test_research_topic_empty_query():
    client = PerplexityClient(api_key="valid-key")
    with pytest.raises(ValueError, match="Query string cannot be empty"):
        await client.research_topic(query="   ")


@pytest.mark.asyncio
async def test_chat_completion_success():
    client = PerplexityClient(api_key="valid-key")
    mock_response = {
        "id": "cmpl-123",
        "model": "sonar-pro",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": "Research findings about SEO."},
            }
        ],
        "citations": ["https://example.com/source1", "https://example.com/source2"],
    }

    with patch.object(client, "_request", new_callable=AsyncMock) as mock_request:
        mock_request.return_value = mock_response
        result = await client.chat_completion(
            messages=[{"role": "user", "content": "latest SEO trends"}],
            model="sonar-pro",
            max_tokens=500,
        )

        assert result == mock_response
        mock_request.assert_awaited_once()
        call_args = mock_request.call_args
        assert call_args[0] == ("POST", "chat/completions")
        payload = call_args[1]["json"]
        assert payload["model"] == "sonar-pro"
        assert payload["max_tokens"] == 500
        assert payload["return_citations"] is True


@pytest.mark.asyncio
async def test_research_topic_success():
    client = PerplexityClient(api_key="valid-key")
    mock_response = {
        "id": "cmpl-456",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": "Knowledge Graph entities."},
            }
        ],
        "citations": ["https://schema.org/AboutPage"],
    }

    with patch.object(client, "chat_completion", new_callable=AsyncMock) as mock_chat:
        mock_chat.return_value = mock_response
        result = await client.research_topic(query="Entity SEO best practices")

        assert result["content"] == "Knowledge Graph entities."
        assert result["citations"] == ["https://schema.org/AboutPage"]
        assert result["raw"] == mock_response
        mock_chat.assert_awaited_once()


@pytest.mark.asyncio
async def test_lazy_session_and_close():
    client = PerplexityClient(api_key="valid-key")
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

        res = await client._request("POST", "chat/completions", json={"dummy": 1})
        assert res == {"status": "ok"}
        assert client._owns_session is True
        assert client.session == mock_session_instance

        await client.close()
        mock_session_instance.close.assert_awaited_once()
        assert client.session is None

