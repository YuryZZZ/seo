"""Asynchronous file I/O and content processing utilities."""

import asyncio
from typing import Callable, Any, List, Dict
import os

class AsyncContentProcessor:
    """Handles async reading/writing and non-blocking execution of CPU-bound content tasks."""
    
    @staticmethod
    async def run_in_executor(func: Callable, *args: Any) -> Any:
        """Run a synchronous CPU-bound function in a thread pool.
        
        Useful for HTML parsing (BeautifulSoup) or heavy regex operations.
        
        Args:
            func: The synchronous function to execute
            *args: Arguments to pass to the function
            
        Returns:
            The result of the function
        """
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, func, *args)
        
    @staticmethod
    async def read_file_async(filepath: str, encoding: str = 'utf-8') -> str:
        """Read a file asynchronously.
        
        Args:
            filepath: Path to the file
            encoding: Text encoding
            
        Returns:
            File content as string
        """
        # Using run_in_executor instead of aiofiles to avoid adding another dependency
        def _read():
            with open(filepath, 'r', encoding=encoding) as f:
                return f.read()
                
        return await AsyncContentProcessor.run_in_executor(_read)
        
    @staticmethod
    async def write_file_async(filepath: str, content: str, encoding: str = 'utf-8') -> bool:
        """Write a file asynchronously.
        
        Args:
            filepath: Path to the file
            content: Content to write
            encoding: Text encoding
            
        Returns:
            True if successful
        """
        def _write():
            # Ensure directory exists
            os.makedirs(os.path.dirname(os.path.abspath(filepath)), exist_ok=True)
            with open(filepath, 'w', encoding=encoding) as f:
                f.write(content)
            return True
            
        return await AsyncContentProcessor.run_in_executor(_write)

    @staticmethod
    async def batch_process(items: List[Any], func: Callable, max_concurrent: int = 10) -> List[Any]:
        """Process a batch of items with concurrency limits.
        
        Args:
            items: List of items to process
            func: Async function to apply to each item
            max_concurrent: Maximum number of concurrent tasks
            
        Returns:
            List of results in the same order as items
        """
        semaphore = asyncio.Semaphore(max_concurrent)
        
        async def _process_item(item):
            async with semaphore:
                return await func(item)
                
        tasks = [_process_item(item) for item in items]
        return await asyncio.gather(*tasks, return_exceptions=True)
