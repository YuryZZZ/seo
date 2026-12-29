import os
import time
import json
import logging
import urllib.parse
from typing import Dict, Any, Optional, List, Union

import requests
from requests.adapters import HTTPAdapter
from requests.packages.urllib3.util.retry import Retry

try:
    from .apis.service_registry import BudgetLimitExceeded, enforce_service_budget
except ImportError:  # pragma: no cover - fallback for direct script imports
    from apis.service_registry import BudgetLimitExceeded, enforce_service_budget

logger = logging.getLogger(__name__)

class RateLimiter:
    """Simple rate limiter to ensure minimum time between API calls."""
    def __init__(self, calls_per_second: float):
        self.min_interval = 1.0 / calls_per_second
        self.last_call_time = 0.0

    def wait(self):
        """Blocks execution until the minimum interval has passed."""
        now = time.time()
        elapsed = now - self.last_call_time
        if elapsed < self.min_interval:
            time.sleep(self.min_interval - elapsed)
        self.last_call_time = time.time()

class APIError(Exception):
    """Base API Error."""
    def __init__(self, message: str, status_code: Optional[int] = None, response: Optional[Dict] = None):
        super().__init__(message)
        self.status_code = status_code
        self.response = response

class APIClient:
    """
    Base API Client with built-in retry logic, rate limiting, and error handling.
    Inherit from this class to build specific API clients.
    """
    
    def __init__(
        self,
        base_url: str,
        calls_per_second: float = 2.0,
        timeout: int = 30,
        max_retries: int = 3,
        service_name: Optional[str] = None,
        enforce_budget: bool = True,
    ):
        self.base_url = base_url.rstrip('/')
        self.timeout = timeout
        self.rate_limiter = RateLimiter(calls_per_second)
        self.service_name = service_name
        self.enforce_budget = enforce_budget
        self.last_budget_event = None
        
        # Configure robust retry logic for transient errors and rate limits
        retry_strategy = Retry(
            total=max_retries,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["HEAD", "GET", "POST", "PUT", "DELETE", "OPTIONS", "TRACE"]
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        self.session = requests.Session()
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)

    def _get_headers(self) -> Dict[str, str]:
        """Override this method to provide custom headers (like Authorization)."""
        return {"Content-Type": "application/json"}

    def request(self, method: str, endpoint: str, **kwargs) -> Dict[str, Any]:
        """Core request method handling rate limits and HTTP errors."""
        self.rate_limiter.wait()

        # Optional request-level budget control.
        cost_units = float(kwargs.pop("cost_units", 1.0))
        request_enforce_budget = bool(kwargs.pop("enforce_budget", self.enforce_budget))
        if request_enforce_budget and self.service_name:
            try:
                self.last_budget_event = enforce_service_budget(self.service_name, units=cost_units)
            except KeyError:
                logger.warning("Service '%s' is not registered for budget enforcement.", self.service_name)
            except BudgetLimitExceeded:
                raise
        
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        headers = self._get_headers()
        
        # Merge any ad-hoc headers if provided
        if 'headers' in kwargs:
            headers.update(kwargs.pop('headers'))
            
        try:
            response = self.session.request(
                method=method,
                url=url,
                headers=headers,
                timeout=self.timeout,
                **kwargs
            )
            response.raise_for_status()
            
            # Handle empty responses gracefully
            if not response.text:
                return {}
                
            return response.json()
            
        except requests.exceptions.HTTPError as e:
            status_code = e.response.status_code
            try:
                error_data = e.response.json()
            except ValueError:
                error_data = {"raw_text": e.response.text}
            
            logger.error(f"HTTPError [{status_code}] for {url}: {error_data}")
            raise APIError(f"API request failed: {e}", status_code=status_code, response=error_data)
            
        except requests.exceptions.RequestException as e:
            logger.error(f"RequestException for {url}: {str(e)}")
            raise APIError(f"Network error: {str(e)}")

    def get(self, endpoint: str, params: Optional[Dict] = None, **kwargs) -> Dict[str, Any]:
        return self.request("GET", endpoint, params=params, **kwargs)

    def post(self, endpoint: str, data: Optional[Dict] = None, json_data: Optional[Dict] = None, **kwargs) -> Dict[str, Any]:
        return self.request("POST", endpoint, data=data, json=json_data, **kwargs)

    def put(self, endpoint: str, data: Optional[Dict] = None, json_data: Optional[Dict] = None, **kwargs) -> Dict[str, Any]:
        return self.request("PUT", endpoint, data=data, json=json_data, **kwargs)
        
    def delete(self, endpoint: str, **kwargs) -> Dict[str, Any]:
        return self.request("DELETE", endpoint, **kwargs)


