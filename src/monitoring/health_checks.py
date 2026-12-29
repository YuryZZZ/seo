"""
SEO/GEO Framework - Health Checks

Provides health check functionality for monitoring system status,
dependencies, and performance thresholds.
"""

import time
import threading
from typing import Dict, List, Any, Optional, Callable
from dataclasses import dataclass, field
from enum import Enum
import logging

logger = logging.getLogger(__name__)


class HealthStatus(Enum):
    """Health status enumeration."""

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"


@dataclass
class HealthCheckResult:
    """Result of a health check."""

    name: str
    status: HealthStatus
    message: str
    timestamp: float
    details: Dict[str, Any] = field(default_factory=dict)
    response_time: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "name": self.name,
            "status": self.status.value,
            "message": self.message,
            "timestamp": self.timestamp,
            "response_time": self.response_time,
            "details": self.details,
        }


class HealthCheck:
    """Base class for health checks."""

    def __init__(self, name: str):
        self.name = name

    async def check(self) -> HealthCheckResult:
        """
        Perform health check.

        Returns:
            HealthCheckResult with status and details
        """
        raise NotImplementedError("Subclasses must implement check()")


class FunctionPerformanceHealthCheck(HealthCheck):
    """Health check based on function performance metrics."""

    def __init__(
        self,
        name: str,
        func_name: str,
        max_avg_response_time: float = 5.0,
        min_success_rate: float = 95.0,
    ):
        super().__init__(name)
        self.func_name = func_name
        self.max_avg_response_time = max_avg_response_time
        self.min_success_rate = min_success_rate

    async def check(self) -> HealthCheckResult:
        """Check function performance metrics."""
        try:
            from .performance_decorators import performance_monitor

            start_time = time.time()
            metrics = performance_monitor.get_metrics(self.func_name)

            if metrics.call_count == 0:
                return HealthCheckResult(
                    name=self.name,
                    status=HealthStatus.UNKNOWN,
                    message=f"No calls recorded for {self.func_name}",
                    timestamp=time.time(),
                    response_time=time.time() - start_time,
                    details={"call_count": 0},
                )

            # Calculate metrics
            avg_time = metrics.avg_execution_time
            success_rate = metrics.success_rate

            # Determine status
            if (
                avg_time > self.max_avg_response_time
                and success_rate < self.min_success_rate
            ):
                status = HealthStatus.UNHEALTHY
                message = (
                    f"{self.func_name}: High response time ({avg_time:.2f}s) "
                    f"and low success rate ({success_rate:.1f}%)"
                )
            elif avg_time > self.max_avg_response_time:
                status = HealthStatus.DEGRADED
                message = f"{self.func_name}: High response time ({avg_time:.2f}s)"
            elif success_rate < self.min_success_rate:
                status = HealthStatus.DEGRADED
                message = f"{self.func_name}: Low success rate ({success_rate:.1f}%)"
            else:
                status = HealthStatus.HEALTHY
                message = f"{self.func_name}: Performance within limits"

            return HealthCheckResult(
                name=self.name,
                status=status,
                message=message,
                timestamp=time.time(),
                response_time=time.time() - start_time,
                details={
                    "function_name": self.func_name,
                    "call_count": metrics.call_count,
                    "avg_response_time": avg_time,
                    "success_rate": success_rate,
                    "max_allowed_response_time": self.max_avg_response_time,
                    "min_required_success_rate": self.min_success_rate,
                },
            )

        except Exception as e:
            return HealthCheckResult(
                name=self.name,
                status=HealthStatus.UNHEALTHY,
                message=f"Error checking {self.func_name}: {str(e)}",
                timestamp=time.time(),
                details={"error": str(e)},
            )


