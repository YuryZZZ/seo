import asyncio
from typing import Any, List

class BatchQueue:
    def __init__(self):
        self.queue = asyncio.Queue()

    async def add_items(self, items: List[Any]):
        for item in items:
            await self.queue.put(item)

    async def get_item(self):
        return await self.queue.get()

    def task_done(self):
        self.queue.task_done()
