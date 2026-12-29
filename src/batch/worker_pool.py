import asyncio
from typing import Callable, Any, Dict, List
from .scheduler import Scheduler

class WorkerPool:
    def __init__(self, num_workers: int, processor: Callable):
        self.num_workers = num_workers
        self.processor = processor
        self.scheduler = Scheduler()
        self.workers: List[asyncio.Task] = []
        self.running = False
    
    async def start(self):
        self.running = True
        self.workers = [
            asyncio.create_task(self._worker(f'worker-{i}'))
            for i in range(self.num_workers)
        ]
    
    async def stop(self):
        self.running = False
        await asyncio.gather(*self.workers)
    
    async def _worker(self, name: str):
        while self.running:
            job = await self.scheduler.get_next()
            if job:
                try:
                    await self.processor(job.article)
                except Exception as e:
                    print(f'{name} error: {e}')
            else:
                await asyncio.sleep(1)
    
    async def submit(self, article: Dict[str, Any], priority: int = 5):
        return await self.scheduler.add_job(article, priority)
