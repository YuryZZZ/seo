"""
Base Automator Class for SEO/GEO Framework
Provides common functionality for all automators.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
from datetime import datetime, timezone
import json
import logging

logger = logging.getLogger(__name__)


@dataclass
class AutomatorResult:
    """Standard result object for all automators."""
    automator_name: str
    success: bool
    score: float = 0.0
    max_score: float = 100.0
    signals: Dict[str, Any] = field(default_factory=dict)
    recommendations: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    
    @property
    def normalized_score(self) -> float:
        """Return score as 0-100 normalized value."""
        return (self.score / self.max_score) * 100 if self.max_score > 0 else 0.0
    
    @property
    def grade(self) -> str:
        """Return letter grade based on normalized score."""
        ns = self.normalized_score
        if ns >= 90: return 'A'
        elif ns >= 80: return 'B'
        elif ns >= 70: return 'C'
        elif ns >= 60: return 'D'
        else: return 'F'
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            'automator_name': self.automator_name,
            'success': self.success,
            'score': self.score,
            'max_score': self.max_score,
            'normalized_score': self.normalized_score,
            'grade': self.grade,
            'signals': self.signals,
            'recommendations': self.recommendations,
            'metadata': self.metadata,
            'timestamp': self.timestamp
        }


class BaseAutomator(ABC):
    """Abstract base class for all SEO/GEO automators."""
    
    # Quality Rater Guidelines (QRG) signal weights
    QRG_WEIGHTS: Dict[str, float] = {}
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")
    
    @property
    @abstractmethod
    def name(self) -> str:
        """Return the automator name."""
        pass
    
    @property
    @abstractmethod
    def description(self) -> str:
        """Return the automator description."""
        pass
    
    @abstractmethod
    def analyze(self, content: Dict[str, Any]) -> AutomatorResult:
        """
        Analyze content and return results.
        
        Args:
            content: Dictionary containing content to analyze.
                     Expected keys vary by automator.
        
        Returns:
            AutomatorResult with analysis scores and recommendations.
        """
        pass
    
    def calculate_weighted_score(
        self, 
        signals: Dict[str, float],
        weights: Optional[Dict[str, float]] = None
    ) -> float:
        """
        Calculate weighted score from signals.
        
        Args:
            signals: Dictionary of signal_name -> score (0-100)
            weights: Optional custom weights (defaults to QRG_WEIGHTS)
        
        Returns:
            Weighted score (0-100)
        """
        weights = weights or self.QRG_WEIGHTS
        if not weights:
            # Equal weighting if no weights defined
            return sum(signals.values()) / len(signals) if signals else 0.0
        
        total_weight = sum(weights.values())
        weighted_sum = sum(
            signals.get(k, 0) * v 
            for k, v in weights.items()
        )
        return weighted_sum / total_weight if total_weight > 0 else 0.0
    
    def add_recommendation(
        self, 
        recommendations: List[str], 
        signal: str, 
        score: float,
        threshold: float = 60.0
    ) -> List[str]:
        """Add recommendation if score below threshold."""
        if score < threshold:
            recommendations.append(f"Improve {signal}: current score {score:.1f}/100")
        return recommendations
    
    def validate_content(self, content: Dict[str, Any], required_keys: List[str]) -> bool:
        """Validate that content has required keys."""
        return all(k in content for k in required_keys)
