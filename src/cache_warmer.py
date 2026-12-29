"""Cache warming utility for SEO framework."""

import logging
from typing import List, Callable, Any, Dict

logger = logging.getLogger(__name__)

class CacheWarmer:
    """Pre-populates the cache with frequently accessed data."""
    
    def __init__(self, cache_manager: Any):
        self.cache = cache_manager
        self.warmup_tasks: Dict[str, Callable[[], Any]] = {}

    def register_task(self, key: str, func: Callable[[], Any]):
        """Register a function to generate data for a specific cache key.
        
        Args:
            key: The cache key to warm up.
            func: A callable that returns the data to be cached.
        """
        self.warmup_tasks[key] = func

    def warm_up(self) -> Dict[str, bool]:
        """Execute all registered warmup tasks.
        
        Returns:
            Dict mapping keys to success (True/False).
        """
        results = {}
        for key, func in self.warmup_tasks.items():
            try:
                # If it already exists, we could skip it, or forcefully refresh.
                # Here we forcefully refresh to ensure cache is warm and fresh.
                data = func()
                self.cache.set(key, data)
                results[key] = True
                logger.info(f"Successfully warmed cache for key: {key}")
            except Exception as e:
                results[key] = False
                logger.error(f"Failed to warm cache for key {key}: {e}")
                
        return results
