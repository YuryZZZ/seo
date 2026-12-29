"""
Base Automator Class for SEO/GEO Framework
Provides common functionality for all automators
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
from enum import Enum
import re
import logging

logger = logging.getLogger(__name__)


class ValidationStatus(Enum):
    """Validation result status"""
    VALID = "valid"
    WARNING = "warning"
    ERROR = "error"
    SKIPPED = "skipped"


@dataclass
class ValidationResult:
    """Result of a validation operation"""
    status: ValidationStatus
    score: float = 0.0  # 0.0 to 1.0
    message: str = ""
    details: Dict[str, Any] = field(default_factory=dict)
    suggestions: List[str] = field(default_factory=list)
    
    @property
    def is_valid(self) -> bool:
        return self.status in [ValidationStatus.VALID, ValidationStatus.WARNING]


@dataclass
class GenerationResult:
    """Result of a generation operation"""
    content: str
    confidence: float = 0.0  # 0.0 to 1.0
    source: str = "ai"  # ai, template, fallback
    alternatives: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class EnrichmentResult:
    """Result of an enrichment operation"""
    original: str
    enriched: str
    improvements: List[str] = field(default_factory=list)
    score_before: float = 0.0
    score_after: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)


class BaseAutomator(ABC):
    """
    Abstract base class for all SEO automators.
    
    Each automator must implement:
    - validate(): Check if content meets SEO best practices
    - generate(): Create SEO-optimized content from scratch
    - enrich(): Improve existing content for better SEO
    """
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        self.name = self.__class__.__name__
        self._setup()
    
    def _setup(self) -> None:
        """Override for custom initialization logic"""
        pass
    
    @abstractmethod
    def validate(self, content: str, context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        """
        Validate content against SEO best practices.
        
        Args:
            content: The content to validate
            context: Additional context (keywords, competitors, etc.)
            
        Returns:
            ValidationResult with status, score, and suggestions
        """
        pass
    
    @abstractmethod
    def generate(self, context: Dict[str, Any]) -> GenerationResult:
        """
        Generate SEO-optimized content from scratch.
        
        Args:
            context: Required context (title, keywords, content, etc.)
            
        Returns:
            GenerationResult with generated content and metadata
        """
        pass
    
    @abstractmethod
    def enrich(self, content: str, context: Optional[Dict[str, Any]] = None) -> EnrichmentResult:
        """
        Enrich existing content for better SEO performance.
        
        Args:
            content: The existing content to enrich
            context: Additional context for enrichment
            
        Returns:
            EnrichmentResult with improved content and changes made
        """
        pass
    
    def _calculate_keyword_density(self, content: str, keyword: str) -> float:
        """Calculate keyword density in content"""
        if not content or not keyword:
            return 0.0
        words = content.lower().split()
        keyword_count = sum(1 for word in words if keyword.lower() in word)
        return keyword_count / len(words) if words else 0.0
    
    def _contains_keyword(self, content: str, keyword: str) -> bool:
        """Check if content contains keyword (case-insensitive)"""
        if not content or not keyword:
            return False
        return keyword.lower() in content.lower()
    
    def _count_chars(self, content: str) -> int:
        """Count characters in content"""
        return len(content) if content else 0
    
    def _count_words(self, content: str) -> int:
        """Count words in content"""
        return len(content.split()) if content else 0
    
    def _truncate_to_length(self, content: str, max_length: int, suffix: str = "...") -> str:
        """Truncate content to max length, adding suffix if truncated"""
        if not content or len(content) <= max_length:
            return content
        return content[:max_length - len(suffix)].rsplit(' ', 1)[0] + suffix
    
    def _clean_text(self, text: str) -> str:
        """Clean text by removing extra whitespace and special chars"""
        if not text:
            return ""
        # Remove multiple spaces
        text = re.sub(r'\s+', ' ', text)
        # Remove leading/trailing whitespace
        text = text.strip()
        return text
    
    def _slugify(self, text: str) -> str:
        """Convert text to URL-safe slug"""
        if not text:
            return ""
        # Convert to lowercase
        slug = text.lower()
        # Replace non-alphanumeric chars with hyphens
        slug = re.sub(r'[^a-z0-9]+', '-', slug)
        # Remove leading/trailing hyphens
        slug = slug.strip('-')
        # Remove multiple hyphens
        slug = re.sub(r'-+', '-', slug)
        return slug
