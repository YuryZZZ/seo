"""Redis Cache Implementation for SEO/GEO Framework.

Provides Redis-based caching with JSON serialization support,
batch operations, and pattern-based clearing.
"""

from typing import Any, Optional, Dict, List
import json
import logging

logger = logging.getLogger(__name__)

try:
    import redis
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False
    logger.warning("redis package not installed. RedisCache will use memory fallback.")


class RedisCache:
    """Redis-based cache with JSON serialization.
    
    Supports single and batch operations, TTL management, and
    pattern-based key clearing.
    """
    
    def __init__(self, host: str = "localhost", port: int = 6379, db: int = 0,
                 password: Optional[str] = None, socket_timeout: float = 5.0) -> None:
        """Initialize Redis cache connection.
        
        Args:
            host: Redis server hostname
            port: Redis server port
            db: Redis database number
            password: Redis authentication password
            socket_timeout: Connection timeout in seconds
        """
        self.host = host
        self.port = port
        self.db = db
        self._client: Optional[Any] = None
        self._memory_cache: Dict[str, Any] = {}
        
        if REDIS_AVAILABLE:
            try:
                self._client = redis.Redis(
                    host=host,
                    port=port,
                    db=db,
                    password=password,
                    socket_timeout=socket_timeout,
                    decode_responses=True
                )
                self._client.ping()
                logger.info(f"Connected to Redis at {host}:{port}/{db}")
            except Exception as e:
                logger.warning(f"Redis connection failed, using memory fallback: {e}")
                self._client = None
    
    def _is_redis_available(self) -> bool:
        """Check if Redis client is available and connected."""
        if self._client is None:
            return False
        try:
            self._client.ping()
            return True
        except Exception:
            return False
    
    def get(self, key: str) -> Optional[Any]:
        """Retrieve value from cache.
        
        Args:
            key: Cache key
            
        Returns:
            Deserialized value or None if not found
        """
        try:
            if self._is_redis_available():
                data = self._client.get(key)
                if data is None:
                    return None
                return json.loads(data)
            else:
                data = self._memory_cache.get(key)
                if data is None:
                    return None
                return json.loads(data)
        except Exception as e:
            logger.error(f"Cache get error for key '{key}': {e}")
            return None
    
    def set(self, key: str, value: Any, ttl: Optional[int] = None) -> bool:
        """Store value in cache.
        
        Args:
            key: Cache key
            value: Value to store (will be JSON serialized)
            ttl: Time-to-live in seconds
            
        Returns:
            True if successful, False otherwise
        """
        try:
            serialized = json.dumps(value, default=str)
            if self._is_redis_available():
                if ttl:
                    self._client.setex(key, ttl, serialized)
                else:
                    self._client.set(key, serialized)
            else:
                self._memory_cache[key] = serialized
            return True
        except Exception as e:
            logger.error(f"Cache set error for key '{key}': {e}")
            return False
    
    def delete(self, key: str) -> bool:
        """Delete value from cache.
        
        Args:
            key: Cache key
            
        Returns:
            True if key was deleted, False otherwise
        """
        try:
            if self._is_redis_available():
                return bool(self._client.delete(key))
            else:
                if key in self._memory_cache:
                    del self._memory_cache[key]
                    return True
                return False
        except Exception as e:
            logger.error(f"Cache delete error for key '{key}': {e}")
            return False
    
    def exists(self, key: str) -> bool:
        """Check if key exists in cache.
        
        Args:
            key: Cache key
            
        Returns:
            True if key exists, False otherwise
        """
        try:
            if self._is_redis_available():
                return bool(self._client.exists(key))
            else:
                return key in self._memory_cache
        except Exception as e:
            logger.error(f"Cache exists error for key '{key}': {e}")
            return False
    
    def mget(self, keys: List[str]) -> List[Optional[Any]]:
        """Retrieve multiple values from cache.
        
        Args:
            keys: List of cache keys
            
        Returns:
            List of values (None for missing keys)
        """
        if not keys:
            return []
        
        try:
            if self._is_redis_available():
                results = self._client.mget(keys)
                return [json.loads(r) if r else None for r in results]
            else:
                return [
                    json.loads(self._memory_cache[k]) if k in self._memory_cache else None
                    for k in keys
                ]
        except Exception as e:
            logger.error(f"Cache mget error: {e}")
            return [None] * len(keys)
    
    def mset(self, mapping: Dict[str, Any], ttl: Optional[int] = None) -> bool:
        """Store multiple values in cache.
        
        Args:
            mapping: Dictionary of key-value pairs
            ttl: Time-to-live in seconds (applied to all keys)
            
        Returns:
            True if successful, False otherwise
        """
        if not mapping:
            return True
        
        try:
            serialized_mapping = {k: json.dumps(v, default=str) for k, v in mapping.items()}
            
            if self._is_redis_available():
                pipe = self._client.pipeline()
                for key, value in serialized_mapping.items():
                    if ttl:
                        pipe.setex(key, ttl, value)
                    else:
                        pipe.set(key, value)
                pipe.execute()
            else:
                self._memory_cache.update(serialized_mapping)
            return True
        except Exception as e:
            logger.error(f"Cache mset error: {e}")
            return False
    
    def clear_pattern(self, pattern: str) -> int:
        """Delete all keys matching pattern.
        
        Args:
            pattern: Redis pattern (e.g., "user:*", "cache:*")
            
        Returns:
            Number of keys deleted
        """
        try:
            if self._is_redis_available():
                keys = list(self._client.scan_iter(match=pattern))
                if keys:
                    return self._client.delete(*keys)
                return 0
            else:
                keys_to_delete = [k for k in self._memory_cache.keys() if pattern in k or k.startswith(pattern.rstrip("*"))]
                for k in keys_to_delete:
                    del self._memory_cache[k]
                return len(keys_to_delete)
        except Exception as e:
            logger.error(f"Cache clear_pattern error for pattern '{pattern}': {e}")
            return 0
    
    def clear(self) -> bool:
        """Clear all cache entries.
        
        Returns:
            True if successful, False otherwise
        """
        try:
            if self._is_redis_available():
                self._client.flushdb()
            else:
                self._memory_cache.clear()
            return True
        except Exception as e:
            logger.error(f"Cache clear error: {e}")
            return False
    
    def get_memory_fallback_stats(self) -> Dict[str, int]:
        """Get statistics about memory fallback cache.
        
        Returns:
            Dictionary with cache statistics
        """
        return {
            "memory_keys": len(self._memory_cache),
            "redis_connected": self._is_redis_available()
        }
