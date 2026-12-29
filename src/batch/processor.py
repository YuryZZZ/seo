import asyncio
from typing import List, Callable, Any
from .retry import with_retry

class BatchProcessor:
    def __init__(self, parallel: int = 4, max_retries: int = 3):
        self.parallel = parallel
        self.max_retries = max_retries
    
    async def process_batch(self, items: List[Any], processor: Callable) -> List[Any]:
        semaphore = asyncio.Semaphore(self.parallel)
        
        async def process_one(item):
            async with semaphore:
                # Wrap the call in a lambda for with_retry
                return await with_retry(lambda: processor(item), max_retries=self.max_retries)
        
        return await asyncio.gather(*[process_one(item) for item in items])
