import asyncio
import time


from typing import Optional


class RateLimiter:
    def __init__(
        self,
        rate: Optional[int] = None,
        per: float = 1.0,
        requests_per_second: Optional[float] = None,
    ):
        if requests_per_second is not None:
            self.rate = max(1, int(requests_per_second))
            self.per = 1.0
        else:
            self.rate = rate if rate is not None else 10
            self.per = per
        self.tokens = float(self.rate)
        self.last_update = time.time()
        self.lock = asyncio.Lock()

    async def acquire(self):
        async with self.lock:
            now = time.time()
            elapsed = now - self.last_update
            self.tokens = min(self.rate, self.tokens + elapsed * (self.rate / self.per))
            self.last_update = now
            if self.tokens < 1:
                wait_time = (1 - self.tokens) * (self.per / self.rate)
                await asyncio.sleep(wait_time)
            self.tokens -= 1
