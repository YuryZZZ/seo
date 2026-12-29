import asyncio
import logging
from typing import Callable, Any

logger = logging.getLogger(__name__)

async def with_retry(func: Callable, max_retries: int = 3, delay: float = 1.0) -> Any:
    last_exception = None
    for attempt in range(max_retries + 1):
        try:
            # Check if func is a coroutine or returns one
            result = func()
            if asyncio.iscoroutine(result):
                return await result
            return result
        except Exception as e:
            last_exception = e
            if attempt < max_retries:
                wait_time = delay * (2 ** attempt)
                logger.warning(f"Retry {attempt + 1}/{max_retries} after error: {e}. Waiting {wait_time}s")
                await asyncio.sleep(wait_time)
    raise last_exception
