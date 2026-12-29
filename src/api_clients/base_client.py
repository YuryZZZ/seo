"""
Base API Client for SEO/GEO Framework.

Provides foundational HTTP client functionality with:
- Rate limiting
- Retry logic with exponential backoff
- Response caching
- Error handling
- Request/response logging
"""

import logging
import time
import hashlib
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, Any, Optional, Callable, TypeVar, Generic
from functools import wraps
import requests
from requests.adapters import HTTPAdapter
from urllib.parse import urlencode

logger = logging.getLogger(__name__)
T = TypeVar('T')


@dataclass
class APIResponse(Generic[T]):
    """Standardized API response wrapper."""
    success: bool
    data: Optional[T]
    error: Optional[str]
    status_code: int
    retry_after: Optional[int] = None
    cached: bool = False
    request_id: Optional[str] = None


@dataclass
class APIError(Exception):
    """Base API error."""
    message: str
    status_code: int = 0
    response_body: Optional[Dict] = None
    
    def __str__(self):
        return f"APIError({self.status_code}): {self.message}"


@dataclass
class RateLimitError(APIError):
    """Rate limit exceeded error."""
    retry_after: int = 60
    
    def __str__(self):
        return f"RateLimitError: Retry after {self.retry_after}s"


def retry_with_backoff(max_retries: int = 3, base_delay: float = 1.0):
    """Decorator for retry logic with exponential backoff."""
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except RateLimitError as e:
                    if attempt < max_retries - 1:
                        delay = e.retry_after * (2 ** attempt)
                        logger.warning(f"Rate limited, retrying in {delay}s (attempt {attempt + 1}/{max_retries})")
                        time.sleep(delay)
                    else:
                        raise
                except APIError as e:
                    if attempt < max_retries - 1 and e.status_code >= 500:
                        delay = base_delay * (2 ** attempt)
                        logger.warning(f"Server error {e.status_code}, retrying in {delay}s (attempt {attempt + 1}/{max_retries})")
                        time.sleep(delay)
                    else:
                        raise
            return None
        return wrapper
    return decorator


