"""Rate Limiter for SEO/GEO Framework.

Implements token bucket algorithm for rate limiting with support
for both synchronous and asynchronous acquisition patterns.
"""

import time
import asyncio
import logging
from typing import Optional
from threading import Lock

logger = logging.getLogger(__name__)


class RateLimiter:
    """Token bucket rate limiter for API request throttling.
    
    Supports both sync and async patterns with configurable
    requests per second and burst capacity.
    
    Attributes:
        requests_per_second: Target rate limit (tokens per second)
        burst_size: Maximum tokens that can be accumulated
        _tokens: Current available tokens
        _last_update: Timestamp of last token update
        _lock: Thread lock for sync operations
    """
    
    def __init__(
        self,
        requests_per_second: float = 1.0,
        burst_size: int = 5,
        min_interval: Optional[float] = None
    ):
        """Initialize rate limiter.
        
        Args:
            requests_per_second: Target rate limit (default 1.0)
            burst_size: Maximum burst size (default 5)
            min_interval: Minimum seconds between requests (optional override)
        """
        self.requests_per_second = requests_per_second
        self.burst_size = burst_size
        self.min_interval = min_interval or (1.0 / requests_per_second)
        
        self._tokens = float(burst_size)
        self._last_update = time.monotonic()
        self._lock = Lock()
        self._async_lock = asyncio.Lock()
        
    def _add_tokens(self) -> None:
        """Add tokens based on elapsed time since last update."""
        now = time.monotonic()
        elapsed = now - self._last_update
        self._last_update = now
        
        # Add tokens proportional to elapsed time
        tokens_to_add = elapsed * self.requests_per_second
        self._tokens = min(self.burst_size, self._tokens + tokens_to_add)
        
    def acquire(self, blocking: bool = True, timeout: Optional[float] = None) -> bool:
        """Acquire a token for synchronous request (blocking or non-blocking).
        
        Args:
            blocking: If True, block until token available
            timeout: Maximum seconds to wait if blocking
            
        Returns:
            True if token acquired, False if would block and blocking=False
        """
        with self._lock:
            self._add_tokens()
            
            if self._tokens >= 1.0:
                self._tokens -= 1.0
                logger.debug("Rate limiter token acquired (sync)")
                return True
            
            if not blocking:
                logger.debug("Rate limiter would block, returning False")
                return False
            
            # Calculate wait time
            tokens_needed = 1.0 - self._tokens
            wait_time = tokens_needed / self.requests_per_second
            
            if timeout is not None and wait_time > timeout:
                logger.warning(f"Rate limiter timeout: need {wait_time:.2f}s, timeout {timeout}s")
                return False
        
        # Wait outside the lock to allow other threads to add tokens
        if blocking:
            time.sleep(wait_time)
            return self.acquire(blocking=True, timeout=timeout)
            
        return False
        
    async def aacquire(self, blocking: bool = True, timeout: Optional[float] = None) -> bool:
        """Acquire a token for asynchronous request.
        
        Args:
            blocking: If True, block until token available
            timeout: Maximum seconds to wait if blocking
            
        Returns:
            True if token acquired, False if would block and blocking=False
        """
        async with self._async_lock:
            self._add_tokens()
            
            if self._tokens >= 1.0:
                self._tokens -= 1.0
                logger.debug("Rate limiter token acquired (async)")
                return True
            
            if not blocking:
                logger.debug("Rate limiter would block (async), returning False")
                return False
            
            # Calculate wait time
            tokens_needed = 1.0 - self._tokens
            wait_time = tokens_needed / self.requests_per_second
            
            if timeout is not None and wait_time > timeout:
                logger.warning(f"Rate limiter async timeout: need {wait_time:.2f}s, timeout {timeout}s")
                return False
        
        # Wait outside the lock
        if blocking:
            await asyncio.sleep(wait_time)
            return await self.aacquire(blocking=True, timeout=timeout)
            
        return False
    
    def get_wait_time(self) -> float:
        """Calculate seconds until next token will be available.
        
        Returns:
            Estimated seconds to wait for next token
        """
        with self._lock:
            self._add_tokens()
            
            if self._tokens >= 1.0:
                return 0.0
                
            tokens_needed = 1.0 - self._tokens
            return tokens_needed / self.requests_per_second
    
    async def aget_wait_time(self) -> float:
        """Async version of get_wait_time."""
        async with self._async_lock:
            self._add_tokens()
            
            if self._tokens >= 1.0:
                return 0.0
                
            tokens_needed = 1.0 - self._tokens
            return tokens_needed / self.requests_per_second
    
    def reset(self) -> None:
        """Reset rate limiter to full token capacity."""
        with self._lock:
            self._tokens = float(self.burst_size)
            self._last_update = time.monotonic()
        logger.info("Rate limiter reset")
