"""Ahrefs API v3 Client for domain metrics, backlink profile, and keyword intelligence."""

import os
from typing import Optional, Dict, Any, List
from .base_client import BaseAPIClient
from .rate_limiter import RateLimiter


class AhrefsClient(BaseAPIClient):
    """Client for Ahrefs API v3."""

    def __init__(self, api_key: Optional[str] = None, rate_limit_rps: float = 5.0, timeout: int = 30):
        key = api_key if api_key is not None else os.getenv("AHREFS_API_KEY", "")
        super().__init__(key, "https://api.ahrefs.com/v3", timeout=timeout)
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
        """Close the underlying session if managed by this instance."""
        if self.session and self._owns_session:
            await self.session.close()
            self.session = None

    def _get_headers(self) -> Dict[str, str]:
        if not self.api_key:
            raise ValueError("Ahrefs API key is required. Set AHREFS_API_KEY or pass api_key to constructor.")
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
        }

    async def get_domain_rating(self, target: str, date: Optional[str] = None) -> Dict[str, Any]:
        """Fetch Domain Rating and Ahrefs Rank for target domain."""
        if not target or not target.strip():
            raise ValueError("Target domain cannot be empty.")

        await self.rate_limiter.acquire()
        params: Dict[str, Any] = {"target": target.strip()}
        if date:
            params["date"] = date

        return await self._request(
            "GET",
            "site-explorer/domain-rating",
            params=params,
            headers=self._get_headers(),
        )

    async def get_backlinks(
        self,
        target: str,
        limit: int = 50,
        mode: str = "subdomains",
        order_by: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Fetch backlink list for target domain or URL."""
        if not target or not target.strip():
            raise ValueError("Target cannot be empty.")
        if limit <= 0:
            raise ValueError("Limit must be greater than 0.")

        await self.rate_limiter.acquire()
        params: Dict[str, Any] = {
            "target": target.strip(),
            "mode": mode,
            "limit": limit,
        }
        if order_by:
            params["order_by"] = order_by

        return await self._request(
            "GET",
            "site-explorer/all-backlinks",
            params=params,
            headers=self._get_headers(),
        )

    async def get_referring_domains(
        self,
        target: str,
        limit: int = 50,
        mode: str = "subdomains",
    ) -> Dict[str, Any]:
        """Fetch referring domains for target."""
        if not target or not target.strip():
            raise ValueError("Target cannot be empty.")
        if limit <= 0:
            raise ValueError("Limit must be greater than 0.")

        await self.rate_limiter.acquire()
        params: Dict[str, Any] = {
            "target": target.strip(),
            "mode": mode,
            "limit": limit,
        }

        return await self._request(
            "GET",
            "site-explorer/refdomains",
            params=params,
            headers=self._get_headers(),
        )

    async def get_metrics(
        self,
        target: str,
        mode: str = "subdomains",
        date: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Fetch general SEO metrics (traffic, keywords, backlinks count) for target."""
        if not target or not target.strip():
            raise ValueError("Target cannot be empty.")

        await self.rate_limiter.acquire()
        params: Dict[str, Any] = {
            "target": target.strip(),
            "mode": mode,
        }
        if date:
            params["date"] = date

        return await self._request(
            "GET",
            "site-explorer/metrics",
            params=params,
            headers=self._get_headers(),
        )

    async def get_keyword_overview(
        self,
        keyword: str,
        country: str = "us",
    ) -> Dict[str, Any]:
        """Fetch keyword volume, difficulty, and CPC data."""
        if not keyword or not keyword.strip():
            raise ValueError("Keyword cannot be empty.")

        await self.rate_limiter.acquire()
        params: Dict[str, Any] = {
            "keyword": keyword.strip(),
            "country": country.lower(),
        }

        return await self._request(
            "GET",
            "keywords-explorer/overview",
            params=params,
            headers=self._get_headers(),
        )