class PinterestClient(APIClient):
    """Pinterest API v5 Client."""
    
    def __init__(self, access_token: str):
        super().__init__(base_url="https://api.pinterest.com/v5", calls_per_second=2.0)
        self.access_token = access_token

    def _get_headers(self) -> Dict[str, str]:
        headers = super()._get_headers()
        headers["Authorization"] = f"Bearer {self.access_token}"
        return headers

    def get_user_account(self) -> Dict[str, Any]:
        return self.get("/user_account")

    def get_boards(self) -> Dict[str, Any]:
        return self.get("/boards")

    def create_pin(self, board_id: str, title: str, description: str, link: str, image_url: str) -> Dict[str, Any]:
        payload = {
            "board_id": board_id,
            "title": title,
            "description": description,
            "link": link,
            "media_source": {
                "source_type": "image_url",
                "url": image_url
            }
        }
        return self.post("/pins", json_data=payload)


class YouTubeClient(APIClient):
    """YouTube Data API v3 Client."""
    
    def __init__(self, api_key: str):
        # YouTube quota usage can be strict; setting a safe limit
        super().__init__(
            base_url="https://www.googleapis.com/youtube/v3",
            calls_per_second=5.0,
            service_name="youtube_data_api",
        )
        self.api_key = api_key

    def get(self, endpoint: str, params: Optional[Dict] = None, **kwargs) -> Dict[str, Any]:
        if params is None:
            params = {}
        # Auto-inject the API key into params for YouTube
        params['key'] = self.api_key
        return super().get(endpoint, params=params, **kwargs)

    def search_videos(self, query: str, max_results: int = 10) -> Dict[str, Any]:
        return self.get("/search", params={
            "part": "snippet", 
            "q": query, 
            "type": "video", 
            "maxResults": max_results
        })

    def get_video_details(self, video_id: str) -> Dict[str, Any]:
        return self.get("/videos", params={
            "part": "snippet,contentDetails,statistics",
            "id": video_id
        })

    def get_captions(self, video_id: str) -> Dict[str, Any]:
        """
        Retrieves caption tracks for a specified video.
        Note: Downloading the actual caption track requires OAuth2 instead of simple API key.
        """
        return self.get("/captions", params={
            "part": "snippet", 
            "videoId": video_id
        })


class MediumClient(APIClient):
    """Medium API Client."""
    
    def __init__(self, integration_token: str):
        super().__init__(base_url="https://api.medium.com/v1", calls_per_second=1.0)
        self.integration_token = integration_token
        self._author_id = None

    def _get_headers(self) -> Dict[str, str]:
        headers = super()._get_headers()
        headers["Authorization"] = f"Bearer {self.integration_token}"
        return headers

    def get_me(self) -> Dict[str, Any]:
        res = self.get("/me")
        if "data" in res and "id" in res["data"]:
            self._author_id = res["data"]["id"]
        return res

    def create_post(self, title: str, content: str, content_format: str = "markdown", 
                    tags: List[str] = None, publish_status: str = "draft") -> Dict[str, Any]:
        if not self._author_id:
            self.get_me()
            
        if not self._author_id:
            raise APIError("Failed to retrieve author ID for Medium")
        
        payload = {
            "title": title,
            "contentFormat": content_format,
            "content": content,
            "tags": tags or [],
            "publishStatus": publish_status
        }
        return self.post(f"/users/{self._author_id}/posts", json_data=payload)


