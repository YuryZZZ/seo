"""Base automator interface for SEO/GEO field generators."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, Any, Optional, List
import re


@dataclass
class AutomatorResult:
    """Standard result structure for all field automators."""
    field_name: str
    field_value: Any
    confidence_score: float  # 0.0 to 1.0
    reasoning: str
    metadata: Dict[str, Any]
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "field_name": self.field_name,
            "field_value": self.field_value,
            "confidence_score": self.confidence_score,
            "reasoning": self.reasoning,
            "metadata": self.metadata
        }


class BaseAutomator(ABC):
    """Abstract base class for all SEO field automators."""
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        self.min_confidence = self.config.get("min_confidence", 0.7)
    
    @abstractmethod
    def generate(self, content: str, context: Dict[str, Any]) -> AutomatorResult:
        """Generate field value from content and context."""
        pass
    
    @abstractmethod
    def validate(self, value: Any) -> bool:
        """Validate generated value meets field requirements."""
        pass
    
    def calculate_confidence(self, checks: List[bool], weights: Optional[List[float]] = None) -> float:
        """Calculate weighted confidence score from validation checks."""
        if not checks:
            return 0.0
        
        if weights is None:
            weights = [1.0] * len(checks)
        
        weighted_sum = sum(c * w for c, w in zip(checks, weights))
        total_weight = sum(weights)
        
        return round(weighted_sum / total_weight, 3) if total_weight > 0 else 0.0
    
    def truncate_text(self, text: str, max_length: int, suffix: str = "...") -> str:
        """Truncate text to max_length preserving whole words."""
        if len(text) <= max_length:
            return text
        
        truncated = text[:max_length - len(suffix)].rsplit(' ', 1)[0]
        return truncated + suffix
    
    def count_words(self, text: str) -> int:
        """Count words in text."""
        return len(re.findall(r'\b\w+\b', text))
    
    def extract_keywords(self, text: str, min_length: int = 3) -> List[str]:
        """Extract potential keywords from text."""
        words = re.findall(r'\b[a-zA-Z]{' + str(min_length) + r',}\b', text.lower())
        stopwords = {'the', 'and', 'for', 'are', 'with', 'they', 'this', 'that', 'have', 'from'}
        return [w for w in words if w not in stopwords]
