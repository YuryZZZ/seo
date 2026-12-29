from typing import Any, Dict, Optional

try:
    from src.api_client import APIClient, APIError
except ImportError:  # pragma: no cover - fallback for direct script imports
    from api_client import APIClient, APIError

from .service_registry import get_service_contract


class BraveSearchAPI:
    service_name = "brave_search"

    def __init__(self, api_key: str):
        if not api_key:
            raise ValueError("Brave Search API key is required.")
        self.api_key = api_key
        self.contract = get_service_contract(self.service_name)
        self.client = APIClient(
            base_url=self.contract.base_url or "https://api.search.brave.com/res/v1",
            timeout=self.contract.timeout_s,
            max_retries=self.contract.retry_policy.max_attempts,
            service_name=self.service_name,
        )

    def search_web(
        self,
        query: str,
        count: int = 10,
        country: Optional[str] = None,
        search_lang: Optional[str] = None,
    ) -> Dict[str, Any]:
        params: Dict[str, Any] = {
            "q": query,
            "count": max(1, min(20, int(count))),
        }
        if country:
            params["country"] = country
        if search_lang:
            params["search_lang"] = search_lang

        headers = {
            "Accept": "application/json",
            "X-Subscription-Token": self.api_key,
        }

        try:
            data = self.client.get("/web/search", params=params, headers=headers, cost_units=1.0)
            return {
                "status": "ok",
                "query": query,
                "data": data,
                "budget": self.client.last_budget_event.to_dict() if self.client.last_budget_event else None,
            }
        except APIError as exc:
            return {
                "status": "error",
                "query": query,
                "error": str(exc),
                "error_status_code": exc.status_code,
            }
