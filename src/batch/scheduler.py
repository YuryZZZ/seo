import heapq
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, field
from datetime import datetime, timezone
import asyncio


def _utc_now() -> datetime:
    """Return a timezone-aware UTC datetime for dataclass defaults."""
    return datetime.now(timezone.utc)


@dataclass(order=True)
class ScheduledJob:
    priority: int
    article: Dict[str, Any] = field(compare=False)
    job_id: str = field(compare=False)
    created_at: datetime = field(default_factory=_utc_now, compare=False)

class Scheduler:
    def __init__(self):
        self.queue: List[ScheduledJob] = []
        self.job_counter = 0
        self.lock = asyncio.Lock()
    
    async def add_job(self, article: Dict[str, Any], priority: int = 5) -> str:
        async with self.lock:
            self.job_counter += 1
            job_id = f'job_{self.job_counter}'
            job = ScheduledJob(priority=priority, article=article, job_id=job_id)
            heapq.heappush(self.queue, job)
            return job_id
    
    async def get_next(self) -> Optional[ScheduledJob]:
        async with self.lock:
            if self.queue:
                return heapq.heappop(self.queue)
            return None
    
    async def add_batch(self, articles: List[Dict[str, Any]], priority: int = 5) -> List[str]:
        job_ids = []
        for article in articles:
            job_id = await self.add_job(article, priority)
            job_ids.append(job_id)
        return job_ids
    
    def queue_size(self) -> int:
        return len(self.queue)
