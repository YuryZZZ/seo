"""
Base Validator Module for SEO/GEO Framework

Provides abstract base class and common data structures for all validators.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Dict, Any, Optional


class ValidationLevel(Enum):
    """Severity level of validation results."""
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass
class ValidationResult:
    """Standard result structure for all validation operations."""
    is_valid: bool
    score: float  # 0.0 to 1.0
    issues: List[str] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)
    level: ValidationLevel = ValidationLevel.INFO
    details: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert result to dictionary format."""
        return {
            "is_valid": self.is_valid,
            "score": self.score,
            "issues": self.issues,
            "recommendations": self.recommendations,
            "level": self.level.value,
            "details": self.details
        }
    
    def add_issue(self, issue: str, level: ValidationLevel = None) -> None:
        """Add an issue with optional level override."""
        self.issues.append(issue)
        if level and level.value > self.level.value:
            self.level = level
    
    def add_recommendation(self, recommendation: str) -> None:
        """Add a recommendation."""
        self.recommendations.append(recommendation)


class BaseValidator(ABC):
    """Abstract base class for all SEO validators."""
    
    name: str = "base_validator"
    category: str = "general"
    weight: float = 1.0
    
    @abstractmethod
    def validate(self, data: Any) -> ValidationResult:
        """
        Validate the provided data.
        
        Args:
            data: Input data to validate
            
        Returns:
            ValidationResult with score, issues, and recommendations
        """
        pass
    
    @abstractmethod
    def score(self, data: Any) -> float:
        """
        Calculate a score for the provided data.
        
        Args:
            data: Input data to score
            
        Returns:
            Float score between 0.0 and 1.0
        """
        pass
    
    @abstractmethod
    def get_recommendations(self, data: Any) -> List[str]:
        """
        Generate recommendations for improvement.
        
        Args:
            data: Input data to analyze
            
        Returns:
            List of actionable recommendations
        """
        pass
    
    def run(self, data: Any) -> ValidationResult:
        """
        Execute full validation and return comprehensive result.
        
        Args:
            data: Input data to validate
            
        Returns:
            Complete ValidationResult
        """
        result = self.validate(data)
        if not result.recommendations:
            result.recommendations = self.get_recommendations(data)
        return result
    
    def _clamp_score(self, score: float) -> float:
        """Ensure score is within valid range."""
        return max(0.0, min(1.0, score))
