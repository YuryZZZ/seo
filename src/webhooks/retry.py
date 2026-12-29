"""Webhook Retry Logic for SEO/GEO Framework.

Provides exponential backoff retry mechanism for webhook deliveries.
"""

import asyncio
import random
from typing import Callable, TypeVar, Any, Optional
from functools import wraps

import aiohttp
import httpx


T = TypeVar('T')


class WebhookRetry:
    """Handles retry logic with exponential backoff for webhooks."""
    
    def __init__(
        self,
        max_retries: int = 3,
        base_delay: float = 1.0,
        max_delay: float = 60.0,
        exponential_base: float = 2.0,
        jitter: bool = True
    ) -> None:
        """Initialize retry configuration.
        
        Args:
            max_retries: Maximum number of retry attempts
            base_delay: Initial delay between retries in seconds
            max_delay: Maximum delay between retries in seconds
            exponential_base: Base for exponential calculation
            jitter: Whether to add random jitter to delays
        """
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.exponential_base = exponential_base
        self.jitter = jitter
    
    def calculate_backoff(self, attempt: int) -> float:
        """Calculate delay for a given retry attempt.
        
        Args:
            attempt: The retry attempt number (0-indexed)
            
        Returns:
            Delay in seconds
        """
        delay = self.base_delay * (self.exponential_base ** attempt)
        delay = min(delay, self.max_delay)
        
        if self.jitter:
            delay = delay * (0.5 + random.random() * 0.5)
        
        return delay
    
    async def execute_with_retry(
        self,
        func: Callable[..., Any],
        *args: Any,
        **kwargs: Any
    ) -> Any:
        """Execute a function with retry logic.
        
        Args:
            func: The async function to execute
            *args: Positional arguments for the function
            **kwargs: Keyword arguments for the function
            
        Returns:
            The function result
            
        Raises:
            Exception: The last exception after all retries exhausted
        """
        last_exception: Optional[Exception] = None
        
        for attempt in range(self.max_retries + 1):
            try:
                return await func(*args, **kwargs)
            except (
                aiohttp.ClientError,
                aiohttp.ClientConnectorError,
                asyncio.TimeoutError,
                httpx.ConnectError,
                httpx.TimeoutException
            ) as e:
                last_exception = e
                
                if attempt < self.max_retries:
                    delay = self.calculate_backoff(attempt)
                    await asyncio.sleep(delay)
                else:
                    break
        
        raise last_exception or Exception("All retry attempts failed")
    
    async def send_with_retry(
        self,
        url: str,
        payload: Any,
        headers: Optional[dict] = None,
        http_client: str = "aiohttp"
    ) -> bool:
        """Send webhook with automatic retry on failure.
        
        Args:
            url: The webhook URL
            payload: The payload to send (dict or string)
            headers: Optional headers dict
            http_client: Which client to use ("aiohttp" or "httpx")
            
        Returns:
            True if successful, False otherwise
        """
        headers = headers or {}
        headers.setdefault("Content-Type", "application/json")
        
        async def _send_aiohttp() -> bool:
            timeout = aiohttp.ClientTimeout(total=30)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(url, json=payload, headers=headers) as resp:
                    return 200 <= resp.status < 300
        
        async def _send_httpx() -> bool:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(url, json=payload, headers=headers)
                return 200 <= response.status_code < 300
        
        try:
            if http_client == "httpx":
                await self.execute_with_retry(_send_httpx)
            else:
                await self.execute_with_retry(_send_aiohttp)
            return True
        except Exception:
            return False


def with_retry(
    max_retries: int = 3,
    base_delay: float = 1.0,
    exceptions: tuple = (Exception,)
) -> Callable:
    """Decorator to add retry logic to async functions.
    
    Args:
        max_retries: Maximum number of retries
        base_delay: Base delay between retries
        exceptions: Tuple of exceptions to catch
        
    Returns:
        Decorator function
    """
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        retry_handler = WebhookRetry(max_retries=max_retries, base_delay=base_delay)
        
        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> T:
            async def _wrapper() -> T:
                return await func(*args, **kwargs)
            
            return await retry_handler.execute_with_retry(_wrapper)
        
        return wrapper
    return decorator