class DependencyHealthCheck(HealthCheck):
    """Health check for external dependencies."""

    def __init__(
        self, name: str, check_function: Callable[[], bool], timeout: float = 5.0
    ):
        super().__init__(name)
        self.check_function = check_function
        self.timeout = timeout

    async def check(self) -> HealthCheckResult:
        """Check dependency availability."""
        start_time = time.time()

        try:
            # Simple timeout implementation
            result = await self._execute_with_timeout()

            if result:
                return HealthCheckResult(
                    name=self.name,
                    status=HealthStatus.HEALTHY,
                    message=f"{self.name} is available",
                    timestamp=time.time(),
                    response_time=time.time() - start_time,
                )
            else:
                return HealthCheckResult(
                    name=self.name,
                    status=HealthStatus.UNHEALTHY,
                    message=f"{self.name} check failed",
                    timestamp=time.time(),
                    response_time=time.time() - start_time,
                )

        except Exception as e:
            return HealthCheckResult(
                name=self.name,
                status=HealthStatus.UNHEALTHY,
                message=f"{self.name} error: {str(e)}",
                timestamp=time.time(),
                response_time=time.time() - start_time,
                details={"error": str(e)},
            )

    async def _execute_with_timeout(self) -> bool:
        """Execute check function with timeout."""
        # Simple synchronous implementation - in real async context would use asyncio
        import threading

        result = [None]
        exception = [None]

        def worker():
            try:
                result[0] = self.check_function()
            except Exception as e:
                exception[0] = e

        thread = threading.Thread(target=worker)
        thread.start()
        thread.join(timeout=self.timeout)

        if thread.is_alive():
            raise TimeoutError(f"Health check timeout after {self.timeout}s")

        if exception[0]:
            raise exception[0]

        return result[0]


class MemoryHealthCheck(HealthCheck):
    """Health check for memory usage."""

    def __init__(self, name: str = "memory_usage", max_percentage: float = 90.0):
        super().__init__(name)
        self.max_percentage = max_percentage

    async def check(self) -> HealthCheckResult:
        """Check memory usage."""
        try:
            import psutil

            memory = psutil.virtual_memory()
            percentage_used = memory.percent

            if percentage_used > self.max_percentage:
                status = HealthStatus.UNHEALTHY
                message = f"High memory usage: {percentage_used:.1f}%"
            elif percentage_used > self.max_percentage * 0.8:  # 80% of max
                status = HealthStatus.DEGRADED
                message = f"Elevated memory usage: {percentage_used:.1f}%"
            else:
                status = HealthStatus.HEALTHY
                message = f"Memory usage normal: {percentage_used:.1f}%"

            return HealthCheckResult(
                name=self.name,
                status=status,
                message=message,
                timestamp=time.time(),
                details={
                    "total_memory_gb": memory.total / (1024**3),
                    "available_memory_gb": memory.available / (1024**3),
                    "used_memory_gb": memory.used / (1024**3),
                    "percentage_used": percentage_used,
                    "max_allowed_percentage": self.max_percentage,
                },
            )

        except ImportError:
            return HealthCheckResult(
                name=self.name,
                status=HealthStatus.UNKNOWN,
                message="psutil not available for memory monitoring",
                timestamp=time.time(),
            )
        except Exception as e:
            return HealthCheckResult(
                name=self.name,
                status=HealthStatus.UNKNOWN,
                message=f"Memory check error: {str(e)}",
                timestamp=time.time(),
                details={"error": str(e)},
            )


class HealthCheckRegistry:
    """Registry for managing health checks."""

    def __init__(self):
        self._checks: Dict[str, HealthCheck] = {}
        self._lock = threading.RLock()

    def register(self, check: HealthCheck):
        """Register a health check."""
        with self._lock:
            self._checks[check.name] = check

    def unregister(self, name: str):
        """Unregister a health check."""
        with self._lock:
            if name in self._checks:
                del self._checks[name]

    async def run_all(self) -> List[HealthCheckResult]:
        """Run all registered health checks."""
        results = []

        with self._lock:
            check_names = list(self._checks.keys())

        for name in check_names:
            try:
                check = self._checks.get(name)
                if check:
                    result = await check.check()
                    results.append(result)
            except Exception as e:
                results.append(
                    HealthCheckResult(
                        name=name,
                        status=HealthStatus.UNHEALTHY,
                        message=f"Check execution error: {str(e)}",
                        timestamp=time.time(),
                        details={"error": str(e)},
                    )
                )

        return results

    async def aggregate_status(self) -> HealthStatus:
        """Get aggregated status from all checks."""
        results = await self.run_all()

        if not results:
            return HealthStatus.UNKNOWN

        # Determine overall status
        status_priority = {
            HealthStatus.UNHEALTHY: 3,
            HealthStatus.DEGRADED: 2,
            HealthStatus.UNKNOWN: 1,
            HealthStatus.HEALTHY: 0,
        }

        # Get worst status
        worst_status = max(results, key=lambda r: status_priority[r.status])
        return worst_status.status

    def get_registered_checks(self) -> List[str]:
        """Get list of registered check names."""
        with self._lock:
            return list(self._checks.keys())


# Global health check registry
health_check_registry = HealthCheckRegistry()
