"""Tests for RedisCache and cache serialization."""

import sys
import os
import json
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'src')))

from cache import RedisCache

class TestRedisCache:
    
    @patch.dict('sys.modules', {'redis': MagicMock()})
    def test_init_redis(self):
        import redis
        mock_client = MagicMock()
        redis.Redis.return_value = mock_client
        
        cache = RedisCache(host="test_host")
        redis.Redis.assert_called_with(host="test_host", port=6379, db=0, password=None, decode_responses=True)
        assert cache._hits == 0
        
    @patch.dict('sys.modules', {'redis': MagicMock()})
    def test_get_miss(self):
        import redis
        mock_client = MagicMock()
        mock_client.get.return_value = None
        redis.Redis.return_value = mock_client
        
        cache = RedisCache()
        assert cache.get("key1") is None
        assert cache._misses == 1
        
    @patch.dict('sys.modules', {'redis': MagicMock()})
    def test_get_hit_with_deserialization(self):
        import redis
        mock_client = MagicMock()
        mock_client.get.return_value = '{"foo": "bar"}'
        redis.Redis.return_value = mock_client
        
        cache = RedisCache()
        result = cache.get("key1")
        
        assert result == {"foo": "bar"}
        assert cache._hits == 1
        
    @patch.dict('sys.modules', {'redis': MagicMock()})
    def test_set_with_serialization(self):
        import redis
        mock_client = MagicMock()
        redis.Redis.return_value = mock_client
        
        cache = RedisCache()
        cache.set("key1", {"foo": "bar"}, 3600)
        
        mock_client.setex.assert_called_with("key1", 3600, '{"foo": "bar"}')
        
    @patch.dict('sys.modules', {'redis': MagicMock()})
    def test_delete(self):
        import redis
        mock_client = MagicMock()
        mock_client.delete.return_value = 1
        redis.Redis.return_value = mock_client
        
        cache = RedisCache()
        assert cache.delete("key1") is True
        mock_client.delete.assert_called_with("key1")
