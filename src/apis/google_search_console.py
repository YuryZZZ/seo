from typing import Any, Dict, List, Optional
import urllib.parse

try:
    from src.api_client import APIClient, APIError
except ImportError:  # pragma: no cover - fallback for direct script imports
    from api_client import APIClient, APIError

from .service_registry import get_service_contract


class GoogleSearchConsoleAPI:
    service_name = "google_search_console"

    def __init__(self, api_key: str):
        if not api_key:
            raise ValueError("Google Search Console credential is required.")
        self.api_key = api_key
        self.contract = get_service_contract(self.service_name)
        self.client = APIClient(
            base_url=self.contract.base_url or "https://www.googleapis.com/webmasters/v3",
            timeout=self.contract.timeout_s,
            max_retries=self.contract.retry_policy.max_attempts,
            service_name=self.service_name,
        )

    def _headers_for_auth(self) -> Dict[str, str]:
        # If token looks like OAuth access token, use Bearer auth; otherwise use key query param.
        if self.api_key.startswith("ya29.") or self.api_key.startswith("Bearer "):
            token = self.api_key.replace("Bearer ", "", 1)
            return {"Authorization": f"Bearer {token}"}
        return {}

    def get_search_analytics(
        self,
        site_url: str,
        start_date: str,
        end_date: str,
        dimensions: Optional[List[str]] = None,
        row_limit: int = 1000,
    ) -> Dict[str, Any]:
        if dimensions is None:
            dimensions = ["query", "page"]

        payload: Dict[str, Any] = {
            "startDate": start_date,
            "endDate": end_date,
            "dimensions": dimensions,
            "rowLimit": row_limit,
        }
        encoded_site_url = urllib.parse.quote_plus(site_url)
        endpoint = f"/sites/{encoded_site_url}/searchAnalytics/query"

        params = {}
        headers = self._headers_for_auth()
        if not headers:
            params["key"] = self.api_key

        try:
            data = self.client.post(
                endpoint,
                json_data=payload,
                params=params,
                headers=headers,
                cost_units=1.0,
            )
            return {
                "status": "ok",
                "site_url": site_url,
                "start_date": start_date,
                "end_date": end_date,
                "data": data,
                "budget": self.client.last_budget_event.to_dict() if self.client.last_budget_event else None,
            }
        except APIError as exc:
            return {
                "status": "error",
                "site_url": site_url,
                "start_date": start_date,
                "end_date": end_date,
                "error": str(exc),
                "error_status_code": exc.status_code,
            }
