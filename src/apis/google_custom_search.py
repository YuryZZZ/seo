from typing import Any, Dict, Optional

try:
    from src.api_client import APIClient, APIError
except ImportError:  # pragma: no cover - fallback for direct script imports
    from api_client import APIClient, APIError

from .service_registry import get_service_contract


class GoogleCustomSearchAPI:
    service_name = "google_custom_search"

    def __init__(self, api_key: str, search_engine_id: str):
        if not api_key:
            raise ValueError("Google API key is required.")
        if not search_engine_id:
            raise ValueError("Google Custom Search engine ID is required.")
        self.api_key = api_key
        self.search_engine_id = search_engine_id
        self.contract = get_service_contract(self.service_name)
        self.client = APIClient(
            base_url=self.contract.base_url or "https://www.googleapis.com/customsearch/v1",
            timeout=self.contract.timeout_s,
            max_retries=self.contract.retry_policy.max_attempts,
            service_name=self.service_name,
        )

    def search(
        self,
        query: str,
        num: int = 10,
        start: int = 1,
        gl: Optional[str] = None,
        hl: Optional[str] = None,
    ) -> Dict[str, Any]:
        params: Dict[str, Any] = {
            "key": self.api_key,
            "cx": self.search_engine_id,
            "q": query,
            "num": max(1, min(10, int(num))),
            "start": max(1, int(start)),
        }
        if gl:
            params["gl"] = gl
        if hl:
            params["hl"] = hl

        try:
            data = self.client.get("/", params=params, cost_units=1.0)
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

    def get_search_metadata(self, query: str) -> Dict[str, Any]:
        response = self.search(query=query, num=1, start=1)
        if response.get("status") != "ok":
            return {"total_results": "0"}
        data = response.get("data", {})
        info = data.get("searchInformation", {}) if isinstance(data, dict) else {}
        return {
            "total_results": str(info.get("totalResults", "0")),
            "search_time": info.get("searchTime"),
        }
