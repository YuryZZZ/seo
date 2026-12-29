"""Google Trends API Client for SEO/GEO Framework.

Fetches interest over time, related queries (top & rising),
and regional interest breakdown for search trend intelligence.
"""

import json
import logging
import os
from typing import Any, Dict, List, Optional
import aiohttp

from src.api.base_client import BaseAPIClient
from src.api.rate_limiter import RateLimiter

logger = logging.getLogger(__name__)

DEFAULT_TRENDS_BASE_URL = "https://trends.google.com/trends/api"


class GoogleTrendsClient(BaseAPIClient):
    """Client for Google Trends exploration and interest tracking."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = DEFAULT_TRENDS_BASE_URL,
        timeout: int = 30,
        requests_per_second: float = 2.0,
    ):
        token = api_key if api_key is not None else os.getenv("GOOGLE_TRENDS_API_KEY", "")
        super().__init__(api_key=token, base_url=base_url.rstrip("/"), timeout=timeout)
        self.rate_limiter = RateLimiter(int(requests_per_second), 1)
        self._owns_session = False

    def _auth_headers(self) -> Dict[str, str]:
        headers = {
            "Accept": "application/json, text/plain, */*",
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
        }
        if self.api_key:
            if self.api_key.startswith("Bearer ") or self.api_key.startswith("ya29."):
                bearer = self.api_key.replace("Bearer ", "")
                headers["Authorization"] = f"Bearer {bearer}"
            else:
                headers["X-API-Key"] = self.api_key
        return headers

    def _parse_trends_response(self, text: str) -> Dict[str, Any]:
        """Strip Google Trends XSSI prefix and parse JSON payload."""
        cleaned = text.strip()
        if cleaned.startswith(")]}',"):
            cleaned = cleaned[5:].strip()
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError as err:
            raise ValueError(f"Failed to decode Google Trends JSON: {err}") from err

    async def _request(self, method: str, endpoint: str, **kwargs) -> Dict[str, Any]:
        await self.rate_limiter.acquire()
        if self.session is None or self.session.closed:
            self.session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=self.timeout)
            )
            self._owns_session = True

        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        headers = {**self._auth_headers(), **kwargs.pop("headers", {})}

        async with self.session.request(method, url, headers=headers, **kwargs) as resp:
            resp.raise_for_status()
            text = await resp.text()
            return self._parse_trends_response(text)

    async def close(self) -> None:
        """Explicitly close owned session if instantiated outside context manager."""
        if self._owns_session and self.session and not self.session.closed:
            await self.session.close()
            self.session = None

    async def get_explore_data(
        self,
        keyword: str,
        timeframe: str = "today 12-m",
        geo: str = "US",
        hl: str = "en-US",
    ) -> Dict[str, Any]:
        """Query explore endpoint to retrieve widgets and tokens."""
        if not keyword or not keyword.strip():
            raise ValueError("Keyword must not be empty.")

        req_payload = {
            "comparisonItem": [{"keyword": keyword.strip(), "geo": geo, "time": timeframe}],
            "category": 0,
            "property": "",
        }
        params = {
            "hl": hl,
            "tz": "-120",
            "req": json.dumps(req_payload),
        }
        return await self._request("GET", "explore", params=params)

    async def get_interest_over_time(
        self,
        keyword: str,
        timeframe: str = "today 12-m",
        geo: str = "US",
    ) -> Dict[str, Any]:
        """Retrieve interest over time series for a keyword."""
        explore = await self.get_explore_data(keyword=keyword, timeframe=timeframe, geo=geo)
        widgets = explore.get("widgets", [])
        timeseries_widget = next(
            (w for w in widgets if w.get("id") == "TIMESERIES"), None
        )

        if not timeseries_widget:
            return {
                "keyword": keyword,
                "timeline_data": [],
                "status": "empty",
            }

        params = {
            "hl": "en-US",
            "tz": "-120",
            "req": json.dumps(timeseries_widget.get("request", {})),
            "token": timeseries_widget.get("token", ""),
        }
        multiline = await self._request("GET", "widgetdata/multiline", params=params)
        timeline_data = (
            multiline.get("default", {}).get("timelineData", [])
            if isinstance(multiline, dict)
            else []
        )

        return {
            "keyword": keyword,
            "geo": geo,
            "timeframe": timeframe,
            "timeline_data": timeline_data,
            "status": "ok",
        }

    async def get_related_queries(
        self,
        keyword: str,
        timeframe: str = "today 12-m",
        geo: str = "US",
    ) -> Dict[str, Any]:
        """Retrieve top and rising related queries."""
        explore = await self.get_explore_data(keyword=keyword, timeframe=timeframe, geo=geo)
        widgets = explore.get("widgets", [])
        related_widget = next(
            (w for w in widgets if w.get("id") == "RELATED_QUERIES"), None
        )

        if not related_widget:
            return {
                "keyword": keyword,
                "top": [],
                "rising": [],
                "status": "empty",
            }

        params = {
            "hl": "en-US",
            "tz": "-120",
            "req": json.dumps(related_widget.get("request", {})),
            "token": related_widget.get("token", ""),
        }
        res = await self._request("GET", "widgetdata/relatedsearches", params=params)
        ranked_list = (
            res.get("default", {}).get("rankedList", [])
            if isinstance(res, dict)
            else []
        )

        top_queries = []
        rising_queries = []
        if len(ranked_list) > 0:
            top_queries = ranked_list[0].get("rankedKeyword", [])
        if len(ranked_list) > 1:
            rising_queries = ranked_list[1].get("rankedKeyword", [])

        return {
            "keyword": keyword,
            "geo": geo,
            "top": top_queries,
            "rising": rising_queries,
            "status": "ok",
        }

    async def get_regional_interest(
        self,
        keyword: str,
        timeframe: str = "today 12-m",
        geo: str = "US",
        resolution: str = "REGION",
    ) -> Dict[str, Any]:
        """Retrieve geographic / sub-region breakdown of search interest."""
        explore = await self.get_explore_data(keyword=keyword, timeframe=timeframe, geo=geo)
        widgets = explore.get("widgets", [])
        geo_widget = next((w for w in widgets if w.get("id") == "GEO_MAP"), None)

        if not geo_widget:
            return {
                "keyword": keyword,
                "geo_map": [],
                "status": "empty",
            }

        req = geo_widget.get("request", {})
        req["resolution"] = resolution
        params = {
            "hl": "en-US",
            "tz": "-120",
            "req": json.dumps(req),
            "token": geo_widget.get("token", ""),
        }
        res = await self._request("GET", "widgetdata/comparedgeo", params=params)
        geo_data = (
            res.get("default", {}).get("geoMapData", [])
            if isinstance(res, dict)
            else []
        )

        return {
            "keyword": keyword,
            "geo": geo,
            "geo_map": geo_data,
            "status": "ok",
        }
