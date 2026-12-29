"""
SEO/GEO Framework - Performance Monitoring Decorators

Provides decorators for monitoring function performance, tracking metrics,
logging execution, and managing resources efficiently.

Features:
- Execution timing
- Call counting and statistics
- Success/failure tracking
- Rate limiting
- Automatic logging
- Error tracking and recovery
- Integration with metrics collector
"""

import time
import functools
import logging
from typing import Any, Callable, Dict, Optional, Tuple
from dataclasses import dataclass, field
from collections import defaultdict
import threading
from enum import Enum

logger = logging.getLogger(__name__)


class MetricType(Enum):
    """Types of metrics tracked by decorators."""

    EXECUTION_TIME = "execution_time"
    CALL_COUNT = "call_count"
    SUCCESS_COUNT = "success_count"
    FAILURE_COUNT = "failure_count"
    CACHE_HIT = "cache_hit"
    CACHE_MISS = "cache_miss"
    RATE_LIMITED = "rate_limited"


@dataclass
class PerformanceMetrics:
    """Container for performance metrics."""

    execution_times: list[float] = field(default_factory=list)
    call_count: int = 0
    success_count: int = 0
    failure_count: int = 0
    cache_hits: int = 0
    cache_misses: int = 0
    rate_limited_count: int = 0

    @property
    def avg_execution_time(self) -> float:
        """Calculate average execution time."""
        if not self.execution_times:
            return 0.0
        return sum(self.execution_times) / len(self.execution_times)

    @property
    def success_rate(self) -> float:
        """Calculate success rate as percentage."""
        total = self.success_count + self.failure_count
        if total == 0:
            return 100.0
        return (self.success_count / total) * 100

    @property
    def cache_hit_rate(self) -> float:
        """Calculate cache hit rate as percentage."""
        total = self.cache_hits + self.cache_misses
        if total == 0:
            return 0.0
        return (self.cache_hits / total) * 100


class PerformanceMonitor:
    """Central performance monitoring registry."""

    _instance = None
    _lock = threading.RLock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._metrics: Dict[str, PerformanceMetrics] = defaultdict(
                    PerformanceMetrics
                )
                cls._instance._locks: Dict[str, threading.RLock] = defaultdict(
                    threading.RLock
                )
            return cls._instance

    def get_metrics(self, func_name: str) -> PerformanceMetrics:
        """Get metrics for a specific function."""
        with self._locks[func_name]:
            return self._metrics[func_name]

    def update_metrics(
        self, func_name: str, metric_type: MetricType, value: Any = None
    ):
        """Update metrics for a specific function."""
        with self._locks[func_name]:
            metrics = self._metrics[func_name]

            if metric_type == MetricType.EXECUTION_TIME and value is not None:
                metrics.execution_times.append(value)
            elif metric_type == MetricType.CALL_COUNT:
                metrics.call_count += 1
            elif metric_type == MetricType.SUCCESS_COUNT:
                metrics.success_count += 1
            elif metric_type == MetricType.FAILURE_COUNT:
                metrics.failure_count += 1
            elif metric_type == MetricType.CACHE_HIT:
                metrics.cache_hits += 1
            elif metric_type == MetricType.CACHE_MISS:
                metrics.cache_misses += 1
            elif metric_type == MetricType.RATE_LIMITED:
                metrics.rate_limited_count += 1

    def get_all_metrics(self) -> Dict[str, PerformanceMetrics]:
        """Get all tracked metrics."""
        with self._lock:
            return dict(self._metrics)

    def reset_metrics(self, func_name: Optional[str] = None):
        """Reset metrics for a specific function or all functions."""
        with self._lock:
            if func_name:
                if func_name in self._metrics:
                    self._metrics[func_name] = PerformanceMetrics()
            else:
                self._metrics.clear()


# Global performance monitor instance
performance_monitor = PerformanceMonitor()