class BaseAPIClient(ABC):
    """
    Base class for all API clients.
    
    Features:
    - Configurable timeout and retry policies
    - Request/response caching
    - Rate limit handling
    - Comprehensive logging
    """
    
    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: int = 30,
        max_retries: int = 3,
        rate_limit_per_minute: Optional[int] = None,
        cache_enabled: bool = True
    ):
        self.api_key = api_key
        self.base_url = base_url.rstrip('/') if base_url else None
        self.timeout = timeout
        self.max_retries = max_retries
        self.rate_limit_per_minute = rate_limit_per_minute
        self.cache_enabled = cache_enabled
        
        # Rate limiting tracking
        self._request_times: list = []
        self._session = requests.Session()
        self._session.headers.update({
            'User-Agent': 'SEO-GEO-Framework/1.0',
            'Accept': 'application/json'
        })
        
        # Simple in-memory cache
        self._cache: Dict[str, Any] = {}
        
        logger.info(f"Initialized {self.__class__.__name__} (cache={'enabled' if cache_enabled else 'disabled'})")
    
    def _check_rate_limit(self):
        """Check and enforce rate limits."""
        if not self.rate_limit_per_minute:
            return
        
        now = time.time()
        # Remove requests older than 60 seconds
        self._request_times = [t for t in self._request_times if now - t < 60]
        
        if len(self._request_times) >= self.rate_limit_per_minute:
            sleep_time = 60 - (now - self._request_times[0])
            if sleep_time > 0:
                logger.warning(f"Rate limit approaching, sleeping {sleep_time:.1f}s")
                time.sleep(sleep_time)
        
        self._request_times.append(now)
    
    def _get_cache_key(self, method: str, endpoint: str, params: Optional[Dict] = None) -> str:
        """Generate cache key for request."""
        key_data = f"{method}:{endpoint}:{json.dumps(params, sort_keys=True) if params else ''}"
        return hashlib.md5(key_data.encode()).hexdigest()
    
    def _get_cached(self, cache_key: str) -> Optional[Any]:
        """Retrieve cached response."""
        if not self.cache_enabled:
            return None
        return self._cache.get(cache_key)
    
    def _set_cached(self, cache_key: str, data: Any, ttl: int = 3600):
        """Cache response data."""
        if self.cache_enabled:
            self._cache[cache_key] = {
                'data': data,
                'timestamp': time.time(),
                'ttl': ttl
            }
    
    def _make_request(
        self,
        method: str,
        endpoint: str,
        params: Optional[Dict] = None,
        data: Optional[Dict] = None,
        headers: Optional[Dict] = None,
        use_cache: bool = True,
        cache_ttl: int = 3600
    ) -> APIResponse[Dict]:
        """
        Make HTTP request with retries and caching.
        
        Args:
            method: HTTP method (GET, POST, etc.)
            endpoint: API endpoint (relative to base_url)
            params: Query parameters
            data: Request body
            headers: Additional headers
            use_cache: Whether to use cache for GET requests
            cache_ttl: Cache time-to-live in seconds
            
        Returns:
            APIResponse with standardized format
        """
        if not self.base_url:
            raise APIError("Base URL not configured", 0)
        
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        cache_key = self._get_cache_key(method, endpoint, params)
        
        # Check cache for GET requests
        if method.upper() == 'GET' and use_cache:
            cached = self._get_cached(cache_key)
            if cached:
                logger.debug(f"Cache hit for {url}")
                return APIResponse(
                    success=True,
                    data=cached['data'],
                    error=None,
                    status_code=200,
                    cached=True
                )
        
        # Rate limiting
        self._check_rate_limit()
        
        # Merge headers
        request_headers = {**self._session.headers}
        if headers:
            request_headers.update(headers)
        if self.api_key:
            request_headers = self._add_auth_header(request_headers)
        
        logger.debug(f"Request: {method} {url}")
        
        try:
            response = self._session.request(
                method=method,
                url=url,
                params=params,
                json=data,
                headers=request_headers,
                timeout=self.timeout
            )
            
            # Handle rate limiting
            if response.status_code == 429:
                retry_after = int(response.headers.get('Retry-After', 60))
                raise RateLimitError("Rate limit exceeded", 429, None, retry_after)
            
            # Parse response
            try:
                response_data = response.json()
            except ValueError:
                response_data = {'text': response.text}
            
            # Check for HTTP errors
            if not response.ok:
                error_msg = response_data.get('error', {}).get('message', response.text)
                raise APIError(error_msg, response.status_code, response_data)
            
            # Cache successful GET requests
            if method.upper() == 'GET' and use_cache:
                self._set_cached(cache_key, response_data, cache_ttl)
            
            request_id = response.headers.get('X-Request-ID')
            
            return APIResponse(
                success=True,
                data=response_data,
                error=None,
                status_code=response.status_code,
                cached=False,
                request_id=request_id
            )
            
        except requests.exceptions.Timeout:
            raise APIError(f"Request timeout after {self.timeout}s", 408)
        except requests.exceptions.ConnectionError:
            raise APIError("Connection error", 503)
        except RateLimitError:
            raise
        except APIError:
            raise
        except Exception as e:
            logger.exception(f"Unexpected error in request: {e}")
            raise APIError(f"Unexpected error: {str(e)}", 500)
    
    @abstractmethod
    def _add_auth_header(self, headers: Dict[str, str]) -> Dict[str, str]:
        """Add authentication headers. Implement in subclass."""
        pass
    
    def get(self, endpoint: str, params: Optional[Dict] = None, **kwargs) -> APIResponse[Dict]:
        """Make GET request."""
        return self._make_request('GET', endpoint, params=params, **kwargs)
    
    def post(self, endpoint: str, data: Optional[Dict] = None, **kwargs) -> APIResponse[Dict]:
        """Make POST request."""
        return self._make_request('POST', endpoint, data=data, **kwargs)
    
    def put(self, endpoint: str, data: Optional[Dict] = None, **kwargs) -> APIResponse[Dict]:
        """Make PUT request."""
        return self._make_request('PUT', endpoint, data=data, **kwargs)
    
    def delete(self, endpoint: str, **kwargs) -> APIResponse[Dict]:
        """Make DELETE request."""
        return self._make_request('DELETE', endpoint, **kwargs)
    
    def clear_cache(self):
        """Clear request cache."""
        self._cache.clear()
        logger.info("Cache cleared")
    
    def close(self):
        """Close HTTP session."""
        self._session.close()
        logger.info(f"Closed {self.__class__.__name__}")
