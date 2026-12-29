"""Batch Processor with semaphore-based concurrency control and connection pooling."""
import asyncio
import logging
from typing import TypeVar, Generic, AsyncIterable, Callable, Awaitable, List, Optional, Any

from .connection_pool import ConnectionPool

logger = logging.getLogger(__name__)

T = TypeVar('T')
R = TypeVar('R')


class BatchProcessor(Generic[T, R]):
    """
    Process items in batches with controlled concurrency.
    
    Features:
    - Semaphore-based concurrency limiting per instance
    - Shared HTTP connection pool with keepalive
    - Automatic retry with exponential backoff
    - Memory-efficient streaming support
    """
    
    def __init__(
        self,
        max_concurrent: int = 10,
        max_connections: int = 100,
        retry_attempts: int = 3,
        retry_delay: float = 1.0,
        retry_backoff: float = 2.0
    ):
        """
        Initialize batch processor.
        
        Args:
            max_concurrent: Maximum concurrent operations (semaphore limit)
            max_connections: Maximum HTTP connections in pool
            retry_attempts: Number of retry attempts on failure
            retry_delay: Initial delay between retries (seconds)
            retry_backoff: Multiplier for exponential backoff
        """
        self._max_concurrent = max_concurrent
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._connection_pool = ConnectionPool(max_connections)
        self._retry_attempts = retry_attempts
        self._retry_delay = retry_delay
        self._retry_backoff = retry_backoff
        self._closed = False
    
    @property
    def connection_pool(self) -> ConnectionPool:
        """Access the underlying connection pool."""
        return self._connection_pool
    
    @property
    def max_concurrent(self) -> int:
        """Maximum concurrent operations."""
        return self._max_concurrent
    
    async def _execute_with_retry(
        self,
        processor: Callable[[T], Awaitable[R]],
        item: T
    ) -> R:
        """
        Execute processor with retry logic.
        
        Args:
            processor: Async function to process item
            item: Item to process
            
        Returns:
            Result from processor
            
        Raises:
            Exception: After all retries exhausted
        """
        import aiohttp
        
        last_exception: Optional[Exception] = None
        delay = self._retry_delay
        
        for attempt in range(self._retry_attempts + 1):
            try:
                async with self._semaphore:
                    return await processor(item)
            except aiohttp.ClientError as e:
                last_exception = e
                logger.warning(
                    f"Request failed (attempt {attempt + 1}/{self._retry_attempts + 1}): {e}"
                )
                if attempt < self._retry_attempts:
                    await asyncio.sleep(delay)
                    delay *= self._retry_backoff
            except asyncio.CancelledError:
                raise
            except Exception as e:
                # Non-network errors don't retry
                last_exception = e
                logger.error(f"Non-retryable error processing item: {e}")
                raise
        
        raise last_exception or RuntimeError("Retry failed without exception")
    
    async def process_batch(
        self,
        items: List[T],
        processor: Callable[[T], Awaitable[R]]
    ) -> List[R]:
        """
        Process items with semaphore-controlled concurrency.
        
        All items are processed concurrently up to max_concurrent limit.
        Results maintain input order.
        
        Args:
            items: List of items to process
            processor: Async function to process each item
            
        Returns:
            List of results in same order as input
        """
        if not items:
            return []
        
        tasks = [
            self._execute_with_retry(processor, item)
            for item in items
        ]
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Unpack results, raising any exceptions
        processed = []
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.error(f"Item {i} failed: {result}")
                raise result
            processed.append(result)
        
        return processed
    
    async def process_stream(
        self,
        items: AsyncIterable[T],
        processor: Callable[[T], Awaitable[R]]
    ) -> AsyncIterable[R]:
        """
        Memory-efficient streaming processing.
        
        Processes items as they arrive, yielding results incrementally.
        Maintains concurrency limit via semaphore.
        
        Args:
            items: Async iterable of items
            processor: Async function to process each item
            
        Yields:
            Results as they complete
        """
        pending: set = set()
        
        async for item in items:
            # Wait if at capacity
            while len(pending) >= self._max_concurrent:
                done, pending = await asyncio.wait(
                    pending,
                    return_when=asyncio.FIRST_COMPLETED
                )
                for task in done:
                    yield await task
            
            # Create new task
            task = asyncio.create_task(
                self._execute_with_retry(processor, item)
            )
            pending.add(task)
        
        # Yield remaining results
        for task in asyncio.as_completed(pending):
            yield await task
    
    def _chunk_items(self, items: List[T], chunk_size: int) -> List[List[T]]:
        """
        Split items into optimal batch sizes.
        
        Args:
            items: List of items
            chunk_size: Target size for each chunk
            
        Returns:
            List of chunks
        """
        if chunk_size <= 0:
            chunk_size = self._max_concurrent
        
        return [
            items[i:i + chunk_size]
            for i in range(0, len(items), chunk_size)
        ]
    
    async def process_chunked(
        self,
        items: List[T],
        processor: Callable[[T], Awaitable[R]],
        chunk_size: Optional[int] = None
    ) -> List[R]:
        """
        Process items in chunks with concurrency control.
        
        Useful for very large batches to control memory usage.
        
        Args:
            items: List of items
            processor: Async function to process each item
            chunk_size: Items per chunk (default: max_concurrent)
            
        Returns:
            Flattened list of all results
        """
        if chunk_size is None:
            chunk_size = self._max_concurrent
        
        chunks = self._chunk_items(items, chunk_size)
        all_results: List[R] = []
        
        for i, chunk in enumerate(chunks):
            logger.debug(f"Processing chunk {i + 1}/{len(chunks)} ({len(chunk)} items)")
            results = await self.process_batch(chunk, processor)
            all_results.extend(results)
        
        return all_results
    
    async def close(self) -> None:
        """Close connection pool and cleanup resources."""
        if not self._closed:
            await self._connection_pool.close()
            self._closed = True
    
    async def __aenter__(self) -> "BatchProcessor[T, R]":
        """Context manager entry."""
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Context manager exit - cleanup resources."""
        await self.close()
        return None