def track_performance(
    func: Optional[Callable] = None,
    *,
    log_level: int = logging.INFO,
    track_metrics: bool = True,
) -> Callable:
    """
    Decorator to track function execution time and performance metrics.

    Args:
        func: Function to decorate
        log_level: Logging level for execution messages
        track_metrics: Whether to track metrics in the performance monitor

    Returns:
        Decorated function
    """

    def decorator(f: Callable) -> Callable:
        @functools.wraps(f)
        def wrapper(*args, **kwargs) -> Any:
            func_name = f.__name__
            start_time = time.perf_counter()

            if track_metrics:
                performance_monitor.update_metrics(func_name, MetricType.CALL_COUNT)

            logger.log(log_level, f"Starting execution of {func_name}")

            try:
                result = f(*args, **kwargs)
                execution_time = time.perf_counter() - start_time

                if track_metrics:
                    performance_monitor.update_metrics(
                        func_name, MetricType.EXECUTION_TIME, execution_time
                    )
                    performance_monitor.update_metrics(
                        func_name, MetricType.SUCCESS_COUNT
                    )

                logger.log(
                    log_level,
                    f"Completed {func_name} in {execution_time:.4f}s (success)",
                )
                return result

            except Exception as e:
                execution_time = time.perf_counter() - start_time

                if track_metrics:
                    performance_monitor.update_metrics(
                        func_name, MetricType.EXECUTION_TIME, execution_time
                    )
                    performance_monitor.update_metrics(
                        func_name, MetricType.FAILURE_COUNT
                    )

                logger.error(f"Failed {func_name} in {execution_time:.4f}s: {e}")
                raise

        return wrapper

    if func is None:
        return decorator
    return decorator(func)


def time_execution(threshold: float = 1.0, log_slow: bool = True) -> Callable:
    """
    Decorator to measure execution time and log slow operations.

    Args:
        threshold: Time threshold in seconds for considering operation slow
        log_slow: Whether to log warnings for slow operations

    Returns:
        Decorated function
    """

    def decorator(f: Callable) -> Callable:
        @functools.wraps(f)
        def wrapper(*args, **kwargs) -> Any:
            start_time = time.perf_counter()
            result = f(*args, **kwargs)
            execution_time = time.perf_counter() - start_time

            if execution_time > threshold and log_slow:
                logger.warning(
                    f"Slow execution: {f.__name__} took {execution_time:.2f}s "
                    f"(threshold: {threshold}s)"
                )

            return result

        return wrapper

    return decorator


def with_retry(
    max_retries: int = 3,
    retry_delay: float = 1.0,
    exponential_backoff: bool = True,
    retry_on: Tuple[Exception, ...] = (Exception,),
) -> Callable:
    """
    Decorator to retry failed operations with configurable backoff.

    Args:
        max_retries: Maximum number of retry attempts
        retry_delay: Base delay between retries in seconds
        exponential_backoff: Whether to use exponential backoff
        retry_on: Tuple of exception types to retry on

    Returns:
        Decorated function
    """

    def decorator(f: Callable) -> Callable:
        @functools.wraps(f)
        def wrapper(*args, **kwargs) -> Any:
            last_exception = None

            for attempt in range(max_retries + 1):
                try:
                    if attempt > 0:
                        delay = retry_delay * (
                            2 ** (attempt - 1) if exponential_backoff else 1
                        )
                        logger.info(
                            f"Retry attempt {attempt}/{max_retries} for {f.__name__} "
                            f"after {delay:.1f}s delay"
                        )
                        time.sleep(delay)

                    return f(*args, **kwargs)

                except retry_on as e:
                    last_exception = e
                    logger.warning(
                        f"Attempt {attempt + 1}/{max_retries + 1} failed for {f.__name__}: {e}"
                    )

                    if attempt == max_retries:
                        break

            logger.error(f"All {max_retries + 1} attempts failed for {f.__name__}")
            raise last_exception

        return wrapper

    return decorator


def rate_limit(calls_per_second: float = 1.0) -> Callable:
    """
    Decorator to rate limit function calls.

    Args:
        calls_per_second: Maximum number of calls per second

    Returns:
        Decorated function
    """
    min_interval = 1.0 / calls_per_second
    last_call_time = 0
    lock = threading.Lock()

    def decorator(f: Callable) -> Callable:
        @functools.wraps(f)
        def wrapper(*args, **kwargs) -> Any:
            nonlocal last_call_time

            with lock:
                current_time = time.time()
                time_since_last_call = current_time - last_call_time

                if time_since_last_call < min_interval:
                    sleep_time = min_interval - time_since_last_call
                    logger.debug(
                        f"Rate limiting {f.__name__}: sleeping for {sleep_time:.2f}s"
                    )
                    time.sleep(sleep_time)
                    performance_monitor.update_metrics(
                        f.__name__, MetricType.RATE_LIMITED
                    )

                last_call_time = time.time()

            return f(*args, **kwargs)

        return wrapper

    return decorator


