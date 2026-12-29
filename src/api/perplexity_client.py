"""Perplexity AI API Client for research, citation extraction, and search grounding."""

import json
import os
from typing import Optional, Dict, Any, List
from .base_client import BaseAPIClient
from .rate_limiter import RateLimiter


class PerplexityClient(BaseAPIClient):
    """Client for Perplexity AI API for deep research and citation discovery."""

    def __init__(self, api_key: Optional[str] = None, rate_limit_rps: float = 5.0, timeout: int = 30):
        key = api_key if api_key is not None else os.getenv("PERPLEXITY_API_KEY", "")
        super().__init__(key, "https://api.perplexity.ai", timeout=timeout)
        self.rate_limiter = RateLimiter(int(rate_limit_rps), 1)
        self._owns_session = False

    async def _request(self, method: str, endpoint: str, **kwargs) -> Dict[str, Any]:
        import aiohttp
        if self.session is None:
            self.session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=self.timeout)
            )
            self._owns_session = True
        return await super()._request(method, endpoint, **kwargs)

    async def close(self):
        if self.session and self._owns_session:
            await self.session.close()
            self.session = None

    async def chat_completion(
        self,
        messages: List[Dict[str, str]],
        model: str = "sonar-pro",
        temperature: float = 0.2,
        top_p: float = 0.9,
        max_tokens: Optional[int] = 2000,
        return_citations: bool = True,
    ) -> Dict[str, Any]:
        """Perform a chat completion request with citations."""
        if not self.api_key:
            raise ValueError("Perplexity API key is required. Set PERPLEXITY_API_KEY or pass api_key to constructor.")
        
        if not messages:
            raise ValueError("Messages list cannot be empty.")

        await self.rate_limiter.acquire()
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "top_p": top_p,
            "return_citations": return_citations,
        }
        if max_tokens:
            payload["max_tokens"] = max_tokens

        return await self._request("POST", "chat/completions", json=payload, headers=headers)

    async def research_topic(
        self,
        query: str,
        system_prompt: str = "Be precise and provide factual data with citations.",
        model: str = "sonar-pro",
    ) -> Dict[str, Any]:
        """Convenience method to research a single query and return content + citations."""
        if not query or not query.strip():
            raise ValueError("Query string cannot be empty.")

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": query.strip()},
        ]
        res = await self.chat_completion(messages=messages, model=model)
        content = ""
        if "choices" in res and len(res["choices"]) > 0:
            content = res["choices"][0].get("message", {}).get("content", "")
        citations = res.get("citations", [])
        return {
            "content": content,
            "citations": citations,
            "raw": res,
        }
