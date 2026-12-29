"""Async batch processing with rate limiting and priority queue."""
import os
import time
import asyncio
import logging
from typing import Dict, Any, List, Optional, Callable, TypeVar, Generic
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from collections import defaultdict
import aiohttp
import json

logger = logging.getLogger(__name__)

T = TypeVar('T')
R = TypeVar('R')


class JobStatus(str, Enum):
    """Status of a batch job."""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class BatchJob(Generic[T, R]):
    """Represents a batch processing job."""
    id: str
    items: List[T]
    processor: Callable[[T], R]
    status: JobStatus = JobStatus.PENDING
    priority: int = 0
    results: List[R] = field(default_factory=list)
    errors: List[Dict[str, Any]] = field(default_factory=list)
    progress_pct: int = 0
    created_at: datetime = field(default_factory=datetime.now)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    checkpoint: Optional[str] = None
    max_retries: int = 3
    retry_count: int = 0


class RateLimiter:
    """
    Token bucket rate limiter for API calls.
    
    Supports:
    - Configurable rate (requests per time period)
    - Burst handling
    - Async-friendly
    """
    
    def __init__(self, rate: int, period: float = 60.0):
        """
        Initialize rate limiter.
        
        Args:
            rate: Maximum number of requests per period
            period: Time period in seconds
        """
        self.rate = rate
        self.period = period
        self.tokens = float(rate)
        self.last_update = time.time()
        self._lock = asyncio.Lock()
    
    async def acquire(self, tokens: int = 1) -> bool:
        """
        Acquire tokens, waiting if necessary.
        
        Args:
            tokens: Number of tokens to acquire
            
        Returns:
            True if tokens acquired, False if would block
        """
        async with self._lock:
            now = time.time()
            elapsed = now - self.last_update
            
            # Replenish tokens
            self.tokens = min(
                float(self.rate),
                self.tokens + (elapsed * self.rate / self.period)
            )
            self.last_update = now
            
            if self.tokens >= tokens:
                self.tokens -= tokens
                return True
            
            # Calculate wait time
            needed = tokens - self.tokens
            wait_time = (needed * self.period / self.rate)
            
            # Wait and retry
            await asyncio.sleep(wait_time)
            return await self.acquire(tokens)
    
    async def try_acquire(self, tokens: int = 1) -> bool:
        """Try to acquire without waiting."""
        async with self._lock:
            now = time.time()
            elapsed = now - self.last_update
            
            self.tokens = min(
                float(self.rate),
                self.tokens + (elapsed * self.rate / self.period)
            )
            self.last_update = now
            
            if self.tokens >= tokens:
                self.tokens -= tokens
                return True
            return False


class PriorityQueue(Generic[T]):
    """
    Priority-based queue for batch processing.
    
    Higher priority = processed first.
    """
    
    def __init__(self):
        self._queue: List[tuple[int, int, T]] = []  # (priority, counter, item)
        self._counter = 0
        self._lock = asyncio.Lock()
    
    async def put(self, item: T, priority: int = 0):
        """Add item to queue with priority."""
        async with self._lock:
            self._counter += 1
            self._queue.append((priority, self._counter, item))
            self._queue.sort(key=lambda x: (-x[0], x[1]))  # Higher priority first
    
    async def get(self) -> Optional[T]:
        """Get highest priority item."""
        async with self._lock:
            if self._queue:
                _, _, item = self._queue.pop(0)
                return item
            return None
    
    async def qsize(self) -> int:
        """Get queue size."""
        async with self._lock:
            return len(self._queue)
    
    async def clear(self):
        """Clear the queue."""
        async with self._lock:
            self._queue.clear()


