"""
Test suite for Performance Monitoring Decorators.
"""

import time
import pytest
from unittest.mock import Mock, patch
import logging

from src.monitoring.performance_decorators import (
    track_performance,
    time_execution,
    with_retry,
    rate_limit,
    cache_results,
    validate_input,
    log_execution,
    monitor_performance,
    performance_monitor,
    PerformanceMonitor,
    PerformanceMetrics,
    MetricType,
)

# Configure test logging
logging.basicConfig(level=logging.DEBUG)


class TestPerformanceDecorators:
    """Test cases for performance monitoring decorators."""

    def setup_method(self):
        """Reset performance monitor before each test."""
        performance_monitor.reset_metrics()

    def test_track_performance_success(self):
        """Test track_performance decorator with successful execution."""

        @track_performance
        def test_function(x, y):
            return x + y

        # Execute function
        result = test_function(2, 3)

        assert result == 5

        # Check metrics
        metrics = performance_monitor.get_metrics("test_function")
        assert metrics.call_count == 1
        assert metrics.success_count == 1
        assert metrics.failure_count == 0
        assert len(metrics.execution_times) == 1
        assert metrics.execution_times[0] > 0

    def test_track_performance_failure(self):
        """Test track_performance decorator with failed execution."""

        @track_performance
        def test_function():
            raise ValueError("Test error")

        # Execute function and expect exception
        with pytest.raises(ValueError, match="Test error"):
            test_function()

        # Check metrics
        metrics = performance_monitor.get_metrics("test_function")
        assert metrics.call_count == 1
        assert metrics.success_count == 0
        assert metrics.failure_count == 1
        assert len(metrics.execution_times) == 1

    def test_time_execution_fast(self):
        """Test time_execution decorator with fast execution."""

        @time_execution(threshold=0.1)
        def fast_function():
            return "fast"

        result = fast_function()
        assert result == "fast"

    def test_time_execution_slow(self, caplog):
        """Test time_execution decorator with slow execution."""
        caplog.set_level(logging.WARNING)

        @time_execution(threshold=0.001)
        def slow_function():
            time.sleep(0.01)
            return "slow"

        result = slow_function()
        assert result == "slow"

        # Check that warning was logged
        assert any("Slow execution" in record.message for record in caplog.records)

    def test_with_retry_success_first_try(self):
        """Test with_retry decorator with successful first attempt."""

        mock_func = Mock(return_value="success")

        @with_retry(max_retries=3)
        def test_function():
            return mock_func()

        result = test_function()

        assert result == "success"
        assert mock_func.call_count == 1

    def test_with_retry_success_after_retry(self):
        """Test with_retry decorator with success after retries."""

        mock_func = Mock(
            side_effect=[ValueError("First fail"), ValueError("Second fail"), "success"]
        )

        @with_retry(max_retries=3, retry_delay=0.001)
        def test_function():
            return mock_func()

        result = test_function()

        assert result == "success"
        assert mock_func.call_count == 3

    def test_with_retry_all_failures(self):
        """Test with_retry decorator with all attempts failing."""

        mock_func = Mock(side_effect=ValueError("Always fails"))

        @with_retry(max_retries=2, retry_delay=0.001)
        def test_function():
            return mock_func()

        with pytest.raises(ValueError, match="Always fails"):
            test_function()

        assert mock_func.call_count == 3  # Initial + 2 retries

    def test_rate_limit(self):
        """Test rate_limit decorator."""

        @rate_limit(calls_per_second=10)  # 100ms minimum interval
        def test_function():
            return time.time()

        # Call function twice quickly
        start = time.time()
        result1 = test_function()
        result2 = test_function()
        end = time.time()

        # Ensure at least 100ms between calls
        time_between = result2 - result1
        assert time_between >= 0.09  # Slight tolerance

    def test_validate_input(self):
        """Test validate_input decorator."""

        def is_positive(x):
            return x > 0

        @validate_input(is_positive)
        def test_function(x):
            return x * 2

        # Valid input
        result = test_function(5)
        assert result == 10

        # Invalid input
        with pytest.raises(ValueError, match="Input validation failed"):
            test_function(-5)

    def test_log_execution(self, caplog):
        """Test log_execution decorator."""
        caplog.set_level(logging.DEBUG)

        @log_execution(log_args=True, log_result=True)
        def test_function(a, b):
            return a + b

        result = test_function(2, 3)
        assert result == 5

        # Check logs
        log_messages = [record.message for record in caplog.records]
        assert any("test_function called" in msg for msg in log_messages)
        assert any("test_function returned" in msg for msg in log_messages)

    def test_monitor_performance_comprehensive(self):
        """Test monitor_performance decorator with multiple features."""

        @monitor_performance(
            track=True,
            time_threshold=0.1,
            retry_on_failure=True,
            max_retries=1,
            cache_results_flag=False,
        )
        def test_function(x):
            return x * 2

        # First call
        result = test_function(5)
        assert result == 10

        # Check metrics
        metrics = performance_monitor.get_metrics("test_function")
        assert metrics.call_count == 1
        assert metrics.success_count == 1

    def test_performance_metrics_properties(self):
        """Test PerformanceMetrics properties."""
        metrics = PerformanceMetrics()

        # Test empty metrics
        assert metrics.avg_execution_time == 0.0
        assert metrics.success_rate == 100.0  # No failures = 100% success
        assert metrics.cache_hit_rate == 0.0

        # Add some data
        metrics.execution_times = [0.1, 0.2, 0.3]
        metrics.call_count = 3
        metrics.success_count = 2
        metrics.failure_count = 1
        metrics.cache_hits = 4
        metrics.cache_misses = 6

        # Test calculations (allow for floating-point precision)
        assert abs(metrics.avg_execution_time - 0.2) < 0.0001
        assert abs(metrics.success_rate - (2 / 3 * 100)) < 0.0001
        assert abs(metrics.cache_hit_rate - (4 / 10 * 100)) < 0.0001

    def test_performance_monitor_singleton(self):
        """Test PerformanceMonitor singleton pattern."""
        monitor1 = PerformanceMonitor()
        monitor2 = PerformanceMonitor()

        assert monitor1 is monitor2

        # Test metrics isolation
        monitor1.update_metrics("func1", MetricType.CALL_COUNT)
        monitor2.update_metrics("func2", MetricType.CALL_COUNT)

        assert "func1" in monitor1.get_all_metrics()
        assert "func2" in monitor2.get_all_metrics()

    def test_metric_type_enum(self):
        """Test MetricType enum values."""
        assert MetricType.EXECUTION_TIME.value == "execution_time"
        assert MetricType.CALL_COUNT.value == "call_count"
        assert MetricType.SUCCESS_COUNT.value == "success_count"
        assert MetricType.FAILURE_COUNT.value == "failure_count"
        assert MetricType.CACHE_HIT.value == "cache_hit"
        assert MetricType.CACHE_MISS.value == "cache_miss"
        assert MetricType.RATE_LIMITED.value == "rate_limited"


