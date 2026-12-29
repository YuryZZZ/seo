from typing import Dict, List, Optional

from .base_client import BaseAPIClient
from .rate_limiter import RateLimiter


class SerpClient(BaseAPIClient):
    def __init__(self, api_key: str, provider: str = "google_custom_search", search_engine_id: Optional[str] = None):
        provider = provider.lower()
        base_url = (
            "https://api.search.brave.com/res/v1"
            if provider == "brave_search"
            else "https://www.googleapis.com/customsearch/v1"
        )
        super().__init__(api_key, base_url)
        self.provider = provider
        self.search_engine_id = search_engine_id
        self.rate_limiter = RateLimiter(10, 1)  # 10 req/sec

    async def search(self, query: str, num: int = 10) -> Dict:
        await self.rate_limiter.acquire()
        num = max(1, min(10, int(num)))

        if self.provider == "brave_search":
            params = {"q": query, "count": num}
            headers = {"X-Subscription-Token": self.api_key, "Accept": "application/json"}
            return await self._request("GET", "web/search", params=params, headers=headers)

        params = {
            "q": query,
            "num": num,
            "key": self.api_key,
        }
        if self.search_engine_id:
            params["cx"] = self.search_engine_id
        return await self._request("GET", "", params=params)

    async def get_paa(self, query: str) -> List:
        result = await self.search(query)
        if self.provider == "brave_search":
            return result.get("discussions", {}).get("results", [])
        return result.get("questions", [])

    async def get_related_searches(self, query: str) -> List:
        result = await self.search(query)
        if self.provider == "brave_search":
            return result.get("query", {}).get("altered", [])
        return result.get("context", {}).get("facets", [])
