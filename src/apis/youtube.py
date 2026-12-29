from typing import Any, Dict

try:
    from src.api_client import APIClient, APIError
except ImportError:  # pragma: no cover - fallback for direct script imports
    from api_client import APIClient, APIError

from .service_registry import get_service_contract


class YouTubeDataAPI:
    service_name = "youtube_data_api"

    def __init__(self, api_key: str):
        if not api_key:
            raise ValueError("YouTube API key is required.")
        self.api_key = api_key
        self.contract = get_service_contract(self.service_name)
        self.client = APIClient(
            base_url=self.contract.base_url or "https://www.googleapis.com/youtube/v3",
            timeout=self.contract.timeout_s,
            max_retries=self.contract.retry_policy.max_attempts,
            service_name=self.service_name,
        )

    def get_video_details(self, video_id: str) -> Dict[str, Any]:
        params = {
            "part": "snippet,contentDetails,statistics",
            "id": video_id,
            "key": self.api_key,
        }
        try:
            data = self.client.get("/videos", params=params, cost_units=1.0)
            return {
                "status": "ok",
                "video_id": video_id,
                "data": data,
                "budget": self.client.last_budget_event.to_dict() if self.client.last_budget_event else None,
            }
        except APIError as exc:
            return {
                "status": "error",
                "video_id": video_id,
                "error": str(exc),
                "error_status_code": exc.status_code,
            }
