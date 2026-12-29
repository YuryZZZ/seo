"""
Slug Automator (A1)
Generates URL-friendly slugs from titles.
"""
import re
import unicodedata
from typing import Dict, Any, Optional
from dataclasses import dataclass, field


@dataclass
class SlugResult:
    """Result of slug generation."""
    slug: str
    original_title: str
    truncated: bool = False
    word_count: int = 0


class SlugAutomator:
    """
    A1: Slug Automator
    
    Generates URL-friendly slugs from post titles.
    - Converts to lowercase
    - Replaces spaces and special chars with hyphens
    - Removes non-alphanumeric characters
    - Maximum 75 characters
    - Removes common stop words
    """
    
    # Common English stop words to remove from slugs
    STOP_WORDS = frozenset([
        'a', 'an', 'the', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for',
        'of', 'with', 'by', 'from', 'as', 'is', 'was', 'are', 'were', 'been',
        'be', 'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would',
        'could', 'should', 'may', 'might', 'must', 'shall', 'can', 'need'
    ])
    
    MAX_LENGTH = 75
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """Initialize the slug automator."""
        self.config = config or {}
        self.remove_stop_words = self.config.get('remove_stop_words', True)
        self.max_length = self.config.get('max_length', self.MAX_LENGTH)
    
    def _normalize_unicode(self, text: str) -> str:
        """Normalize unicode characters to ASCII equivalents."""
        # Normalize unicode characters
        normalized = unicodedata.normalize('NFKD', text)
        # Keep only ASCII characters
        ascii_text = normalized.encode('ASCII', 'ignore').decode('ASCII')
        return ascii_text
    
    def _clean_title(self, title: str) -> str:
        """Clean and prepare title for slug generation."""
        # Normalize unicode
        cleaned = self._normalize_unicode(title)
        # Convert to lowercase
        cleaned = cleaned.lower()
        # Remove HTML tags
        cleaned = re.sub(r'<[^>]+>', '', cleaned)
        # Remove special characters, keep alphanumeric and spaces
        cleaned = re.sub(r'[^a-z0-9\s-]', '', cleaned)
        # Replace multiple spaces with single space
        cleaned = re.sub(r'\s+', ' ', cleaned)
        return cleaned.strip()
    
    def _remove_stop_words(self, words: list) -> list:
        """Remove stop words from word list."""
        if not self.remove_stop_words:
            return words
        return [w for w in words if w not in self.STOP_WORDS]
    
    def _truncate_slug(self, slug: str, max_length: int) -> tuple:
        """Truncate slug to max length, preferring word boundaries."""
        if len(slug) <= max_length:
            return slug, False
        
        # Try to truncate at word boundary
        truncated = slug[:max_length]
        last_hyphen = truncated.rfind('-')
        
        if last_hyphen > max_length // 2:
            truncated = truncated[:last_hyphen]
        else:
            truncated = truncated.rstrip('-')
        
        return truncated, True
    
    def run(self, title: str, **kwargs) -> SlugResult:
        """
        Generate a URL-friendly slug from a title.
        
        Args:
            title: The post title to convert to a slug
            **kwargs: Additional options (max_length, remove_stop_words)
            
        Returns:
            SlugResult with generated slug and metadata
        """
        if not title:
            return SlugResult(
                slug="",
                original_title=title or "",
                truncated=False,
                word_count=0
            )
        
        # Override config with kwargs
        max_length = kwargs.get('max_length', self.max_length)
        remove_stop = kwargs.get('remove_stop_words', self.remove_stop_words)
        
        # Clean the title
        cleaned = self._clean_title(title)
        
        # Split into words
        words = cleaned.split()
        
        # Remove stop words if configured
        if remove_stop:
            words = self._remove_stop_words(words)
        
        # Join with hyphens
        slug = '-'.join(words)
        
        # Remove consecutive hyphens
        slug = re.sub(r'-+', '-', slug)
        
        # Trim hyphens from ends
        slug = slug.strip('-')
        
        # Truncate if necessary
        slug, truncated = self._truncate_slug(slug, max_length)
        
        return SlugResult(
            slug=slug,
            original_title=title,
            truncated=truncated,
            word_count=len(words)
        )
    
    def __repr__(self) -> str:
        return f"SlugAutomator(max_length={self.max_length})"
