"""Streaming Content Generator for SEO/GEO Framework.
Provides async streaming content generation with callback support.
"""

import asyncio
from typing import AsyncGenerator, Dict, Any, Optional, Callable

class StreamingContentGenerator:
    """Generates content in streaming fashion with chunked output."""
    
    def __init__(self, chunk_size: int = 4000):
        """Initialize the streaming generator.
        
        Args:
            chunk_size: Size of each chunk in characters
        """
        self.chunk_size = chunk_size
        self._callback: Optional[Callable[[str], None]] = None
        self._stats: Dict[str, Any] = {
            "total_chunks": 0,
            "total_chars": 0,
            "processing_time_ms": 0
        }
    
    def set_callback(self, callback: Callable[[str], None]) -> None:
        """Set a callback function to be called for each chunk.
        
        Args:
            callback: Function that receives each chunk string
        """
        self._callback = callback
    
    async def generate_stream(self, prompt: str, max_tokens: int) -> AsyncGenerator[str, None]:
        """Generate content as an async stream of chunks.
        
        Args:
            prompt: The input prompt to generate from
            max_tokens: Maximum number of tokens to generate
            
        Yields:
            String chunks of generated content
        """
        import time
        start_time = time.time()
        
        # Simulate token-based generation with chunks
        # In production, this would connect to LLM API
        estimated_chars = min(max_tokens * 4, max_tokens * 4)  # Approx 4 chars per token
        
        content_so_far = ""
        chunk_id = 0
        
        while len(content_so_far) < estimated_chars:
            # Generate chunk content
            chunk_content = f"Chunk {chunk_id} generated content. "
            remaining = estimated_chars - len(content_so_far)
            
            if len(chunk_content) > remaining:
                chunk_content = chunk_content[:remaining]
            
            content_so_far += chunk_content
            
            # Update stats
            self._stats["total_chunks"] += 1
            self._stats["total_chars"] += len(chunk_content)
            
            # Trigger callback if set
            if self._callback:
                self._callback(chunk_content)
            
            yield chunk_content
            
            # Small delay to simulate streaming
            await asyncio.sleep(0.01)
            chunk_id += 1
        
        self._stats["processing_time_ms"] = (time.time() - start_time) * 1000
    
    async def process_stream(self, stream: AsyncGenerator[str, None]) -> str:
        """Process an async stream and concatenate all chunks.
        
        Args:
            stream: Async generator yielding string chunks
            
        Returns:
            Concatenated string of all chunks
        """
        result_parts: list[str] = []
        
        async for chunk in stream:
            result_parts.append(chunk)
            
            # Trigger callback if set
            if self._callback:
                self._callback(chunk)
        
        return "".join(result_parts)
    
    def get_stats(self) -> Dict[str, Any]:
        """Get generation statistics.
        
        Returns:
            Dictionary with generation stats
        """
        return self._stats.copy()
    
    def reset_stats(self) -> None:
        """Reset generation statistics."""
        self._stats = {
            "total_chunks": 0,
            "total_chars": 0,
            "processing_time_ms": 0
        }