class AsyncBatchProcessor(Generic[T, R]):
    """
    Async batch processor with:
    - Concurrent processing
    - Rate limiting
    - Retry support
    - Progress tracking
    - Checkpointing
    """
    
    def __init__(
        self,
        max_concurrent: int = 10,
        rate_limit: int = 100,
        rate_period: float = 60.0
    ):
        """
        Initialize batch processor.
        
        Args:
            max_concurrent: Maximum concurrent tasks
            rate_limit: Max requests per period
            rate_period: Rate limit period in seconds
        """
        self.max_concurrent = max_concurrent
        self.rate_limiter = RateLimiter(rate_limit, rate_period)
        self.priority_queue = PriorityQueue[BatchJob[T, R]]()
        self._jobs: Dict[str, BatchJob[T, R]] = {}
        self._running = False
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._session: Optional[aiohttp.ClientSession] = None
    
    async def start(self):
        """Start the processor."""
        self._running = True
        self._session = aiohttp.ClientSession()
    
    async def stop(self):
        """Stop the processor."""
        self._running = False
        if self._session:
            await self._session.close()
    
    def create_job(
        self,
        items: List[T],
        processor: Callable[[T], R],
        priority: int = 0,
        max_retries: int = 3
    ) -> BatchJob[T, R]:
        """Create a new batch job."""
        job_id = f"job_{int(time.time() * 1000)}_{len(self._jobs)}"
        job = BatchJob(
            id=job_id,
            items=items,
            processor=processor,
            priority=priority,
            max_retries=max_retries
        )
        self._jobs[job_id] = job
        return job
    
    async def submit_job(self, job: BatchJob[T, R]):
        """Submit a job to the priority queue."""
        await self.priority_queue.put(job, job.priority)
    
    async def process_batch(
        self,
        job: BatchJob[T, R]
    ) -> List[R]:
        """
        Process a batch job.
        
        Args:
            job: Batch job to process
            
        Returns:
            List of results
        """
        job.status = JobStatus.RUNNING
        job.started_at = datetime.now()
        
        async def process_item(item: T, index: int) -> Optional[R]:
            async with self._semaphore:
                await self.rate_limiter.acquire()
                
                try:
                    # Handle both sync and async processors
                    if asyncio.iscoroutinefunction(job.processor):
                        result = await job.processor(item)
                    else:
                        result = job.processor(item)
                    
                    job.results.append(result)
                    job.progress_pct = int((index + 1) / len(job.items) * 100)
                    return result
                    
                except Exception as e:
                    job.errors.append({
                        "index": index,
                        "item": str(item)[:100],
                        "error": str(e)
                    })
                    logger.error(f"Error processing item {index}: {e}")
                    return None
        
        # Process items concurrently
        tasks = [
            process_item(item, i)
            for i, item in enumerate(job.items)
        ]
        
        await asyncio.gather(*tasks, return_exceptions=True)
        
        job.status = JobStatus.COMPLETED if not job.errors else JobStatus.FAILED
        job.completed_at = datetime.now()
        
        return job.results
    
    async def process_with_retry(
        self,
        job: BatchJob[T, R]
    ) -> List[R]:
        """
        Process batch with retry support.
        
        Retries failed items up to max_retries times.
        """
        while job.retry_count < job.max_retries:
            await self.process_batch(job)
            
            if not job.errors:
                break
            
            # Retry failed items
            failed_indices = [e["index"] for e in job.errors]
            job.items = [job.items[i] for i in failed_indices]
            job.errors = []
            job.retry_count += 1
            job.progress_pct = 0
            
            logger.info(f"Retrying job {job.id}, attempt {job.retry_count}")
            
            # Exponential backoff
            await asyncio.sleep(2 ** job.retry_count)
        
        return job.results
    
    def get_progress(self, job_id: str) -> Dict[str, Any]:
        """Get job progress."""
        job = self._jobs.get(job_id)
        if not job:
            return {"error": "Job not found"}
        
        return {
            "job_id": job.id,
            "status": job.status.value,
            "progress_pct": job.progress_pct,
            "total_items": len(job.items),
            "processed": len(job.results),
            "errors": len(job.errors),
            "retry_count": job.retry_count,
            "started_at": job.started_at.isoformat() if job.started_at else None,
            "completed_at": job.completed_at.isoformat() if job.completed_at else None
        }
    
    def save_checkpoint(self, job_id: str, path: str):
        """Save job state to file for resumption."""
        job = self._jobs.get(job_id)
        if not job:
            return
        
        checkpoint = {
            "id": job.id,
            "status": job.status.value,
            "progress_pct": job.progress_pct,
            "results": job.results,
            "errors": job.errors,
            "checkpoint": json.dumps(job.items[job.progress_pct:])
        }
        
        with open(path, 'w') as f:
            json.dump(checkpoint, f)
    
    def load_checkpoint(self, path: str) -> Optional[BatchJob[T, R]]:
        """Load job from checkpoint file."""
        try:
            with open(path, 'r') as f:
                data = json.load(f)
            
            # Recreate job from checkpoint
            # This is simplified - real implementation would need proper serialization
            return data
        except Exception as e:
            logger.error(f"Failed to load checkpoint: {e}")
            return None
    
    async def run_continuous(self):
        """Run continuous processing of queue."""
        await self.start()
        
        while self._running:
            job = await self.priority_queue.get()
            if job:
                await self.process_with_retry(job)
            else:
                await asyncio.sleep(0.1)
        
        await self.stop()


# Convenience function
async def process_items_concurrently(
    items: List[T],
    processor: Callable[[T], R],
    max_concurrent: int = 10,
    rate_limit: int = 100
) -> List[R]:
    """
    Process items concurrently with rate limiting.
    
    Args:
        items: Items to process
        processor: Processing function
        max_concurrent: Max concurrent tasks
        rate_limit: Requests per minute
        
    Returns:
        List of results
    """
    processor_obj = AsyncBatchProcessor[T, R](
        max_concurrent=max_concurrent,
        rate_limit=rate_limit
    )
    
    job = processor_obj.create_job(items, processor)
    results = await processor_obj.process_batch(job)
    
    return results
