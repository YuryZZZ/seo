"""
Circuit Breaker for SEO/GEO Framework.
Implements the circuit breaker pattern to prevent cascading failures.
"""
from datetime import datetime, timedelta
from typing import Callable, Optional, Any
from functools import wraps
import logging
from enum import Enum

logger = logging.getLogger(__name__)


class CircuitState(Enum):
    """Circuit breaker states."""
    CLOSED = "CLOSED"      # Normal operation, requests pass through
    OPEN = "OPEN"          # Failing, requests are blocked
    HALF_OPEN = "HALF_OPEN"  # Testing if service recovered


class CircuitBreaker:
    """
    Circuit breaker implementation for automatic failure recovery.
    
    States:
    - CLOSED: Normal operation, all requests pass through
    - OPEN: Failure threshold exceeded, requests blocked
    - HALF_OPEN: Testing recovery, limited requests allowed
    
    Usage:
        breaker = CircuitBreaker("api_service", failure_threshold=5, recovery_timeout=60)
        
        @breaker
        def call_api():
            return requests.get("https://api.example.com")
        
        # Or manual control:
        if breaker.can_execute():
            try:
                result = call_api()
                breaker.record_success()
            except Exception as e:
                breaker.record_failure(e)
    """
    
    def __init__(
        self,
        name: str,
        failure_threshold: int = 5,
        recovery_timeout: int = 60,
        success_threshold: int = 3,
        expected_exceptions: tuple = (Exception,)
    ):
        """
        Initialize circuit breaker.
        
        Args:
            name: Identifier for this circuit breaker
            failure_threshold: Number of failures before opening circuit
            recovery_timeout: Seconds to wait before attempting recovery
            success_threshold: Successful calls in HALF_OPEN to close circuit
            expected_exceptions: Exception types that trigger failure counting
        """
        self.name = name
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.success_threshold = success_threshold
        self.expected_exceptions = expected_exceptions
        
        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._success_count = 0
        self._last_failure_time: Optional[datetime] = None
        self._last_state_change: Optional[datetime] = None
    
    @property
    def state(self) -> CircuitState:
        """Get current state, potentially transitioning from OPEN to HALF_OPEN."""
        if self._state == CircuitState.OPEN:
            if self._should_attempt_recovery():
                self._transition_to(CircuitState.HALF_OPEN)
        return self._state
    
    @property
    def failure_count(self) -> int:
        """Current failure count."""
        return self._failure_count
    
    @property
    def is_closed(self) -> bool:
        """Check if circuit is closed (normal operation)."""
        return self.state == CircuitState.CLOSED
    
    @property
    def is_open(self) -> bool:
        """Check if circuit is open (blocking requests)."""
        return self.state == CircuitState.OPEN
    
    @property
    def is_half_open(self) -> bool:
        """Check if circuit is half-open (testing recovery)."""
        return self.state == CircuitState.HALF_OPEN
    
    def __call__(self, func: Callable) -> Callable:
        """
        Decorator to wrap functions with circuit breaker protection.
        
        Usage:
            @circuit_breaker
            def my_function():
                return risky_operation()
        """
        @wraps(func)
        def sync_wrapper(*args, **kwargs) -> Any:
            return self.call(func, *args, **kwargs)
        
        @wraps(func)
        async def async_wrapper(*args, **kwargs) -> Any:
            return await self.call_async(func, *args, **kwargs)
        
        # Detect if function is async
        import asyncio
        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper
    
    def call(self, func: Callable, *args, **kwargs) -> Any:
        """
        Execute a function through the circuit breaker (sync).
        
        Args:
            func: Function to execute
            *args, **kwargs: Arguments to pass to function
            
        Returns:
            Function result
            
        Raises:
            CircuitBreakerOpen: If circuit is open
            Exception: Re-raises function exceptions
        """
        if not self.can_execute():
            raise CircuitBreakerOpen(
                f"Circuit breaker '{self.name}' is open. "
                f"Retry after {self._remaining_recovery_time():.0f} seconds."
            )
        
        try:
            result = func(*args, **kwargs)
            self.record_success()
            return result
        except self.expected_exceptions as e:
            self.record_failure(e)
            raise
    
    async def call_async(self, func: Callable, *args, **kwargs) -> Any:
        """
        Execute an async function through the circuit breaker.
        
        Args:
            func: Async function to execute
            *args, **kwargs: Arguments to pass to function
            
        Returns:
            Function result
            
        Raises:
            CircuitBreakerOpen: If circuit is open
            Exception: Re-raises function exceptions
        """
        if not self.can_execute():
            raise CircuitBreakerOpen(
                f"Circuit breaker '{self.name}' is open. "
                f"Retry after {self._remaining_recovery_time():.0f} seconds."
            )
        
        try:
            result = await func(*args, **kwargs)
            self.record_success()
            return result
        except self.expected_exceptions as e:
            self.record_failure(e)
            raise
    
    def can_execute(self) -> bool:
        """
        Check if a request can be executed based on circuit state.
        
        Returns:
            True if request should proceed, False if blocked
        """
        current_state = self.state
        
        if current_state == CircuitState.CLOSED:
            return True
        elif current_state == CircuitState.OPEN:
            return False
        elif current_state == CircuitState.HALF_OPEN:
            return True
        
        return False
    
    def record_success(self) -> None:
        """Record a successful operation."""
        if self._state == CircuitState.HALF_OPEN:
            self._success_count += 1
            logger.debug(
                f"Circuit breaker '{self.name}' recorded success in HALF_OPEN "
                f"({self._success_count}/{self.success_threshold})"
            )
            if self._success_count >= self.success_threshold:
                self._transition_to(CircuitState.CLOSED)
        elif self._state == CircuitState.CLOSED:
            self._failure_count = 0
    
    def record_failure(self, error: Exception) -> None:
        """
        Record a failed operation.
        
        Args:
            error: The exception that occurred
        """
        self._last_failure_time = datetime.now()
        
        if self._state == CircuitState.HALF_OPEN:
            logger.warning(
                f"Circuit breaker '{self.name}' failed in HALF_OPEN state: {error}"
            )
            self._transition_to(CircuitState.OPEN)
        elif self._state == CircuitState.CLOSED:
            self._failure_count += 1
            logger.warning(
                f"Circuit breaker '{self.name}' recorded failure "
                f"({self._failure_count}/{self.failure_threshold}): {error}"
            )
            if self._failure_count >= self.failure_threshold:
                self._transition_to(CircuitState.OPEN)
    
    def force_open(self) -> None:
        """Manually force the circuit open."""
        self._transition_to(CircuitState.OPEN)
        logger.info(f"Circuit breaker '{self.name}' manually forced open")
    
    def force_close(self) -> None:
        """Manually force the circuit closed."""
        self._transition_to(CircuitState.CLOSED)
        logger.info(f"Circuit breaker '{self.name}' manually forced closed")
    
    def reset(self) -> None:
        """Reset the circuit breaker to initial state."""
        self._failure_count = 0
        self._success_count = 0
        self._last_failure_time = None
        self._transition_to(CircuitState.CLOSED)
        logger.info(f"Circuit breaker '{self.name}' reset")
    
    def _should_attempt_recovery(self) -> bool:
        """Check if enough time has passed to attempt recovery."""
        if self._last_failure_time is None:
            return True
        elapsed = (datetime.now() - self._last_failure_time).total_seconds()
        return elapsed >= self.recovery_timeout
    
    def _remaining_recovery_time(self) -> float:
        """Get seconds remaining before recovery attempt."""
        if self._last_failure_time is None:
            return 0.0
        elapsed = (datetime.now() - self._last_failure_time).total_seconds()
        return max(0.0, self.recovery_timeout - elapsed)
    
    def _transition_to(self, new_state: CircuitState) -> None:
        """Transition to a new state."""
        old_state = self._state
        self._state = new_state
        self._last_state_change = datetime.now()
        
        if new_state == CircuitState.CLOSED:
            self._failure_count = 0
            self._success_count = 0
        elif new_state == CircuitState.HALF_OPEN:
            self._success_count = 0
        elif new_state == CircuitState.OPEN:
            self._success_count = 0
        
        logger.info(
            f"Circuit breaker '{self.name}' transitioned: {old_state.value} -> {new_state.value}"
        )
    
    def get_stats(self) -> dict:
        """Get current circuit breaker statistics."""
        return {
            "name": self.name,
            "state": self.state.value,
            "failure_count": self._failure_count,
            "success_count": self._success_count,
            "failure_threshold": self.failure_threshold,
            "success_threshold": self.success_threshold,
            "recovery_timeout": self.recovery_timeout,
            "last_failure_time": self._last_failure_time.isoformat() if self._last_failure_time else None,
            "remaining_recovery_time": self._remaining_recovery_time(),
        }


class CircuitBreakerOpen(Exception):
    """Exception raised when circuit breaker is open."""
    pass