def cache_results(cache_key_prefix: str = "", ttl: int = 3600) -> Callable:
    """
    Decorator to cache function results.
    Requires CacheManager to be available in the module.

    Args:
        cache_key_prefix: Prefix for cache keys
        ttl: Time to live in seconds

    Returns:
        Decorated function
    """

    def decorator(f: Callable) -> Callable:
        @functools.wraps(f)
        def wrapper(*args, **kwargs) -> Any:
            # Try to import CacheManager
            try:
                from ..utils.cache_manager import CacheManager
            except ImportError:
                logger.warning("CacheManager not available, skipping caching")
                return f(*args, **kwargs)

            # Generate cache key
            import hashlib
            import json

            key_data = json.dumps(
                {"func": f.__name__, "args": args, "kwargs": kwargs},
                sort_keys=True,
                default=str,
            )

            cache_key = (
                f"{cache_key_prefix}_{hashlib.md5(key_data.encode()).hexdigest()}"
            )

            # Try to get from cache
            cache = CacheManager()
            cached_result = cache.get(cache_key)

            if cached_result is not None:
                logger.debug(f"Cache hit for {f.__name__}")
                performance_monitor.update_metrics(f.__name__, MetricType.CACHE_HIT)
                return cached_result

            # Cache miss, execute function
            logger.debug(f"Cache miss for {f.__name__}")
            performance_monitor.update_metrics(f.__name__, MetricType.CACHE_MISS)
            result = f(*args, **kwargs)

            # Store in cache
            cache.set(cache_key, result, ttl=ttl)

            return result

        return wrapper

    return decorator


def validate_input(validator_func: Callable) -> Callable:
    """
    Decorator to validate function input before execution.

    Args:
        validator_func: Function that validates input and returns boolean

    Returns:
        Decorated function
    """

    def decorator(f: Callable) -> Callable:
        @functools.wraps(f)
        def wrapper(*args, **kwargs) -> Any:
            if not validator_func(*args, **kwargs):
                raise ValueError(f"Input validation failed for {f.__name__}")
            return f(*args, **kwargs)

        return wrapper

    return decorator


def log_execution(log_args: bool = False, log_result: bool = False) -> Callable:
    """
    Decorator to log function execution details.

    Args:
        log_args: Whether to log function arguments
        log_result: Whether to log function result

    Returns:
        Decorated function
    """

    def decorator(f: Callable) -> Callable:
        @functools.wraps(f)
        def wrapper(*args, **kwargs) -> Any:
            func_name = f.__name__

            if log_args:
                logger.debug(f"{func_name} called with args: {args}, kwargs: {kwargs}")
            else:
                logger.debug(f"{func_name} called")

            result = f(*args, **kwargs)

            if log_result:
                logger.debug(f"{func_name} returned: {result}")

            return result

        return wrapper

    return decorator


# Convenience decorator combining multiple monitoring features
def monitor_performance(
    track: bool = True,
    time_threshold: float = 1.0,
    retry_on_failure: bool = False,
    max_retries: int = 3,
    cache_results_flag: bool = False,
    cache_ttl: int = 3600,
) -> Callable:
    """
    Comprehensive performance monitoring decorator combining multiple features.

    Args:
        track: Track execution metrics
        time_threshold: Threshold for slow operation warnings
        retry_on_failure: Enable retry on failure
        max_retries: Maximum retry attempts if retry_on_failure is True
        cache_results_flag: Enable result caching
        cache_ttl: Cache TTL in seconds if caching is enabled

    Returns:
        Decorated function
    """

    def decorator(f: Callable) -> Callable:
        # Apply decorators in order
        wrapped = f

        if track:
            wrapped = track_performance(wrapped)

        wrapped = time_execution(threshold=time_threshold)(wrapped)

        if retry_on_failure:
            wrapped = with_retry(max_retries=max_retries)(wrapped)

        if cache_results_flag:
            wrapped = cache_results(cache_key_prefix=f.__name__, ttl=cache_ttl)(wrapped)

        return wrapped

    return decorator
