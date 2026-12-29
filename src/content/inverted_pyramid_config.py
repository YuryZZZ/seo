"""Inverted Pyramid Configuration for SEO Content Structure.

Implements journalism's inverted pyramid adapted for modern SEO content,
with progressive disclosure and layer-based budgeting.
"""
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Optional, List, Dict, Any


class ContentLayer(Enum):
    """Three-tier inverted pyramid content layers."""
    BLUF = auto()           # Layer 1: The Lead/Answer (40-80 words)
    KEY_POINTS = auto()     # Layer 2: Supporting Points (150-300 words)
    BACKGROUND = auto()     # Layer 3: Deep Details (unlimited depth)
    
    def __str__(self) -> str:
        """Return human-readable layer name."""
        return {
            ContentLayer.BLUF: "BLUF (Bottom Line Up Front)",
            ContentLayer.KEY_POINTS: "Key Supporting Points",
            ContentLayer.BACKGROUND: "Background & Deep Details"
        }[self]
    
    @property
    def display_name(self) -> str:
        """Return display name for UI/reporting."""
        return {
            ContentLayer.BLUF: "BLUF",
            ContentLayer.KEY_POINTS: "Key Points",
            ContentLayer.BACKGROUND: "Background"
        }[self]


@dataclass
class LayerBudget:
    """Word and token budgets for a specific content layer."""
    min_words: int
    max_words: int
    min_tokens: int
    max_tokens: int
    target_reading_time_seconds: int
    
    def validate_word_count(self, word_count: int) -> bool:
        """Check if word count falls within budget range."""
        return self.min_words <= word_count <= self.max_words
    
    def get_word_count_recommendation(self, word_count: int) -> str:
        """Get recommendation for word count adjustment."""
        if word_count < self.min_words:
            return f"Add {self.min_words - word_count} more words (minimum: {self.min_words})"
        elif word_count > self.max_words:
            return f"Reduce by {word_count - self.max_words} words (maximum: {self.max_words})"
        else:
            return f"Optimal range: {self.min_words}-{self.max_words} words"
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "min_words": self.min_words,
            "max_words": self.max_words,
            "min_tokens": self.min_tokens,
            "max_tokens": self.max_tokens,
            "target_reading_time_seconds": self.target_reading_time_seconds
        }


