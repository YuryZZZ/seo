"""
SEO/GEO Framework - Cache Manager
Provides intelligent caching for API calls and expensive computations
to optimize performance and respect rate limits.
"""

import hashlib
import json
import pickle
import time
from functools import wraps
from typing import Any, Callable, Optional, Dict
from pathlib import Path
import threading

class CacheManager:
    """Multi-tier caching system for SEO/GEO framework."""
    
    def __init__(self, cache_dir: str = ".cache", ttl: int = 3600):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(exist_ok=True)
        self.ttl = ttl  # Time to live in seconds
        self._memory_cache: Dict[str, Any] = {}
        self._lock = threading.RLock()
        
    def _get_cache_key(self, prefix: str, *args, **kwargs) -> str:
        """Generate deterministic cache key."""
        key_data = json.dumps({
            'args': args,
            'kwargs': kwargs
        }, sort_keys=True, default=str)
        return f"{prefix}_{hashlib.md5(key_data.encode()).hexdigest()}"
    
    def _get_cache_path(self, key: str) -> Path:
        """Get filesystem path for cache key."""
        return self.cache_dir / f"{key}.cache"
    
    def get(self, key: str) -> Optional[Any]:
        """Retrieve value from cache (memory first, then disk)."""
        with self._lock:
            # Check memory cache
            if key in self._memory_cache:
                entry = self._memory_cache[key]
                if time.time() - entry['timestamp'] < self.ttl:
                    return entry['value']
                else:
                    del self._memory_cache[key]
            
            # Check disk cache
            cache_path = self._get_cache_path(key)
            if cache_path.exists():
                try:
                    with open(cache_path, 'rb') as f:
                        entry = pickle.load(f)
                    if time.time() - entry['timestamp'] < self.ttl:
                        # Promote to memory cache
                        self._memory_cache[key] = entry
                        return entry['value']
                    else:
                        cache_path.unlink()  # Expired
                except Exception:
                    cache_path.unlink(missing_ok=True)
            
            return None
    
    def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        """Store value in both memory and disk cache."""
        ttl = ttl or self.ttl
        entry = {
            'timestamp': time.time(),
            'value': value,
            'ttl': ttl
        }
        
        with self._lock:
            self._memory_cache[key] = entry
            
            # Persist to disk for cross-process caching
            cache_path = self._get_cache_path(key)
            try:
                with open(cache_path, 'wb') as f:
                    pickle.dump(entry, f)
            except Exception as e:
                print(f"Cache write failed for {key}: {e}")
    
    def cached(self, prefix: str, ttl: Optional[int] = None):
        """Decorator for function result caching."""
        def decorator(func: Callable) -> Callable:
            @wraps(func)
            def wrapper(*args, **kwargs):
                # Skip caching if explicitly disabled
                if kwargs.pop('skip_cache', False):
                    return func(*args, **kwargs)
                
                cache_key = self._get_cache_key(prefix, *args, **kwargs)
                cached_value = self.get(cache_key)
                
                if cached_value is not None:
                    return cached_value
                
                result = func(*args, **kwargs)
                self.set(cache_key, result, ttl)
                return result
            return wrapper
        return decorator
    
    def invalidate(self, pattern: Optional[str] = None) -> int:
        """Invalidate cache entries matching pattern."""
        count = 0
        with self._lock:
            if pattern:
                keys_to_remove = [k for k in self._memory_cache if pattern in k]
                for key in keys_to_remove:
                    del self._memory_cache[key]
                    self._get_cache_path(key).unlink(missing_ok=True)
                    count += 1
            else:
                # Clear all
                count = len(self._memory_cache)
                self._memory_cache.clear()
                for cache_file in self.cache_dir.glob("*.cache"):
                    cache_file.unlink()
        
        return count

# Global cache instance
default_cache = CacheManager()
