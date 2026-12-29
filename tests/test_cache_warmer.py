"""Tests for CacheWarmer."""

import sys
import os
from unittest.mock import MagicMock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'src')))

from cache_warmer import CacheWarmer

class TestCacheWarmer:
    
    def test_register_and_warmup(self):
        mock_cache = MagicMock()
        warmer = CacheWarmer(mock_cache)
        
        # Register a successful task
        warmer.register_task("key1", lambda: "value1")
        
        # Register a failing task
        def failing_task():
            raise ValueError("Failed")
        warmer.register_task("key2", failing_task)
        
        results = warmer.warm_up()
        
        # Check results
        assert results["key1"] is True
        assert results["key2"] is False
        
        # Check cache operations
        mock_cache.set.assert_called_once_with("key1", "value1")
