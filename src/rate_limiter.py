"""Rate limiting for SEO/GEO Framework."""
import time
import logging
from typing import Dict, Optional
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)


class RateLimiter:
    """Token bucket rate limiter for API calls."""
    
    def __init__(self, limits: Optional[Dict[str, int]] = None):
        self.limits = limits or {
            'default': 10,
            'serp_api': 100,
            'openai': 60,
            'anthropic': 60,
            'google': 100,
        }
        self.requests: Dict[str, list] = {}
    
    def check_limit(self, service: str) -> bool:
        """Check if request is allowed under rate limit."""
        if service not in self.limits:
            return True
        
        now = datetime.now()
        limit = self.limits[service]
        minute_ago = now - timedelta(minutes=1)
        
        if service not in self.requests:
            self.requests[service] = []
        
        self.requests[service] = [ts for ts in self.requests[service] if ts > minute_ago]
        current = len(self.requests[service])
        
        if current >= limit:
            logger.warning(f"Rate limit reached for {service}: {current}/{limit}")
            return False
        
        self.requests[service].append(now)
        return True
    
    def wait_if_needed(self, service: str) -> float:
        """Calculate wait time if rate limited."""
        if service not in self.limits or service not in self.requests:
            return 0.0
        
        now = datetime.now()
        limit = self.limits[service]
        minute_ago = now - timedelta(minutes=1)
        
        recent = [ts for ts in self.requests[service] if ts > minute_ago]
        if len(recent) >= limit:
            oldest = min(recent)
            wait_time = 60 - (now - oldest).total_seconds()
            return max(0.0, wait_time)
        return 0.0
    
    def acquire(self, service: str, blocking: bool = True) -> bool:
        """Acquire permission to make a request."""
        if self.check_limit(service):
            return True
        if not blocking:
            return False
        wait_time = self.wait_if_needed(service)
        if wait_time > 0:
            logger.info(f"Rate limited on {service}, waiting {wait_time:.2f}s")
            time.sleep(wait_time)
        return self.check_limit(service)


# Global rate limiter instance
rate_limiter = RateLimiter()


__all__ = ['RateLimiter', 'rate_limiter']