@dataclass
class InvertedPyramidConfig:
    """Configuration for inverted pyramid content structure.
    
    Implements journalism's inverted pyramid adapted for SEO:
    - Immediate value delivery (snippet optimization)
    - Progressive disclosure for depth
    - Scanning-friendly structure
    """
    # Layer budgets based on industry-leading standards
    bluf_budget: LayerBudget = field(default_factory=lambda: LayerBudget(
        min_words=40,
        max_words=80,
        min_tokens=55,
        max_tokens=110,
        target_reading_time_seconds=20
    ))
    
    key_points_budget: LayerBudget = field(default_factory=lambda: LayerBudget(
        min_words=150,
        max_words=300,
        min_tokens=200,
        max_tokens=400,
        target_reading_time_seconds=60
    ))
    
    background_budget: LayerBudget = field(default_factory=lambda: LayerBudget(
        min_words=0,
        max_words=2000,
        min_tokens=0,
        max_tokens=3000,
        target_reading_time_seconds=300
    ))
    
    # Page structure settings
    min_page_words: int = 2000
    optimal_page_words: int = 4000
    max_page_words: int = 10000
    
    min_h2_sections: int = 5
    optimal_h2_sections: int = 8
    max_h2_sections: int = 15
    
    # Each H2 section word count
    h2_section_min_words: int = 300
    h2_section_max_words: int = 600
    h2_section_optimal_words: int = 400
    
    # Progressive disclosure settings
    scan_friendly_ratio: float = 0.3  # 30% of content should be scannable (BLUF + Key Points)
    content_depth_ratio: float = 0.7  # 70% should be detailed content (Background)
    
    # Snippet optimization
    snippet_min_chars: int = 155
    snippet_max_chars: int = 160
    snippet_optimal_chars: int = 158
    
    def get_budget_for_layer(self, layer: ContentLayer) -> LayerBudget:
        """Get the budget configuration for a specific content layer."""
        mapping = {
            ContentLayer.BLUF: self.bluf_budget,
            ContentLayer.KEY_POINTS: self.key_points_budget,
            ContentLayer.BACKGROUND: self.background_budget
        }
        return mapping[layer]
    
    def validate_page_structure(self, total_words: int, h2_count: int) -> Dict[str, Any]:
        """Validate overall page structure against inverted pyramid standards."""
        issues = []
        recommendations = []
        
        # Validate total word count
        if total_words < self.min_page_words:
            issues.append(f"Page too short: {total_words} words (minimum: {self.min_page_words})")
            recommendations.append(f"Add {self.min_page_words - total_words} more words")
        elif total_words > self.max_page_words:
            issues.append(f"Page too long: {total_words} words (maximum: {self.max_page_words})")
            recommendations.append(f"Consider splitting content or reducing by {total_words - self.max_page_words} words")
        
        # Validate H2 section count
        if h2_count < self.min_h2_sections:
            issues.append(f"Insufficient H2 sections: {h2_count} (minimum: {self.min_h2_sections})")
            recommendations.append(f"Add {self.min_h2_sections - h2_count} more H2 sections")
        elif h2_count > self.max_h2_sections:
            issues.append(f"Too many H2 sections: {h2_count} (maximum: {self.max_h2_sections})")
            recommendations.append(f"Consider consolidating sections")
        
        return {
            "issues": issues,
            "recommendations": recommendations,
            "is_valid": len(issues) == 0,
            "optimal_word_count": self.optimal_page_words,
            "optimal_h2_sections": self.optimal_h2_sections
        }
    
    def calculate_layer_allocation(self, total_words: int) -> Dict[str, Any]:
        """Calculate optimal word allocation across layers."""
        bluf_range = (self.bluf_budget.min_words, self.bluf_budget.max_words)
        key_points_range = (self.key_points_budget.min_words, self.key_points_budget.max_words)
        
        # Calculate background allocation
        bluf_optimal = (bluf_range[0] + bluf_range[1]) // 2
        key_points_optimal = (key_points_range[0] + key_points_range[1]) // 2
        background_allocation = total_words - bluf_optimal - key_points_optimal
        
        if background_allocation < 0:
            background_allocation = self.background_budget.min_words
        
        return {
            "bluf": {
                "min": bluf_range[0],
                "max": bluf_range[1],
                "optimal": bluf_optimal
            },
            "key_points": {
                "min": key_points_range[0],
                "max": key_points_range[1],
                "optimal": key_points_optimal
            },
            "background": {
                "min": self.background_budget.min_words,
                "max": min(background_allocation, self.background_budget.max_words),
                "optimal": background_allocation
            }
        }
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert configuration to dictionary for serialization."""
        return {
            "bluf_budget": self.bluf_budget.to_dict(),
            "key_points_budget": self.key_points_budget.to_dict(),
            "background_budget": self.background_budget.to_dict(),
            "min_page_words": self.min_page_words,
            "optimal_page_words": self.optimal_page_words,
            "max_page_words": self.max_page_words,
            "min_h2_sections": self.min_h2_sections,
            "optimal_h2_sections": self.optimal_h2_sections,
            "max_h2_sections": self.max_h2_sections,
            "h2_section_min_words": self.h2_section_min_words,
            "h2_section_max_words": self.h2_section_max_words,
            "h2_section_optimal_words": self.h2_section_optimal_words,
            "scan_friendly_ratio": self.scan_friendly_ratio,
            "content_depth_ratio": self.content_depth_ratio,
            "snippet_min_chars": self.snippet_min_chars,
            "snippet_max_chars": self.snippet_max_chars,
            "snippet_optimal_chars": self.snippet_optimal_chars
        }
