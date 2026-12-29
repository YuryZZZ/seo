"""Resilient HTTP client with caching, retries, and circuit breaker pattern."""
import asyncio
import aiohttp
from typing import Optional, Dict, Any, TypeVar, Union
from datetime import datetime, timedelta
import hashlib
import json
import logging

T = TypeVar('T')
logger = logging.getLogger(__name__)


class CircuitBreaker:
    """Circuit breaker to prevent cascading failures."""
    
    STATE_CLOSED = 'closed'  # Normal operation
    STATE_OPEN = 'open'      # Failing, reject requests
    STATE_HALF_OPEN = 'half_open'  # Testing if recovered
    
    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout: int = 60,
        half_open_max_calls: int = 3
    ):
        self._failure_threshold = failure_threshold
        self._recovery_timeout = timedelta(seconds=recovery_timeout)
        self._half_open_max_calls = half_open_max_calls
        self._state = self.STATE_CLOSED
        self._failure_count = 0
        self._last_failure_time: Optional[datetime] = None
        self._half_open_calls = 0
        self._lock = asyncio.Lock()
    
    @property
    def state(self) -> str:
        return self._state
    
    async def can_execute(self) -> bool:
        """Check if request can proceed."""
        async with self._lock:
            if self._state == self.STATE_CLOSED:
                return True
            
            if self._state == self.STATE_OPEN:
                if self._last_failure_time:
                    elapsed = datetime.now() - self._last_failure_time
                    if elapsed >= self._recovery_timeout:
                        self._state = self.STATE_HALF_OPEN
                        self._half_open_calls = 0
                        logger.info("Circuit breaker entering HALF_OPEN state")
                        return True
                return False
            
            if self._state == self.STATE_HALF_OPEN:
                if self._half_open_calls < self._half_open_max_calls:
                    self._half_open_calls += 1
                    return True
                return False
            
            return False
    
    async def record_success(self) -> None:
        """Record successful request."""
        async with self._lock:
            if self._state == self.STATE_HALF_OPEN:
                self._state = self.STATE_CLOSED
                self._failure_count = 0
                logger.info("Circuit breaker recovered to CLOSED state")
            elif self._state == self.STATE_CLOSED:
                self._failure_count = 0
    
    async def record_failure(self) -> None:
        """Record failed request."""
        async with self._lock:
            self._failure_count += 1
            self._last_failure_time = datetime.now()
            
            if self._state == self.STATE_HALF_OPEN:
                self._state = self.STATE_OPEN
                logger.warning("Circuit breaker returned to OPEN state")
            elif self._failure_count >= self._failure_threshold:
                self._state = self.STATE_OPEN
                logger.warning(
                    f"Circuit breaker opened after {self._failure_count} failures"
                )


class CircuitBreakerOpenError(Exception):
    """Raised when circuit breaker is open."""
    pass


