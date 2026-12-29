from typing import Any, Dict

try:
    from src.api_client import APIClient, APIError
except ImportError:  # pragma: no cover - fallback for direct script imports
    from api_client import APIClient, APIError

from .service_registry import get_service_contract


class PerplexitySearchAPI:
    service_name = "perplexity_search"

    def __init__(self, api_key: str):
        if not api_key:
            raise ValueError("Perplexity API key is required.")
        self.api_key = api_key
        self.contract = get_service_contract(self.service_name)
        self.client = APIClient(
            base_url=self.contract.base_url or "https://api.perplexity.ai",
            timeout=self.contract.timeout_s,
            max_retries=self.contract.retry_policy.max_attempts,
            service_name=self.service_name,
        )

    def search(
        self,
        query: str,
        model: str = "sonar",
        max_tokens: int = 800,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": "Return concise web-grounded answers with sources."},
                {"role": "user", "content": query},
            ],
            "max_tokens": max_tokens,
        }

        headers = {
            "Authorization": f"Bearer {self.api_key}",
        }

        try:
            data = self.client.post("/chat/completions", json_data=payload, headers=headers, cost_units=1.0)
            return {
                "status": "ok",
                "query": query,
                "model": model,
                "data": data,
                "budget": self.client.last_budget_event.to_dict() if self.client.last_budget_event else None,
            }
        except APIError as exc:
            return {
                "status": "error",
                "query": query,
                "model": model,
                "error": str(exc),
                "error_status_code": exc.status_code,
            }
