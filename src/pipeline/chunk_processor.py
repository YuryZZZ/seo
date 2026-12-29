"""Chunk Processor for SEO/GEO Framework.
Handles text chunking with overlap, boundary optimization, and context management.
"""

import re
from dataclasses import dataclass
from typing import List, Optional, Tuple

@dataclass
class Chunk:
    """Represents a text chunk with metadata."""
    id: int
    content: str
    token_count: int
    overlap_with_previous: int

class ChunkProcessor:
    """Processes text into optimized chunks with overlap support."""
    
    def __init__(self, max_chunk_size: int = 4000, overlap: int = 400):
        """Initialize the chunk processor.
        
        Args:
            max_chunk_size: Maximum size of each chunk in characters
            overlap: Number of characters to overlap between chunks
        """
        self.max_chunk_size = max_chunk_size
        self.overlap = overlap
        self._boundary_chars = {".", "!", "?", "\n", ";"}
    
    def chunk_text(self, text: str) -> List[Chunk]:
        """Split text into chunks with overlap.
        
        Args:
            text: Input text to chunk
            
        Returns:
            List of Chunk objects
        """
        chunks: List[Chunk] = []
        text_length = len(text)
        start = 0
        chunk_id = 0
        
        while start < text_length:
            # Calculate end position
            end = min(start + self.max_chunk_size, text_length)
            
            # Optimize boundary if not at end of text
            if end < text_length:
                end = self._find_optimal_boundary(text, start, end)
            
            # Extract chunk content
            chunk_content = text[start:end].strip()
            
            # Calculate token count (approximation: 1 token ~ 4 chars)
            token_count = len(chunk_content) // 4
            
            # Calculate overlap with previous chunk
            overlap_size = 0
            if chunks and start > 0:
                overlap_size = min(self.overlap, len(chunk_content))
            
            chunk = Chunk(
                id=chunk_id,
                content=chunk_content,
                token_count=token_count,
                overlap_with_previous=overlap_size
            )
            chunks.append(chunk)
            
            # Move start position, accounting for overlap
            start = end - self.overlap if end < text_length else end
            chunk_id += 1
        
        return chunks
    
    def _find_optimal_boundary(self, text: str, start: int, end: int) -> int:
        """Find the best boundary point near the end of the chunk.
        
        Args:
            text: Full text
            start: Start position of current chunk
            end: Target end position
            
        Returns:
            Optimized end position
        """
        # Look for sentence boundaries within 50 chars of target end
        search_start = max(start, end - 50)
        search_text = text[search_start:end]
        
        # Find last sentence boundary
        for i in range(len(search_text) - 1, -1, -1):
            if search_text[i] in self._boundary_chars:
                return search_start + i + 1
        
        # Fallback to word boundary
        for i in range(len(search_text) - 1, -1, -1):
            if search_text[i].isspace():
                return search_start + i
        
        return end
    
    def merge_chunks(self, chunks: List[Chunk], max_size: int) -> List[Chunk]:
        """Merge smaller chunks into larger ones up to max_size.
        
        Args:
            chunks: List of chunks to merge
            max_size: Maximum size of merged chunks
            
        Returns:
            List of merged chunks
        """
        if not chunks:
            return []
        
        merged: List[Chunk] = []
        current_content = ""
        current_id = 0
        overlap = 0
        
        for i, chunk in enumerate(chunks):
            if len(current_content) + len(chunk.content) <= max_size:
                # Add to current merge
                if current_content:
                    current_content += " "
                current_content += chunk.content
                overlap = chunk.overlap_with_previous
            else:
                # Save current and start new
                if current_content:
                    merged.append(Chunk(
                        id=current_id,
                        content=current_content,
                        token_count=len(current_content) // 4,
                        overlap_with_previous=overlap
                    ))
                    current_id += 1
                
                current_content = chunk.content
                overlap = chunk.overlap_with_previous
        
        # Add final chunk
        if current_content:
            merged.append(Chunk(
                id=current_id,
                content=current_content,
                token_count=len(current_content) // 4,
                overlap_with_previous=overlap
            ))
        
        return merged
    
    def optimize_boundaries(self, text: str) -> List[int]:
        """Find optimal chunk boundary positions in text.
        
        Args:
            text: Input text
            
        Returns:
            List of boundary positions (end indices)
        """
        boundaries: List[int] = []
        length = len(text)
        pos = self.max_chunk_size
        
        while pos < length:
            # Find optimal boundary near position
            search_start = max(0, pos - 50)
            search_end = min(length, pos + 50)
            
            # Look for sentence end
            best_boundary = pos
            for i in range(pos, search_start, -1):
                if i < length and text[i - 1] in self._boundary_chars:
                    best_boundary = i
                    break
            
            boundaries.append(best_boundary)
            pos = best_boundary + self.max_chunk_size
        
        return boundaries
    
    def get_chunk_context(self, chunks: List[Chunk], index: int) -> str:
        """Get context around a specific chunk including overlaps.
        
        Args:
            chunks: List of all chunks
            index: Index of target chunk
            
        Returns:
            Context string with previous and current chunk
        """
        if not chunks or index < 0 or index >= len(chunks):
            return ""
        
        context_parts: List[str] = []
        
        # Add previous chunk overlap
        if index > 0:
            prev_chunk = chunks[index - 1]
            if prev_chunk.content:
                # Take last portion of previous chunk
                overlap_text = prev_chunk.content[-self.overlap:] if len(prev_chunk.content) > self.overlap else prev_chunk.content
                context_parts.append(f"[Previous: ...{overlap_text}]")
        
        # Add current chunk
        context_parts.append(chunks[index].content)
        
        # Add next chunk overlap
        if index < len(chunks) - 1:
            next_chunk = chunks[index + 1]
            if next_chunk.content:
                overlap_text = next_chunk.content[:self.overlap] if len(next_chunk.content) > self.overlap else next_chunk.content
                context_parts.append(f"[Next: {overlap_text}...]")
        
        return "\n".join(context_parts)
    
    def estimate_tokens(self, text: str) -> int:
        """Estimate token count for text.
        
        Args:
            text: Input text
            
        Returns:
            Estimated token count
        """
        # Simple estimation: ~4 chars per token
        return len(text) // 4


