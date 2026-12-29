from typing import Any, Dict, Optional

try:
    from src.api_client import APIClient, APIError
except ImportError:  # pragma: no cover - fallback for direct script imports
    from api_client import APIClient, APIError

from .service_registry import get_service_contract


class TavilySearchAPI:
    service_name = "tavily_search"

    def __init__(self, api_key: str):
        if not api_key:
            raise ValueError("Tavily API key is required.")
        self.api_key = api_key
        self.contract = get_service_contract(self.service_name)
        self.client = APIClient(
            base_url=self.contract.base_url or "https://api.tavily.com",
            timeout=self.contract.timeout_s,
            max_retries=self.contract.retry_policy.max_attempts,
            service_name=self.service_name,
        )

    def search(
        self,
        query: str,
        max_results: int = 10,
        search_depth: str = "basic",
        topic: Optional[str] = None,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "api_key": self.api_key,
            "query": query,
            "max_results": max(1, min(20, int(max_results))),
            "search_depth": search_depth,
        }
        if topic:
            payload["topic"] = topic

        try:
            data = self.client.post("/search", json_data=payload, cost_units=1.0)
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