class LinkedInClient(APIClient):
    """LinkedIn API v2 Client."""
    
    def __init__(self, access_token: str):
        super().__init__(base_url="https://api.linkedin.com/v2", calls_per_second=2.0)
        self.access_token = access_token

    def _get_headers(self) -> Dict[str, str]:
        headers = super()._get_headers()
        headers["Authorization"] = f"Bearer {self.access_token}"
        headers["X-Restli-Protocol-Version"] = "2.0.0"
        return headers

    def get_me(self) -> Dict[str, Any]:
        return self.get("/userinfo") # Using standard OpenID userinfo if provisioned

    def create_share(self, author_urn: str, text: str, visibility: str = "PUBLIC") -> Dict[str, Any]:
        """Creates a text share (UGC Post) on LinkedIn."""
        payload = {
            "author": f"urn:li:person:{author_urn}",
            "lifecycleState": "PUBLISHED",
            "specificContent": {
                "com.linkedin.ugc.ShareContent": {
                    "shareCommentary": {"text": text},
                    "shareMediaCategory": "NONE"
                }
            },
            "visibility": {
                "com.linkedin.ugc.MemberNetworkVisibility": visibility
            }
        }
        return self.post("/ugcPosts", json_data=payload)


class XClient(APIClient):
    """X (Twitter) API v2 Client."""
    
    def __init__(self, bearer_token: str):
        super().__init__(base_url="https://api.twitter.com/2", calls_per_second=1.0)
        self.bearer_token = bearer_token

    def _get_headers(self) -> Dict[str, str]:
        headers = super()._get_headers()
        headers["Authorization"] = f"Bearer {self.bearer_token}"
        return headers

    def create_tweet(self, text: str) -> Dict[str, Any]:
        """Creates a tweet. Note: This endpoint typically requires OAuth 1.0a User Context, not just App Bearer token."""
        return self.post("/tweets", json_data={"text": text})
        
    def get_user_tweets(self, user_id: str, max_results: int = 10) -> Dict[str, Any]:
        return self.get(f"/users/{user_id}/tweets", params={"max_results": max_results})

    def search_recent(self, query: str, max_results: int = 10) -> Dict[str, Any]:
        return self.get("/tweets/search/recent", params={"query": query, "max_results": max_results})


class GoogleSearchConsoleClient(APIClient):
    """Google Search Console API Client."""
    
    def __init__(self, access_token: str):
        super().__init__(
            base_url="https://www.googleapis.com/webmasters/v3",
            calls_per_second=2.0,
            service_name="google_search_console",
        )
        self.access_token = access_token

    def _get_headers(self) -> Dict[str, str]:
        headers = super()._get_headers()
        headers["Authorization"] = f"Bearer {self.access_token}"
        return headers

    def get_sites(self) -> Dict[str, Any]:
        return self.get("/sites")

    def query_search_analytics(self, site_url: str, start_date: str, end_date: str, 
                               dimensions: List[str] = None, row_limit: int = 1000) -> Dict[str, Any]:
        """Queries the search analytics for a given site."""
        if dimensions is None:
            dimensions = ["query", "page"]
            
        payload = {
            "startDate": start_date,
            "endDate": end_date,
            "dimensions": dimensions,
            "rowLimit": row_limit
        }
        
        encoded_site_url = urllib.parse.quote_plus(site_url)
        return self.post(f"/sites/{encoded_site_url}/searchAnalytics/query", json_data=payload)


class GoogleKnowledgeGraphClient(APIClient):
    """Google Knowledge Graph Search API Client."""
    
    def __init__(self, api_key: str):
        super().__init__(base_url="https://kgsearch.googleapis.com/v1", calls_per_second=5.0)
        self.api_key = api_key

    def search_entities(self, query: str, limit: int = 10, types: List[str] = None) -> Dict[str, Any]:
        """Searches the Google Knowledge Graph for entities matching the query."""
        params = {
            "query": query,
            "limit": limit,
            "key": self.api_key
        }
        if types:
            params["types"] = types
            
        return self.get("/entities:search", params=params)
