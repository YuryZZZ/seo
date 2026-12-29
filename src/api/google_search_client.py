"""Google Custom Search API Client for SERP research."""

import os
import time
import logging
from typing import Dict, List, Optional, Any
from datetime import datetime, timedelta
import requests

logger = logging.getLogger(__name__)


class GoogleSearchClient:
    """Client for Google Custom Search API.
    
    Provides SERP research capabilities with rate limiting.
    Free tier: 100 requests per day.
    """
    
    BASE_URL = "https://www.googleapis.com/customsearch/v1"
    RATE_LIMIT = 100  # requests per day for free tier
    RATE_LIMIT_WINDOW = timedelta(days=1)
    
    def __init__(
        self,
        api_key: Optional[str] = None,
        search_engine_id: Optional[str] = None
    ):
        """Initialize Google Search client.
        
        Args:
            api_key: Google API key (defaults to GOOGLE_API_KEY env var)
            search_engine_id: Custom search engine ID (defaults to GOOGLE_SEARCH_ENGINE_ID env var)
        """
        self.api_key = api_key or os.getenv(self._get_env_key())
        self.search_engine_id = search_engine_id or os.getenv(self._get_cx_key())
        
        # Rate limiting state
        self._request_times: List[datetime] = []
        self._last_request_time: Optional[datetime] = None
        self._min_delay = 1.0  # Minimum seconds between requests
        
        if not self.api_key:
            logger.warning("Google API key not provided")
        if not self.search_engine_id:
            logger.warning("Google Search Engine ID not provided")
    
    @staticmethod
    def _get_env_key() -> str:
        """Get environment variable name for API key."""
        return "GOOGLE_API_KEY"
    
    @staticmethod
    def _get_cx_key() -> str:
        """Get environment variable name for search engine ID."""
        return "GOOGLE_SEARCH_ENGINE_ID"
    
    def _check_rate_limit(self) -> bool:
        """Check if request can be made within rate limits.
        
        Returns:
            True if request is allowed, False otherwise
        """
        now = datetime.now()
        cutoff = now - self.RATE_LIMIT_WINDOW
        
        # Clean old requests outside window
        self._request_times = [t for t in self._request_times if t > cutoff]
        
        # Check daily limit
        if len(self._request_times) >= self.RATE_LIMIT:
            logger.warning(f"Daily rate limit reached ({self.RATE_LIMIT} requests)")
            return False
        
        # Enforce minimum delay between requests
        if self._last_request_time:
            elapsed = (now - self._last_request_time).total_seconds()
            if elapsed < self._min_delay:
                sleep_time = self._min_delay - elapsed
                logger.debug(f"Rate limiting: sleeping {sleep_time:.2f}s")
                time.sleep(sleep_time)
        
        return True
    
    def _record_request(self) -> None:
        """Record request timestamp for rate limiting."""
        now = datetime.now()
        self._request_times.append(now)
        self._last_request_time = now
    
    def search(
        self,
        query: str,
        num_results: int = 10
    ) -> Dict[str, Any]:
        """Execute search query.
        
        Args:
            query: Search query string
            num_results: Number of results to return (max 10 for free tier)
        
        Returns:
            Raw API response as dictionary
        
        Raises:
            ValueError: If API key or search engine ID not configured
            requests.RequestException: If API request fails
        """
        if not self.api_key or not self.search_engine_id:
            raise ValueError(
                "Google API key and Search Engine ID required. "
                f"Set {self._get_env_key()} and {self._get_cx_key()} environment variables."
            )
        
        if not self._check_rate_limit():
            raise RuntimeError("Rate limit exceeded. Try again later.")
        
        # Clamp results to valid range
        num_results = max(1, min(num_results, 10))
        
        params = {
            "key": self.api_key,
            "cx": self.search_engine_id,
            "q": query,
            "num": num_results
        }
        
        logger.info(f"Executing search: {query[:50]}...")
        
        try:
            response = requests.get(
                self.BASE_URL,
                params=params,
                timeout=30
            )
            response.raise_for_status()
            self._record_request()
            
            return response.json()
            
        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 429:
                logger.error("Google API quota exceeded")
            elif e.response.status_code == 403:
                logger.error("Invalid API key or search engine ID")
            raise
    
    def get_search_metadata(self, query: str) -> Dict[str, Any]:
        """Get search metadata including total results and search time.
        
        Args:
            query: Search query string
        
        Returns:
            Dictionary with total_results, search_time, and query metadata
        """
        data = self.search(query, num_results=1)
        
        search_info = data.get("searchInformation", {})
        
        return {
            "query": query,
            "total_results": search_info.get("totalResults", "0"),
            "search_time": search_info.get("searchTime", 0.0),
            "formatted_total": search_info.get("formattedTotalResults", "0"),
            "formatted_time": search_info.get("formattedSearchTime", "0"),
            "requests_today": len(self._request_times),
            "remaining_quota": max(0, self.RATE_LIMIT - len(self._request_times))
        }
    
    def get_serp_links(self, query: str) -> List[str]:
        """Extract URLs from SERP for given query.
        
        Args:
            query: Search query string
        
        Returns:
            List of result URLs
        """
        data = self.search(query, num_results=10)
        
        links = []
        items = data.get("items", [])
        
        for item in items:
            link = item.get("link")
            if link:
                links.append(link)
        
        logger.info(f"Extracted {len(links)} URLs from SERP")
        return links
    
    def is_configured(self) -> bool:
        """Check if client has valid configuration.
        
        Returns:
            True if API key and search engine ID are set
        """
        return bool(self.api_key and self.search_engine_id)
    
    def get_quota_status(self) -> Dict[str, Any]:
        """Get current quota usage status.
        
        Returns:
            Dictionary with quota information
        """
        now = datetime.now()
        cutoff = now - self.RATE_LIMIT_WINDOW
        self._request_times = [t for t in self._request_times if t > cutoff]
        
        used = len(self._request_times)
        remaining = max(0, self.RATE_LIMIT - used)
        
        return {
            "limit": self.RATE_LIMIT,
            "used": used,
            "remaining": remaining,
            "reset_time": (self._request_times[0] + self.RATE_LIMIT_WINDOW) if self._request_times else now,
            "window_hours": 24
        }
