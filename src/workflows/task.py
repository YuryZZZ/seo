"""
Task definition for workflow execution.
"""
import asyncio
import logging
import traceback
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger(__name__)


@dataclass
class TaskResult:
    """Result of a task execution."""
    task_id: str
    success: bool
    result: Any = None
    error: Optional[str] = None
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    duration_seconds: Optional[float] = None
    retry_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "task_id": self.task_id,
            "success": self.success,
            "result": self.result,
            "error": self.error,
            "start_time": self.start_time.isoformat() if self.start_time else None,
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "duration_seconds": self.duration_seconds,
            "retry_count": self.retry_count,
        }


@dataclass
class Task:
    """
    Represents a single task in a workflow.
    Supports retry logic and timeouts.
    """
    id: str
    name: str
    func: Callable
    retry_count: int = 3
    timeout: int = 300  # seconds
    retry_delay: float = 1.0  # base delay between retries
    retry_backoff: float = 2.0  # exponential backoff multiplier
    metadata: Dict[str, Any] = field(default_factory=dict)

    async def run(self, context: dict) -> TaskResult:
        """
        Execute the task with retry logic and timeout.
        
        Args:
            context: Execution context with dependency results
            
        Returns:
            TaskResult with execution outcome
        """
        start_time = datetime.now()
        last_error: Optional[Exception] = None
        attempts = 0

        for attempt in range(self.retry_count + 1):
            attempts = attempt + 1
            try:
                logger.info(f"Running task '{self.id}' (attempt {attempts}/{self.retry_count + 1})")

                # Execute with timeout
                if asyncio.iscoroutinefunction(self.func):
                    result = await asyncio.wait_for(
                        self.func(context=context, task=self),
                        timeout=self.timeout
                    )
                else:
                    # Run sync function in executor
                    loop = asyncio.get_event_loop()
                    result = await asyncio.wait_for(
                        loop.run_in_executor(
                            None,
                            lambda: self.func(context=context, task=self)
                        ),
                        timeout=self.timeout
                    )

                end_time = datetime.now()
                duration = (end_time - start_time).total_seconds()

                return TaskResult(
                    task_id=self.id,
                    success=True,
                    result=result,
                    start_time=start_time,
                    end_time=end_time,
                    duration_seconds=duration,
                    retry_count=attempt,
                )

            except asyncio.TimeoutError:
                last_error = TimeoutError(f"Task '{self.id}' timed out after {self.timeout}s")
                logger.warning(f"Task '{self.id}' timed out on attempt {attempts}")
            except Exception as e:
                last_error = e
                logger.warning(f"Task '{self.id}' failed on attempt {attempts}: {e}")

            # Wait before retry (with exponential backoff)
            if attempt < self.retry_count:
                delay = self.retry_delay * (self.retry_backoff ** attempt)
                logger.debug(f"Retrying task '{self.id}' in {delay}s")
                await asyncio.sleep(delay)

        # All retries exhausted
        end_time = datetime.now()
        duration = (end_time - start_time).total_seconds()

        error_msg = str(last_error) if last_error else "Unknown error"
        logger.error(f"Task '{self.id}' failed after {attempts} attempts: {error_msg}")

        return TaskResult(
            task_id=self.id,
            success=False,
            error=error_msg,
            start_time=start_time,
            end_time=end_time,
            duration_seconds=duration,
            retry_count=self.retry_count,
        )

    def __repr__(self) -> str:
        return f"Task(id='{self.id}', name='{self.name}', retries={self.retry_count})"


def task(
    func: Callable = None,
    *,
    id: str = None,
    name: str = None,
    retry_count: int = 3,
    timeout: int = 300,
):
    """
    Decorator to create a Task from a function.
    
    Usage:
        @task(id="my_task", retry_count=5)
        async def my_function(context, task):
            return "result"
    """
    def decorator(f: Callable) -> Task:
        task_id = id or f.__name__
        task_name = name or f.__name__.replace("_", " ").title()
        return Task(
            id=task_id,
            name=task_name,
            func=f,
            retry_count=retry_count,
            timeout=timeout,
        )

    if func is not None:
        return decorator(func)
    return decorator
