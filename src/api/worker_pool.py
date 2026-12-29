"""
Asynchronous Worker Pool & Concurrency Limiting for SEO/GEO background jobs.

Provides an asyncio.Queue backed worker pool with configurable concurrency limits,
per-job timeout protection, cancellation, and automatic retry mechanics.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
import os
from typing import Any, Awaitable, Callable, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse
from uuid import UUID, uuid4

from src.api.job_store import BaseJobStore, get_job_store
from src.api.schemas import JobSubmitRequest, JobEvent

logger = logging.getLogger("seo_api.worker_pool")


@dataclass(order=True)
class PrioritizedJobItem:
    """Prioritized queue item where lower priority score is dequeued first."""
    priority: int
    sequence: int
    payload: Optional[Tuple[UUID, JobSubmitRequest]] = field(compare=False)


class DomainRateLimiter:
    """
    Manages per-domain concurrency limits to prevent rate limiting or target site overload.
    """

    def __init__(self, max_concurrent_per_domain: Optional[int] = None) -> None:
        if max_concurrent_per_domain is None:
            try:
                max_concurrent_per_domain = int(os.getenv("MAX_CONCURRENT_PER_DOMAIN", "2"))
            except ValueError:
                max_concurrent_per_domain = 2
        self.max_concurrent: int = max(1, max_concurrent_per_domain)
        self._active_per_domain: Dict[str, int] = {}
        self._lock: asyncio.Lock = asyncio.Lock()

    @staticmethod
    def extract_domain(target: Optional[str]) -> Optional[str]:
        if not target:
            return None
        target = target.strip().lower()
        if "://" in target:
            try:
                parsed = urlparse(target)
                netloc = parsed.netloc.split(":")[0]
                if netloc:
                    return netloc
            except Exception:
                pass
        if "." in target and " " not in target:
            domain = target.split("/")[0].split(":")[0]
            if domain:
                return domain
        return None

    async def try_acquire(self, domain: Optional[str]) -> bool:
        if not domain:
            return True
        async with self._lock:
            current = self._active_per_domain.get(domain, 0)
            if current < self.max_concurrent:
                self._active_per_domain[domain] = current + 1
                return True
            return False

    async def release(self, domain: Optional[str]) -> None:
        if not domain:
            return
        async with self._lock:
            current = self._active_per_domain.get(domain, 0)
            if current <= 1:
                self._active_per_domain.pop(domain, None)
            else:
                self._active_per_domain[domain] = current - 1

    def get_active_count(self, domain: Optional[str]) -> int:
        if not domain:
            return 0
        return self._active_per_domain.get(domain, 0)


class JobWorkerPool:
    """
    Manages concurrent background worker execution with timeout protection,
    cancellation, priority queueing, per-domain rate limiting, and automatic retries.
    """

    def __init__(
        self,
        max_workers: Optional[int] = None,
        min_workers: Optional[int] = None,
        max_queue_size: Optional[int] = None,
        scale_down_idle_seconds: Optional[float] = None,
        job_timeout: Optional[float] = None,
        max_retries: Optional[int] = None,
        retry_delay: Optional[float] = None,
        retry_on_timeout: Optional[bool] = None,
        max_concurrent_per_domain: Optional[int] = None,
        runner: Optional[Callable[[UUID, JobSubmitRequest], Awaitable[None]]] = None,
        store: Optional[BaseJobStore] = None,
        num_workers: Optional[int] = None,
    ) -> None:
        if num_workers is not None:
            if max_workers is None:
                max_workers = num_workers
            if min_workers is None:
                min_workers = num_workers

        if max_workers is None:
            try:
                max_workers = int(os.getenv("MAX_JOB_CONCURRENCY", "2"))
            except ValueError:
                max_workers = 2

        self.max_workers: int = max(1, max_workers)

        if min_workers is None:
            if "MIN_JOB_CONCURRENCY" in os.environ:
                try:
                    min_workers = int(os.environ["MIN_JOB_CONCURRENCY"])
                except ValueError:
                    min_workers = min(2, self.max_workers)
            else:
                min_workers = min(2, self.max_workers)

        self.min_workers: int = max(1, min(min_workers, self.max_workers))

        if max_queue_size is None:
            try:
                max_queue_size = int(os.getenv("JOB_QUEUE_MAX_SIZE", "200"))
            except ValueError:
                max_queue_size = 200
        self.max_queue_size: int = max(1, max_queue_size)

        if scale_down_idle_seconds is None:
            try:
                env_val = os.getenv("JOB_SCALE_DOWN_IDLE_SECONDS") or os.getenv("JOB_WORKER_IDLE_TIMEOUT", "5.0")
                scale_down_idle_seconds = float(env_val)
            except ValueError:
                scale_down_idle_seconds = 5.0
        self.scale_down_idle_seconds: float = max(0.01, scale_down_idle_seconds)

        if job_timeout is None:
            try:
                job_timeout = float(os.getenv("JOB_TIMEOUT_SECONDS", "300.0"))
            except ValueError:
                job_timeout = 300.0

        if max_retries is None:
            try:
                max_retries = int(os.getenv("MAX_JOB_RETRIES", "0"))
            except ValueError:
                max_retries = 0

        if retry_delay is None:
            try:
                retry_delay = float(os.getenv("JOB_RETRY_DELAY_SECONDS", "0.0"))
            except ValueError:
                retry_delay = 0.0

        if retry_on_timeout is None:
            retry_on_timeout_env = os.getenv("RETRY_ON_TIMEOUT", "1").lower()
            retry_on_timeout = retry_on_timeout_env in ("1", "true", "yes")

        self.job_timeout: Optional[float] = job_timeout if job_timeout > 0 else None
        self.max_retries: int = max(0, max_retries)
        self.retry_delay: float = max(0.0, retry_delay)
        self.retry_on_timeout: bool = retry_on_timeout
        self.domain_limiter: DomainRateLimiter = DomainRateLimiter(
            max_concurrent_per_domain=max_concurrent_per_domain
        )
        self._runner: Optional[Callable[[UUID, JobSubmitRequest], Awaitable[None]]] = runner
        self._custom_store: Optional[BaseJobStore] = store
        self._queue: asyncio.PriorityQueue[PrioritizedJobItem] = asyncio.PriorityQueue()
        self._seq: int = 0
        self._workers: Dict[int, asyncio.Task] = {}
        self._worker_counter: int = 0
        self._scale_up_count: int = 0
        self._scale_down_count: int = 0
        self._running: bool = False
        self._active_jobs: Set[UUID] = set()
        self._active_tasks: Dict[UUID, asyncio.Task] = {}
        self._retry_counts: Dict[UUID, int] = {}
        self._lock: asyncio.Lock = asyncio.Lock()
        self._total_processed: int = 0
        self._total_failed: int = 0
        self._total_cancelled: int = 0
        self._total_retried: int = 0

    @property
    def _store(self) -> BaseJobStore:
        """Current job store instance."""
        if self._custom_store is not None:
            return self._custom_store
        return get_job_store()

    @property
    def store(self) -> BaseJobStore:
        """Current job store instance."""
        return self._store

    @property
    def is_running(self) -> bool:
        """Return whether the worker pool is currently running."""
        return self._running

    def _spawn_worker(self) -> Optional[asyncio.Task]:
        """Spawn a new worker coroutine if below max_workers limit."""
        if not self._running or len(self._workers) >= self.max_workers:
            return None
        self._worker_counter += 1
        worker_id = self._worker_counter
        task = asyncio.create_task(self._worker_loop(worker_id=worker_id))
        self._workers[worker_id] = task
        self._scale_up_count += 1
        logger.debug(f"Spawned worker {worker_id} (total={len(self._workers)}, max={self.max_workers})")
        return task

    async def start(self) -> None:
        """Start the initial worker coroutines."""
        if self._running:
            return

        self._running = True
        self._workers = {}
        for _ in range(self.min_workers):
            self._spawn_worker()
        self._scale_up_count = 0

        logger.info(
            f"Started JobWorkerPool with {len(self._workers)} initial workers "
            f"(min={self.min_workers}, max={self.max_workers}, max_queue={self.max_queue_size}, "
            f"timeout={self.job_timeout}s, max_retries={self.max_retries})."
        )

    async def stop(self, timeout: float = 5.0) -> None:
        """Stop all workers gracefully, waiting up to timeout seconds."""
        if not self._running:
            return

        self._running = False
        worker_tasks = list(self._workers.values())
        # Feed poison pills to workers with highest priority
        for _ in range(len(worker_tasks) + 5):
            self._seq += 1
            await self._queue.put(
                PrioritizedJobItem(priority=-9999, sequence=self._seq, payload=None)
            )

        # Await worker completion with timeout
        if worker_tasks:
            done, pending = await asyncio.wait(worker_tasks, timeout=timeout)
            for task in pending:
                task.cancel()
            self._workers.clear()

        logger.info("Stopped JobWorkerPool.")

    async def join(self) -> None:
        """Wait until all items in the work queue have been received and processed."""
        await self._queue.join()

    def can_accept_jobs(self, count: int = 1) -> Tuple[bool, int, str]:
        """
        Check whether the queue has sufficient capacity to accept incoming jobs.
        Returns (can_accept: bool, retry_after_seconds: int, message: str).
        """
        if not self._running:
            return False, 5, "Worker pool is not running"
        current_depth = self._queue.qsize()
        if current_depth + count > self.max_queue_size:
            retry_after = 5 if count <= 1 else 10
            return (
                False,
                retry_after,
                f"Queue capacity saturated ({current_depth} waiting + {count} requested > {self.max_queue_size} max)",
            )
        return True, 0, "OK"

    async def enqueue(
        self,
        job_id: UUID,
        request: JobSubmitRequest,
        priority: Optional[int] = None,
    ) -> bool:
        """
        Enqueue a job for execution with priority queue ordering.
        Lower priority number = executed sooner (urgent=1, high=2, standard=3, low=4).
        Returns True if enqueued, False if the pool is not running or backpressure reached.
        """
        if not self._running:
            return False

        if self._queue.qsize() >= self.max_queue_size:
            logger.warning(
                f"JobWorkerPool backpressure triggered: queue depth {self._queue.qsize()} "
                f"reached max capacity {self.max_queue_size}."
            )
            return False

        if priority is not None:
            p = priority
        else:
            raw_p = getattr(request, "priority", 3)
            if isinstance(raw_p, str):
                mapping = {"urgent": 1, "high": 2, "standard": 3, "normal": 3, "low": 4}
                p = mapping.get(raw_p.lower(), 3)
            elif isinstance(raw_p, int):
                p = raw_p
            else:
                p = 3

        self._seq += 1
        item = PrioritizedJobItem(priority=p, sequence=self._seq, payload=(job_id, request))
        await self._queue.put(item)

        # Reactive autoscaling:
        # If waiting queue items exceed idle workers and below max_workers, scale up
        idle_workers = max(0, len(self._workers) - len(self._active_jobs))
        if self._queue.qsize() > idle_workers and len(self._workers) < self.max_workers:
            self._spawn_worker()

        return True

    async def cancel_job(self, job_id: UUID) -> bool:
        """
        Cancel a running or queued job.
        Returns True if cancelled, False if job not found or already finished.
        """
        job = self._store.get(job_id)
        if not job:
            return False

        if job.status in ("completed", "failed", "cancelled"):
            return False

        async with self._lock:
            task = self._active_tasks.get(job_id)
            if task and not task.done():
                task.cancel()

        cancel_time = datetime.now(timezone.utc)
        job.status = "cancelled"
        job.completed_at = cancel_time
        job.error_message = "Job cancelled by user"
        if job.progress:
            job.progress.message = "Job cancelled by user"
            job.progress.updated_at = cancel_time
        self._store.update(job)
        self._total_cancelled += 1
        logger.info(f"Job {job_id} cancelled.")

        self._store.add_event(
            job_id,
            JobEvent(
                event_id=str(uuid4()),
                job_id=job_id,
                event_type="job.cancelled",
                timestamp=cancel_time,
                message="Job cancelled by user request",
                data={"status": "cancelled"},
            ),
        )

        if job.webhook:
            from src.api.webhooks import get_webhook_dispatcher
            get_webhook_dispatcher().dispatch_background(
                job.webhook,
                "job.cancelled",
                job_id,
                {"status": "cancelled", "reason": "Job cancelled by user"},
            )
        return True

    def get_metrics(self) -> Dict[str, Any]:
        """Return real-time pool, queue, and autoscaling metrics."""
        total_workers = len(self._workers)
        active_workers = len(self._active_jobs)
        queue_depth = max(0, self._queue.qsize())
        saturation_pct = round((queue_depth / max(1, self.max_queue_size)) * 100, 2)
        is_backpressured = queue_depth >= self.max_queue_size

        return {
            "is_running": self._running,
            "num_workers": total_workers,
            "total_workers": total_workers,
            "min_workers": self.min_workers,
            "max_workers": self.max_workers,
            "active_workers": active_workers,
            "idle_workers": max(0, total_workers - active_workers),
            "queue_depth": queue_depth,
            "queued_jobs": queue_depth,
            "max_queue_size": self.max_queue_size,
            "saturation_pct": saturation_pct,
            "is_backpressured": is_backpressured,
            "scale_up_count": self._scale_up_count,
            "scale_down_count": self._scale_down_count,
            "scale_down_idle_seconds": self.scale_down_idle_seconds,
            "job_timeout": self.job_timeout,
            "max_retries": self.max_retries,
            "retry_delay": self.retry_delay,
            "retry_on_timeout": self.retry_on_timeout,
            "total_processed": self._total_processed,
            "total_failed": self._total_failed,
            "total_cancelled": self._total_cancelled,
            "total_retried": self._total_retried,
            "max_concurrent_per_domain": self.domain_limiter.max_concurrent,
            "active_domains": dict(self.domain_limiter._active_per_domain),
        }

    async def _worker_loop(self, worker_id: int) -> None:
        """Core worker consumer loop with idle autoscaling."""
        from src.api.routes.jobs import run_orchestrator_job

        logger.debug(f"Worker {worker_id} started.")
        try:
            while self._running:
                # If surplus workers beyond min_workers exist, wait with idle timeout
                if len(self._workers) > self.min_workers:
                    try:
                        item = await asyncio.wait_for(
                            self._queue.get(),
                            timeout=self.scale_down_idle_seconds,
                        )
                    except asyncio.TimeoutError:
                        async with self._lock:
                            if len(self._workers) > self.min_workers and worker_id in self._workers:
                                del self._workers[worker_id]
                                self._scale_down_count += 1
                                logger.info(
                                    f"Worker {worker_id} scaled down due to idle timeout "
                                    f"(remaining={len(self._workers)}, min={self.min_workers})."
                                )
                                return
                        continue
                    except asyncio.CancelledError:
                        break
                else:
                    try:
                        item = await self._queue.get()
                    except asyncio.CancelledError:
                        break

                if item.payload is None:
                    self._queue.task_done()
                    break

                job_id, request = item.payload

                # Check domain-level rate limiting
                target_domain = getattr(request, "target_domain", None) or self.domain_limiter.extract_domain(request.topic)
                acquired = await self.domain_limiter.try_acquire(target_domain)
                if not acquired:
                    # Target domain concurrency limit reached; requeue and allow other jobs to run
                    self._seq += 1
                    await self._queue.put(
                        PrioritizedJobItem(
                            priority=item.priority,
                            sequence=self._seq,
                            payload=(job_id, request),
                        )
                    )
                    self._queue.task_done()
                    await asyncio.sleep(0.02)
                    continue

                # Check if job was cancelled while waiting in queue
                job = self._store.get(job_id)
                if job and job.status == "cancelled":
                    logger.info(f"Worker {worker_id}: Discarding already cancelled job {job_id}.")
                    await self.domain_limiter.release(target_domain)
                    self._queue.task_done()
                    continue

                # Transition job status to running
                if job:
                    job.status = "running"
                    self._store.update(job)

                runner = self._runner or run_orchestrator_job
                job_coro = runner(job_id, request)
                if self.job_timeout and self.job_timeout > 0:
                    exec_task = asyncio.create_task(asyncio.wait_for(job_coro, timeout=self.job_timeout))
                else:
                    exec_task = asyncio.create_task(job_coro)

                async with self._lock:
                    self._active_jobs.add(job_id)
                    self._active_tasks[job_id] = exec_task

                try:
                    await exec_task
                    self._total_processed += 1
                except asyncio.CancelledError:
                    logger.info(f"Worker {worker_id}: Job {job_id} task was cancelled.")
                    job = self._store.get(job_id)
                    if job and job.status != "cancelled":
                        job.status = "cancelled"
                        job.completed_at = datetime.now(timezone.utc)
                        job.error_message = "Job cancelled"
                        self._store.update(job)
                        self._total_cancelled += 1
                except asyncio.TimeoutError:
                    logger.warning(f"Worker {worker_id}: Job {job_id} timed out after {self.job_timeout}s.")
                    retries = self._retry_counts.get(job_id, 0)
                    if self.retry_on_timeout and retries < self.max_retries:
                        self._retry_counts[job_id] = retries + 1
                        self._total_retried += 1
                        logger.info(f"Worker {worker_id}: Retrying timed out job {job_id} ({retries + 1}/{self.max_retries})")
                        job = self._store.get(job_id)
                        if job and job.status != "cancelled":
                            job.status = "retrying"
                            job.retry_count = retries + 1
                            self._store.update(job)
                            self._store.add_event(
                                job_id,
                                JobEvent(
                                    event_id=str(uuid4()),
                                    job_id=job_id,
                                    event_type="job.retrying",
                                    timestamp=datetime.now(timezone.utc),
                                    message=f"Retrying timed out job (attempt {retries + 1}/{self.max_retries})",
                                    data={"retry_count": retries + 1, "reason": "timeout"},
                                ),
                            )
                            if self.retry_delay > 0:
                                await asyncio.sleep(self.retry_delay)
                            self._seq += 1
                            await self._queue.put(
                                PrioritizedJobItem(
                                    priority=item.priority,
                                    sequence=self._seq,
                                    payload=(job_id, request),
                                )
                            )
                    else:
                        job = self._store.get(job_id)
                        err_msg = f"Job timed out after {self.job_timeout} seconds"
                        if job:
                            job.status = "failed"
                            job.completed_at = datetime.now(timezone.utc)
                            job.error_message = err_msg
                            self._store.update(job)
                            self._store.add_event(
                                job_id,
                                JobEvent(
                                    event_id=str(uuid4()),
                                    job_id=job_id,
                                    event_type="job.failed",
                                    timestamp=datetime.now(timezone.utc),
                                    message=err_msg,
                                    data={"error": err_msg, "reason": "timeout"},
                                ),
                            )
                            if job.webhook:
                                from src.api.webhooks import get_webhook_dispatcher
                                get_webhook_dispatcher().dispatch_background(
                                    job.webhook,
                                    "job.failed",
                                    job_id,
                                    {"error": err_msg, "status": "failed"},
                                )
                        self._total_failed += 1
                except Exception as exc:
                    logger.error(f"Worker {worker_id} encountered error executing job {job_id}: {exc}")
                    retries = self._retry_counts.get(job_id, 0)
                    if retries < self.max_retries:
                        self._retry_counts[job_id] = retries + 1
                        self._total_retried += 1
                        logger.info(f"Worker {worker_id}: Retrying job {job_id} ({retries + 1}/{self.max_retries})")
                        job = self._store.get(job_id)
                        if job and job.status != "cancelled":
                            job.status = "retrying"
                            job.retry_count = retries + 1
                            self._store.update(job)
                            self._store.add_event(
                                job_id,
                                JobEvent(
                                    event_id=str(uuid4()),
                                    job_id=job_id,
                                    event_type="job.retrying",
                                    timestamp=datetime.now(timezone.utc),
                                    message=f"Retrying failed job (attempt {retries + 1}/{self.max_retries})",
                                    data={"retry_count": retries + 1, "error": str(exc)},
                                ),
                            )
                            if self.retry_delay > 0:
                                await asyncio.sleep(self.retry_delay)
                            self._seq += 1
                            await self._queue.put(
                                PrioritizedJobItem(
                                    priority=item.priority,
                                    sequence=self._seq,
                                    payload=(job_id, request),
                                )
                            )
                    else:
                        job = self._store.get(job_id)
                        if job:
                            job.status = "failed"
                            job.completed_at = datetime.now(timezone.utc)
                            job.error_message = str(exc)
                            self._store.update(job)
                            self._store.add_event(
                                job_id,
                                JobEvent(
                                    event_id=str(uuid4()),
                                    job_id=job_id,
                                    event_type="job.failed",
                                    timestamp=datetime.now(timezone.utc),
                                    message=str(exc),
                                    data={"error": str(exc)},
                                ),
                            )
                            if job.webhook:
                                from src.api.webhooks import get_webhook_dispatcher
                                get_webhook_dispatcher().dispatch_background(
                                    job.webhook,
                                    "job.failed",
                                    job_id,
                                    {"error": str(exc), "status": "failed"},
                                )
                        self._total_failed += 1
                finally:
                    await self.domain_limiter.release(target_domain)
                    async with self._lock:
                        self._active_jobs.discard(job_id)
                        self._active_tasks.pop(job_id, None)
                    self._queue.task_done()

        finally:
            async with self._lock:
                self._workers.pop(worker_id, None)
            logger.debug(f"Worker {worker_id} exited.")


# Singleton Worker Pool Instance
_current_worker_pool: Optional[JobWorkerPool] = None


def get_worker_pool(
    max_workers: Optional[int] = None,
    min_workers: Optional[int] = None,
    max_queue_size: Optional[int] = None,
    scale_down_idle_seconds: Optional[float] = None,
    job_timeout: Optional[float] = None,
    max_retries: Optional[int] = None,
    retry_delay: Optional[float] = None,
    retry_on_timeout: Optional[bool] = None,
    max_concurrent_per_domain: Optional[int] = None,
    runner: Optional[Callable[[UUID, JobSubmitRequest], Awaitable[None]]] = None,
    store: Optional[BaseJobStore] = None,
    num_workers: Optional[int] = None,
) -> JobWorkerPool:
    """Get or instantiate the global JobWorkerPool singleton."""
    global _current_worker_pool
    if _current_worker_pool is None:
        _current_worker_pool = JobWorkerPool(
            max_workers=max_workers,
            min_workers=min_workers,
            max_queue_size=max_queue_size,
            scale_down_idle_seconds=scale_down_idle_seconds,
            job_timeout=job_timeout,
            max_retries=max_retries,
            retry_delay=retry_delay,
            retry_on_timeout=retry_on_timeout,
            max_concurrent_per_domain=max_concurrent_per_domain,
            runner=runner,
            store=store,
            num_workers=num_workers,
        )
    return _current_worker_pool


def set_worker_pool(pool: Optional[JobWorkerPool]) -> None:
    """Set or override the global JobWorkerPool singleton."""
    global _current_worker_pool
    _current_worker_pool = pool