class OptimizedHTTPClient:
    """HTTP client with caching, retries, and circuit breaker support."""
    
    def __init__(
        self,
        cache: Optional[Any] = None,
        max_retries: int = 3,
        timeout: int = 30,
        circuit_breaker: Optional[CircuitBreaker] = None,
        base_backoff: float = 1.0,
        max_backoff: float = 60.0
    ):
        self._cache = cache
        self._max_retries = max_retries
        self._timeout = aiohttp.ClientTimeout(total=timeout)
        self._circuit_breaker = circuit_breaker
        self._base_backoff = base_backoff
        self._max_backoff = max_backoff
        self._session: Optional[aiohttp.ClientSession] = None
    
    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create aiohttp session."""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=self._timeout)
        return self._session
    
    async def get(
        self,
        url: str,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        cache_key: Optional[str] = None,
        cache_ttl: int = 3600
    ) -> Dict[str, Any]:
        """GET request with cache-first strategy.
        
        Args:
            url: Request URL
            params: Query parameters
            headers: Request headers
            cache_key: Optional custom cache key
            cache_ttl: Cache time-to-live in seconds
            
        Returns:
            Response data as dictionary
        """
        # Generate cache key if not provided
        if cache_key is None:
            cache_key = self._get_cache_key('GET', url, params)
        
        # Check cache first
        if self._cache is not None:
            try:
                cached = await self._cache.get(cache_key)
                if cached is not None:
                    logger.debug(f"Cache hit for GET {url}")
                    return cached
            except Exception as e:
                logger.warning(f"Cache read error: {e}")
        
        # Make request
        kwargs = {}
        if params:
            kwargs['params'] = params
        if headers:
            kwargs['headers'] = headers
        
        result = await self._request_with_retry('GET', url, **kwargs)
        
        # Cache successful result
        if self._cache is not None and result:
            try:
                await self._cache.set(cache_key, result, ttl=cache_ttl)
                logger.debug(f"Cached response for GET {url}")
            except Exception as e:
                logger.warning(f"Cache write error: {e}")
        
        return result
    
    async def post(
        self,
        url: str,
        data: Optional[Dict[str, Any]] = None,
        json_data: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        use_cache: bool = False,
        cache_ttl: int = 3600
    ) -> Dict[str, Any]:
        """POST request with optional caching.
        
        Args:
            url: Request URL
            data: Form data
            json_data: JSON body
            headers: Request headers
            use_cache: Whether to cache the response
            cache_ttl: Cache time-to-live in seconds
            
        Returns:
            Response data as dictionary
        """
        cache_key = None
        if use_cache and self._cache is not None:
            cache_key = self._get_cache_key('POST', url, {'data': data, 'json': json_data})
            try:
                cached = await self._cache.get(cache_key)
                if cached is not None:
                    logger.debug(f"Cache hit for POST {url}")
                    return cached
            except Exception as e:
                logger.warning(f"Cache read error: {e}")
        
        kwargs = {}
        if data:
            kwargs['data'] = data
        if json_data:
            kwargs['json'] = json_data
        if headers:
            kwargs['headers'] = headers
        
        result = await self._request_with_retry('POST', url, **kwargs)
        
        # Cache if requested
        if use_cache and self._cache is not None and cache_key and result:
            try:
                await self._cache.set(cache_key, result, ttl=cache_ttl)
            except Exception as e:
                logger.warning(f"Cache write error: {e}")
        
        return result
    
    async def _request_with_retry(
        self,
        method: str,
        url: str,
        **kwargs
    ) -> Dict[str, Any]:
        """Execute request with exponential backoff retry logic.
        
        Args:
            method: HTTP method
            url: Request URL
            **kwargs: Additional request arguments
            
        Returns:
            Response data as dictionary
            
        Raises:
            CircuitBreakerOpenError: If circuit breaker is open
            aiohttp.ClientError: After all retries exhausted
        """
        # Check circuit breaker
        if self._circuit_breaker is not None:
            if not await self._circuit_breaker.can_execute():
                raise CircuitBreakerOpenError(
                    f"Circuit breaker is open for {url}"
                )
        
        last_exception: Optional[Exception] = None
        
        for attempt in range(self._max_retries):
            try:
                session = await self._get_session()
                async with session.request(method, url, **kwargs) as response:
                    # Handle non-2xx responses
                    if response.status >= 500:
                        raise aiohttp.ClientResponseError(
                            request_info=response.request_info,
                            history=response.history,
                            status=response.status,
                            message=f"Server error: {response.status}"
                        )
                    
                    if response.status >= 400:
                        raise aiohttp.ClientResponseError(
                            request_info=response.request_info,
                            history=response.history,
                            status=response.status,
                            message=f"Client error: {response.status}"
                        )
                    
                    # Parse response
                    try:
                        result = await response.json()
                    except (json.JSONDecodeError, aiohttp.ContentTypeError) as e:
                        text = await response.text()
                        logger.warning(f"Non-JSON response from {url}: {text[:200]}")
                        result = {'raw': text}
                    
                    # Record success
                    if self._circuit_breaker is not None:
                        await self._circuit_breaker.record_success()
                    
                    return result
                    
            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                last_exception = e
                logger.warning(
                    f"Request failed (attempt {attempt + 1}/{self._max_retries}): {e}"
                )
                
                # Record failure
                if self._circuit_breaker is not None:
                    await self._circuit_breaker.record_failure()
                
                # Don't retry on 4xx client errors
                if isinstance(e, aiohttp.ClientResponseError) and 400 <= e.status < 500:
                    raise
                
                # Calculate backoff
                if attempt < self._max_retries - 1:
                    backoff = min(
                        self._base_backoff * (2 ** attempt),
                        self._max_backoff
                    )
                    logger.debug(f"Retrying in {backoff}s")
                    await asyncio.sleep(backoff)
        
        # All retries exhausted
        if last_exception:
            raise last_exception
        raise aiohttp.ClientError(f"All retries exhausted for {url}")
    
    def _get_cache_key(
        self,
        method: str,
        url: str,
        params: Optional[Dict[str, Any]] = None
    ) -> str:
        """Generate deterministic cache key.
        
        Args:
            method: HTTP method
            url: Request URL
            params: Request parameters or body
            
        Returns:
            MD5 hash-based cache key
        """
        key_parts = [method.upper(), url]
        
        if params:
            # Sort dict for deterministic serialization
            sorted_params = json.dumps(params, sort_keys=True, default=str)
            key_parts.append(sorted_params)
        
        key_string = '|'.join(key_parts)
        return hashlib.md5(key_string.encode()).hexdigest()
    
    async def close(self) -> None:
        """Cleanup session resources."""
        if self._session and not self._session.closed:
            await self._session.close()
            self._session = None
    
    async def __aenter__(self) -> 'OptimizedHTTPClient':
        return self
    
    async def __aexit__(self, *args) -> None:
        await self.close()
