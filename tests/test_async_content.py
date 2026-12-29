"""Tests for AsyncContentProcessor."""

import sys
import os
import tempfile
import asyncio
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'src')))

from async_content import AsyncContentProcessor

class TestAsyncContentProcessor:
    
    @pytest.mark.asyncio
    async def test_file_io(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            file_path = os.path.join(temp_dir, "test.txt")
            
            # Write async
            success = await AsyncContentProcessor.write_file_async(file_path, "Hello Async")
            assert success is True
            
            # Read async
            content = await AsyncContentProcessor.read_file_async(file_path)
            assert content == "Hello Async"
            
    @pytest.mark.asyncio
    async def test_batch_process(self):
        async def dummy_task(item):
            await asyncio.sleep(0.01)
            return item * 2
            
        items = [1, 2, 3, 4, 5]
        results = await AsyncContentProcessor.batch_process(items, dummy_task, max_concurrent=2)
        
        assert results == [2, 4, 6, 8, 10]
