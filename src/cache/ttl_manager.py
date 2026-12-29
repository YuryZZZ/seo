"""TTL (Time-To-Live) Manager for SEO/GEO Framework.

Manages key expiration tracking and TTL refresh operations.
"""

from typing import Optional, List, Dict
import time
import logging

logger = logging.getLogger(__name__)

try:
    import redis
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False


class TTLManager:
    """Manages TTL (Time-To-Live) for cache keys.
    
    Tracks key expiration times and provides utilities for
    refreshing TTL and finding expiring keys.
    """
    
    def __init__(self, redis_client: Optional[Any] = None) -> None:
        """Initialize TTL manager.
        
        Args:
            redis_client: Optional Redis client instance
        """
        self._client = redis_client
        self._local_ttl: Dict[str, float] = {}
    
    def set_ttl(self, key: str, ttl_seconds: int) -> None:
        """Set or update TTL for a key.
        
        Args:
            key: Cache key
            ttl_seconds: TTL in seconds
        """
        if ttl_seconds <= 0:
            logger.warning(f"Invalid TTL value: {ttl_seconds}")
            return
        
        try:
            if self._client and REDIS_AVAILABLE:
                # Redis handles TTL natively via setex/expire
                self._client.expire(key, ttl_seconds)
            else:
                # Local tracking for memory fallback
                expiry_time = time.time() + ttl_seconds
                self._local_ttl[key] = expiry_time
        except Exception as e:
            logger.error(f"Error setting TTL for key '{key}': {e}")
    
    def get_ttl(self, key: str) -> Optional[int]:
        """Get remaining TTL for a key.
        
        Args:
            key: Cache key
            
        Returns:
            Remaining TTL in seconds, or None if key doesn't exist/has no TTL
        """
        try:
            if self._client and REDIS_AVAILABLE:
                ttl = self._client.ttl(key)
                return ttl if ttl > 0 else None
            else:
                if key in self._local_ttl:
                    remaining = int(self._local_ttl[key] - time.time())
                    return remaining if remaining > 0 else None
                return None
        except Exception as e:
            logger.error(f"Error getting TTL for key '{key}': {e}")
            return None
    
    def refresh_ttl(self, key: str, new_ttl: Optional[int] = None) -> bool:
        """Refresh TTL for an existing key.
        
        Args:
            key: Cache key
            new_ttl: New TTL in seconds (if None, uses existing TTL)
            
        Returns:
            True if successful, False if key doesn't exist
        """
        try:
            if self._client and REDIS_AVAILABLE:
                current_ttl = self._client.ttl(key)
                if current_ttl == -2:  # Key doesn't exist
                    return False
                
                ttl_to_set = new_ttl if new_ttl is not None else max(current_ttl, 0)
                if ttl_to_set > 0:
                    self._client.expire(key, ttl_to_set)
                return True
            else:
                if key not in self._local_ttl:
                    return False
                
                if new_ttl:
                    self._local_ttl[key] = time.time() + new_ttl
                # If no new_ttl specified, keep existing expiry
                return True
        except Exception as e:
            logger.error(f"Error refreshing TTL for key '{key}': {e}")
            return False
    
    def get_expiring_keys(self, within_seconds: int) -> List[str]:
        """Get keys that will expire within specified time window.
        
        Args:
            within_seconds: Time window in seconds
            
        Returns:
            List of keys expiring within the window
        """
        if within_seconds < 0:
            return []
        
        try:
            if self._client and REDIS_AVAILABLE:
                # For Redis, we'd need to scan all keys and check TTL
                # This is expensive, so we limit the scan
                expiring = []
                current_time = time.time()
                for key in self._client.scan_iter(count=1000):
                    ttl = self._client.ttl(key)
                    if 0 < ttl <= within_seconds:
                        expiring.append(key)
                return expiring
            else:
                threshold = time.time() + within_seconds
                return [
                    key for key, expiry in self._local_ttl.items()
                    if expiry <= threshold and expiry > time.time()
                ]
        except Exception as e:
            logger.error(f"Error getting expiring keys: {e}")
            return []
    
    def remove_expired_keys(self) -> int:
        """Remove tracking entries for expired keys.
        
        Returns:
            Number of keys removed
        """
        try:
            if self._client and REDIS_AVAILABLE:
                # Redis handles expiration automatically
                return 0
            else:
                current_time = time.time()
                expired = [
                    key for key, expiry in self._local_ttl.items()
                    if expiry <= current_time
                ]
                for key in expired:
                    del self._local_ttl[key]
                return len(expired)
        except Exception as e:
            logger.error(f"Error removing expired keys: {e}")
            return 0
    
    def get_all_tracked_keys(self) -> Dict[str, float]:
        """Get all locally tracked keys with their expiry times.
        
        Returns:
            Dictionary mapping keys to expiry timestamps
        """
        if self._client and REDIS_AVAILABLE:
            return {}
        return self._local_ttl.copy()
    
    def cleanup(self) -> None:
        """Clean up expired keys from local tracking."""
        self.remove_expired_keys()


# Import Any for type hint compatibility
from typing import Any