class TestCacheResultsDecorator:
    """Test cases for cache_results decorator."""

    def setup_method(self):
        """Reset cache before each test."""
        # Clear any existing cache
        try:
            from src.utils.cache_manager import CacheManager

            cache = CacheManager()
            # Simple reset - in production would have proper reset method
        except ImportError:
            pass
        
        # Reset performance metrics
        from src.monitoring.performance_decorators import performance_monitor
        performance_monitor.reset_metrics()

    @patch("src.utils.cache_manager.CacheManager")
    def test_cache_results_hit(self, mock_cache_manager):
        """Test cache_results decorator with cache hit."""
        mock_cache = Mock()
        mock_cache.get.return_value = "cached_result"
        mock_cache_manager.return_value = mock_cache

        call_count = 0

        @cache_results(cache_key_prefix="test", ttl=60)
        def test_function(x):
            nonlocal call_count
            call_count += 1
            return x * 2

        # First call - should be cached
        result1 = test_function(5)
        assert result1 == "cached_result"  # From cache
        assert call_count == 0

        # Verify cache was checked
        mock_cache.get.assert_called_once()

        # Check metrics
        metrics = performance_monitor.get_metrics("test_function")
        assert metrics.cache_hits == 1
        assert metrics.cache_misses == 0

    @patch("src.utils.cache_manager.CacheManager")
    def test_cache_results_miss(self, mock_cache_manager):
        """Test cache_results decorator with cache miss."""
        mock_cache = Mock()
        mock_cache.get.return_value = None
        mock_cache.set.return_value = None
        mock_cache_manager.return_value = mock_cache

        call_count = 0

        @cache_results(cache_key_prefix="test", ttl=60)
        def test_function(x):
            nonlocal call_count
            call_count += 1
            return x * 2

        # First call - cache miss, should execute function
        result = test_function(5)
        assert result == 10
        assert call_count == 1

        # Verify cache operations
        mock_cache.get.assert_called_once()
        mock_cache.set.assert_called_once()

        # Check metrics
        metrics = performance_monitor.get_metrics("test_function")
        assert metrics.cache_hits == 0
        assert metrics.cache_misses == 1


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
