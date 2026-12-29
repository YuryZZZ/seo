"""
Rate Limiter for Leonardo AI API.

Implements token bucket algorithm for smooth rate limiting.
"""

import time
import threading
from typing import Optional, Callable
from functools import wraps
import logging

logger = logging.getLogger(__name__)


class RateLimiter:
    """
    Token bucket rate limiter for API calls.
    
    Thread-safe implementation that ensures API rate limits are respected.
    """
    
    def __init__(
        self,
        calls_per_minute: int = 30,
        burst_size: Optional[int] = None,
        name: str = "default"
    ):
        """
        Initialize the rate limiter.
        
        Args:
            calls_per_minute: Maximum calls allowed per minute
            burst_size: Maximum burst size (default: same as calls_per_minute)
            name: Identifier for logging purposes
        """
        self.calls_per_minute = calls_per_minute
        self.burst_size = burst_size or calls_per_minute
        self.name = name
        
        # Token bucket state
        self.tokens = float(self.burst_size)
        self.last_update = time.time()
        self.lock = threading.Lock()
        
        # Rate calculation
        self.rate = calls_per_minute / 60.0  # tokens per second
    
    def _refill(self) -> None:
        """Refill tokens based on elapsed time."""
        now = time.time()
        elapsed = now - self.last_update
        self.tokens = min(
            self.burst_size,
            self.tokens + elapsed * self.rate
        )
        self.last_update = now
    
    def acquire(self, tokens: int = 1) -> bool:
        """
        Try to acquire tokens without waiting.
        
        Args:
            tokens: Number of tokens to acquire
            
        Returns:
            True if tokens were acquired, False otherwise
        """
        with self.lock:
            self._refill()
            if self.tokens >= tokens:
                self.tokens -= tokens
                return True
            return False
    
    def wait(self, tokens: int = 1) -> float:
        """
        Wait until tokens are available and acquire them.
        
        Args:
            tokens: Number of tokens to acquire
            
        Returns:
            Time waited in seconds
        """
        start_time = time.time()
        
        while True:
            with self.lock:
                self._refill()
                if self.tokens >= tokens:
                    self.tokens -= tokens
                    break
            
            # Calculate wait time
            wait_time = (tokens - self.tokens) / self.rate
            wait_time = max(0.1, min(wait_time, 1.0))  # Cap at 1 second
            
            logger.debug(f"[{self.name}] Rate limit hit, waiting {wait_time:.2f}s")
            time.sleep(wait_time)
        
        return time.time() - start_time
    
    def get_wait_time(self, tokens: int = 1) -> float:
        """
        Get the estimated wait time without acquiring tokens.
        
        Args:
            tokens: Number of tokens needed
            
        Returns:
            Estimated wait time in seconds
        """
        with self.lock:
            self._refill()
            if self.tokens >= tokens:
                return 0.0
            return (tokens - self.tokens) / self.rate
    
    def reset(self) -> None:
        """Reset the rate limiter to full capacity."""
        with self.lock:
            self.tokens = float(self.burst_size)
            self.last_update = time.time()
    
    @property
    def available(self) -> float:
        """Get current number of available tokens."""
        with self.lock:
            self._refill()
            return self.tokens


def rate_limit(calls_per_minute: int = 10):
    """
    Decorator for rate-limiting function calls.
    
    Usage:
        @rate_limit(calls_per_minute=10)
        def my_api_call():
            ...
    """
    limiter = RateLimiter(calls_per_minute=calls_per_minute)
    
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            limiter.wait()
            return func(*args, **kwargs)
        return wrapper
    
    return decorator
