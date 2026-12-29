"""Base API client with retry, timeout, rate limiting, and circuit breaker."""
import time
import logging
import random
import json
from typing import Optional, Any, Dict
from dataclasses import dataclass, field
from enum import Enum

try:
    import urllib.request
    import urllib.error
except ImportError:
    pass

logger = logging.getLogger(__name__)


class CircuitState(Enum):
    CLOSED = 'closed'
    OPEN = 'open'
    HALF_OPEN = 'half_open'


@dataclass
class CircuitBreaker:
    failure_threshold: int = 5
    recovery_timeout: float = 60.0
    state: CircuitState = field(default_factory=lambda: CircuitState.CLOSED)
    failure_count: int = 0
    last_failure_time: float = 0.0

    def record_success(self):
        self.failure_count = 0
        self.state = CircuitState.CLOSED

    def record_failure(self):
        self.failure_count += 1
        self.last_failure_time = time.time()
        if self.failure_count >= self.failure_threshold:
            self.state = CircuitState.OPEN
            logger.warning(f"Circuit breaker OPEN after {self.failure_count} failures")

    def allow_request(self) -> bool:
        if self.state == CircuitState.CLOSED:
            return True
        if self.state == CircuitState.OPEN:
            if time.time() - self.last_failure_time >= self.recovery_timeout:
                self.state = CircuitState.HALF_OPEN
                logger.info("Circuit breaker HALF_OPEN, testing recovery")
                return True
            return False
        return True  # HALF_OPEN


@dataclass
class RetryConfig:
    max_retries: int = 3
    base_delay: float = 1.0
    max_delay: float = 30.0
    exponential_base: float = 2.0
    jitter: bool = True


class APIError(Exception):
    def __init__(self, message: str, status_code: int = None, response: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.response = response


class BaseAPIClient:
    """Base class for all external API clients with resilience patterns."""

    def __init__(self, api_key: str, base_url: str, timeout: float = 30.0,
                 rate_limit_per_minute: int = 60, retry_config: Optional[RetryConfig] = None):
        self.api_key = api_key
        self.base_url = base_url.rstrip('/')
        self.timeout = timeout
        self.rate_limit = rate_limit_per_minute
        self.retry_config = retry_config or RetryConfig()
        self.circuit_breaker = CircuitBreaker()
        self._last_request_time = 0.0
        self._min_interval = 60.0 / max(rate_limit_per_minute, 1)

    def _enforce_rate_limit(self):
        elapsed = time.time() - self._last_request_time
        if elapsed < self._min_interval:
            sleep_time = self._min_interval - elapsed
            logger.debug(f"Rate limit: sleeping {sleep_time:.2f}s")
            time.sleep(sleep_time)
        self._last_request_time = time.time()

    def _calculate_backoff(self, attempt: int) -> float:
        delay = min(
            self.retry_config.base_delay * (self.retry_config.exponential_base ** attempt),
            self.retry_config.max_delay
        )
        if self.retry_config.jitter:
            delay *= (0.5 + random.random() * 0.5)
        return delay

    def _make_request(self, method: str, endpoint: str, **kwargs) -> Any:
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        headers = kwargs.pop('headers', {})
        headers['Authorization'] = f'Bearer {self.api_key}'
        data = kwargs.pop('data', None)
        if data and isinstance(data, dict):
            data = json.dumps(data).encode()
            headers['Content-Type'] = 'application/json'

        last_error = None
        for attempt in range(self.retry_config.max_retries + 1):
            if not self.circuit_breaker.allow_request():
                raise APIError("Circuit breaker is OPEN", status_code=503)

            self._enforce_rate_limit()

            try:
                req = urllib.request.Request(url, data=data, headers=headers, method=method)
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    body = json.loads(resp.read().decode())
                    self.circuit_breaker.record_success()
                    return body

            except urllib.error.HTTPError as e:
                if e.code == 401 or e.code == 403:
                    raise APIError(f"Auth error: {e.code}", status_code=e.code)
                if e.code == 429:
                    if attempt < self.retry_config.max_retries:
                        delay = self._calculate_backoff(attempt)
                        logger.warning(f"Rate limited, retrying in {delay:.1f}s")
                        time.sleep(delay)
                        continue
                if e.code >= 500:
                    self.circuit_breaker.record_failure()
                    if attempt < self.retry_config.max_retries:
                        delay = self._calculate_backoff(attempt)
                        time.sleep(delay)
                        continue
                raise APIError(f"HTTP {e.code}: {e.reason}", status_code=e.code)

            except (urllib.error.URLError, OSError) as e:
                self.circuit_breaker.record_failure()
                last_error = e
                if attempt < self.retry_config.max_retries:
                    delay = self._calculate_backoff(attempt)
                    logger.warning(f"Network error, retrying in {delay:.1f}s: {e}")
                    time.sleep(delay)
                    continue

        raise APIError(f"Max retries exceeded: {last_error}", status_code=503)

    def get(self, endpoint: str, **kwargs) -> Any:
        return self._make_request('GET', endpoint, **kwargs)

    def post(self, endpoint: str, **kwargs) -> Any:
        return self._make_request('POST', endpoint, **kwargs)

    def put(self, endpoint: str, **kwargs) -> Any:
        return self._make_request('PUT', endpoint, **kwargs)

    def delete(self, endpoint: str, **kwargs) -> Any:
        return self._make_request('DELETE', endpoint, **kwargs)
