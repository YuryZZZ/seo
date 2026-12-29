"""Backlink automators for Section H - Off-Page SEO.

Implements:
- BacklinkCountAutomator: Fetch backlink count from provider API
- ReferringDomainsAutomator: Count unique referring domains
"""

import time
import logging
from typing import Dict, Any, Optional
from dataclasses import dataclass
from ..base_automator import BaseAutomator

logger = logging.getLogger(__name__)


@dataclass
class BacklinkData:
    """Backlink metrics data structure."""
    backlink_count: int
    referring_domains: int
    dofollow_links: int
    nofollow_links: int
    source: str


class BacklinkCountAutomator(BaseAutomator):
    """Fetch backlink count from provider API.
    
    Column: backlink_count
    Scoring: 0-50 poor, 50-200 average, 200+ excellent
    """
    
    COLUMN_NAME = "backlink_count"
    API_RATE_LIMIT = 1.0  # seconds between requests
    
    def __init__(self, api_client: Optional[Any] = None):
        super().__init__()
        self.api_client = api_client
        self._last_request_time = 0
    
    def _rate_limit(self) -> None:
        """Enforce rate limiting between API calls."""
        elapsed = time.time() - self._last_request_time
        if elapsed < self.API_RATE_LIMIT:
            time.sleep(self.API_RATE_LIMIT - elapsed)
        self._last_request_time = time.time()
    
    def _fetch_from_provider(self, url: str) -> Optional[int]:
        """Fetch backlink count from injected provider client."""
        try:
            if self.api_client and hasattr(self.api_client, "get_backlink_count"):
                self._rate_limit()
                return self.api_client.get_backlink_count(url)
        except Exception as e:
            logger.warning(f"Provider API error: {e}")
        return None
    
    def _mock_backlink_count(self, url: str) -> int:
        """Generate mock backlink count for testing."""
        # Deterministic mock based on URL hash
        url_hash = sum(ord(c) for c in url)
        return 50 + (url_hash % 450)  # Range: 50-500
    
    def _score_backlinks(self, count: int) -> Dict[str, Any]:
        """Score backlink count.
        
        Scoring:
        - 0-50: poor (score 1)
        - 50-200: average (score 2)
        - 200+: excellent (score 3)
        """
        if count < 50:
            return {"rating": "poor", "score": 1, "recommendation": "Build more quality backlinks"}
        elif count < 200:
            return {"rating": "average", "score": 2, "recommendation": "Continue link building efforts"}
        else:
            return {"rating": "excellent", "score": 3, "recommendation": "Strong backlink profile"}
    
    def run(self, url: str) -> Dict[str, Any]:
        """Fetch backlink count for a URL.
        
        Args:
            url: The URL to analyze
            
        Returns:
            Dict with backlink_count, source, score, and metadata
        """
        if not url:
            return self._error_result("URL is required")
        
        backlink_count = self._fetch_from_provider(url)
        source = "provider"
        
        if backlink_count is None:
            backlink_count = self._mock_backlink_count(url)
            source = "mock"
        
        scoring = self._score_backlinks(backlink_count)
        
        return {
            "success": True,
            self.COLUMN_NAME: backlink_count,
            "source": source,
            "scoring": scoring,
            "metadata": {
                "url": url,
                "timestamp": time.time()
            }
        }
    
    def _error_result(self, message: str) -> Dict[str, Any]:
        """Return error result."""
        return {
            "success": False,
            self.COLUMN_NAME: 0,
            "error": message,
            "source": "error"
        }


class ReferringDomainsAutomator(BaseAutomator):
    """Count unique referring domains.
    
    Column: referring_domains
    Scoring: 0-20 poor, 20-100 average, 100+ excellent
    """
    
    COLUMN_NAME = "referring_domains"
    API_RATE_LIMIT = 1.0
    
    def __init__(self, api_client: Optional[Any] = None):
        super().__init__()
        self.api_client = api_client
        self._last_request_time = 0
    
    def _rate_limit(self) -> None:
        """Enforce rate limiting."""
        elapsed = time.time() - self._last_request_time
        if elapsed < self.API_RATE_LIMIT:
            time.sleep(self.API_RATE_LIMIT - elapsed)
        self._last_request_time = time.time()
    
    def _fetch_from_provider(self, url: str) -> Optional[int]:
        """Fetch referring domains from injected provider client."""
        try:
            if self.api_client and hasattr(self.api_client, "get_referring_domains"):
                self._rate_limit()
                return self.api_client.get_referring_domains(url)
        except Exception as e:
            logger.warning(f"Provider API error: {e}")
        return None
    
    def _mock_referring_domains(self, url: str) -> int:
        """Generate mock referring domains for testing."""
        url_hash = sum(ord(c) for c in url)
        return 10 + (url_hash % 190)  # Range: 10-200
    
    def _score_referring_domains(self, count: int) -> Dict[str, Any]:
        """Score referring domains count.
        
        Scoring:
        - 0-20: poor (score 1)
        - 20-100: average (score 2)
        - 100+: excellent (score 3)
        """
        if count < 20:
            return {"rating": "poor", "score": 1, "recommendation": "Diversify link sources"}
        elif count < 100:
            return {"rating": "average", "score": 2, "recommendation": "Good domain diversity"}
        else:
            return {"rating": "excellent", "score": 3, "recommendation": "Excellent domain diversity"}
    
    def run(self, url: str) -> Dict[str, Any]:
        """Count referring domains for a URL.
        
        Args:
            url: The URL to analyze
            
        Returns:
            Dict with referring_domains, source, score, and metadata
        """
        if not url:
            return self._error_result("URL is required")
        
        referring_domains = self._fetch_from_provider(url)
        source = "provider"
        
        if referring_domains is None:
            referring_domains = self._mock_referring_domains(url)
            source = "mock"
        
        scoring = self._score_referring_domains(referring_domains)
        
        return {
            "success": True,
            self.COLUMN_NAME: referring_domains,
            "source": source,
            "scoring": scoring,
            "metadata": {
                "url": url,
                "timestamp": time.time()
            }
        }
    
    def _error_result(self, message: str) -> Dict[str, Any]:
        """Return error result."""
        return {
            "success": False,
            self.COLUMN_NAME: 0,
            "error": message,
            "source": "error"
        }
