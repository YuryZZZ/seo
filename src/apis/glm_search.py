from typing import Any, Dict

try:
    from src.api_client import APIClient, APIError
except ImportError:  # pragma: no cover - fallback for direct script imports
    from api_client import APIClient, APIError

from .service_registry import get_service_contract


class GLMSearchAPI:
    service_name = "glm_search"

    def __init__(self, api_key: str):
        if not api_key:
            raise ValueError("GLM API key is required.")
        self.api_key = api_key
        self.contract = get_service_contract(self.service_name)
        self.client = APIClient(
            base_url=self.contract.base_url or "https://open.bigmodel.cn/api/paas/v4",
            timeout=self.contract.timeout_s,
            max_retries=self.contract.retry_policy.max_attempts,
            service_name=self.service_name,
        )

    def search(self, query: str, model: str = "glm-4.5", use_web_search: bool = True) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": query}],
        }
        if use_web_search:
            payload["tools"] = [{"type": "web_search"}]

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
