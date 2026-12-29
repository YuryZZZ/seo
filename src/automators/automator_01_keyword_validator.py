"""
Automator 01: KeywordValidator
Section A: Input/Intake Layer
Validates and normalizes focus keywords for SEO/GEO processing.
"""

import re
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
from enum import Enum

class KeywordIntent(Enum):
    INFORMATIONAL = "informational"
    NAVIGATIONAL = "navigational"
    COMMERCIAL = "commercial"
    TRANSACTIONAL = "transactional"

@dataclass
class KeywordValidationResult:
    original_keyword: str
    normalized_keyword: str
    is_valid: bool
    intent: Optional[KeywordIntent]
    search_volume_estimate: Optional[int]
    difficulty_score: Optional[float]
    errors: List[str]
    suggestions: List[str]

class KeywordValidator:
    """
    Automator 01: Validates focus keywords for the SEO/GEO framework.
    Ensures keywords meet length requirements, identifies search intent,
    and provides normalization for downstream processing.
    """
    
    def __init__(self):
        self.min_length = 2
        self.max_length = 60
        self.common_stopwords = {
            'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for',
            'of', 'with', 'by', 'from', 'as', 'is', 'was', 'are', 'were', 'be',
            'been', 'being', 'have', 'has', 'had', 'do', 'does', 'did', 'will',
            'would', 'could', 'should', 'may', 'might', 'must', 'shall', 'can',
            'need', 'dare', 'ought', 'used', 'how', 'what', 'when', 'where', 'why'
        }
        
        self.intent_indicators = {
            KeywordIntent.INFORMATIONAL: ['how', 'what', 'why', 'who', 'where', 'when', 
                                          'guide', 'tutorial', 'learn', 'understand', 'tips'],
            KeywordIntent.NAVIGATIONAL: ['login', 'signin', 'website', 'official', 'homepage',
                                        'contact', 'about', 'support', 'help'],
            KeywordIntent.COMMERCIAL: ['best', 'top', 'review', 'compare', 'comparison',
                                      'vs', 'versus', 'features', 'pricing'],
            KeywordIntent.TRANSACTIONAL: ['buy', 'purchase', 'order', 'discount', 'deal',
                                         'coupon', 'price', 'cheap', 'free shipping', 'sale']
        }
    
    def validate(self, keyword: str, context: Optional[Dict] = None) -> KeywordValidationResult:
        """
        Validates a focus keyword and returns comprehensive analysis.
        
        Args:
            keyword: The raw keyword string to validate
            context: Optional context dictionary with additional metadata
            
        Returns:
            KeywordValidationResult with validation details
        """
        errors = []
        suggestions = []
        
        # Basic validation
        if not keyword or not isinstance(keyword, str):
            return KeywordValidationResult(
                original_keyword=str(keyword),
                normalized_keyword="",
                is_valid=False,
                intent=None,
                search_volume_estimate=None,
                difficulty_score=None,
                errors=["Keyword must be a non-empty string"],
                suggestions=["Provide a valid keyword string"]
            )
        
        # Strip and normalize
        normalized = keyword.strip().lower()
        
        # Length validation
        keyword_length = len(normalized)
        if keyword_length < self.min_length:
            errors.append(f"Keyword too short ({keyword_length} chars, min {self.min_length})")
        if keyword_length > self.max_length:
            errors.append(f"Keyword too long ({keyword_length} chars, max {self.max_length})")
            suggestions.append(f"Consider shortening to under {self.max_length} characters")
        
        # Detect special characters
        if re.search(r'[^\w\s\-]', normalized):
            errors.append("Keyword contains special characters that may affect matching")
            suggestions.append("Remove special characters except hyphens")
        
        # Detect intent
        detected_intent = self._detect_intent(normalized)
        
        # Estimate metrics (placeholder for API integration)
        search_volume = self._estimate_search_volume(normalized)
        difficulty = self._estimate_difficulty(normalized)
        
        # Generate suggestions
        if not self._has_sufficient_substantive_words(normalized):
            suggestions.append("Add more specific descriptive terms to improve targeting")
        
        if self._is_question_format(normalized):
            suggestions.append("Consider creating FAQ or featured snippet optimized content")
        
        is_valid = len(errors) == 0 or all(e.startswith("Keyword too") for e in errors)
        
        return KeywordValidationResult(
            original_keyword=keyword,
            normalized_keyword=normalized,
            is_valid=is_valid,
            intent=detected_intent,
            search_volume_estimate=search_volume,
            difficulty_score=difficulty,
            errors=errors,
            suggestions=suggestions
        )
    
    def _detect_intent(self, keyword: str) -> Optional[KeywordIntent]:
        """Detects search intent based on keyword patterns."""
        keyword_lower = keyword.lower()
        intent_scores = {intent: 0 for intent in KeywordIntent}
        
        for intent, indicators in self.intent_indicators.items():
            for indicator in indicators:
                if indicator in keyword_lower:
                    intent_scores[intent] += 1
        
        if max(intent_scores.values()) == 0:
            return None
        
        return max(intent_scores, key=intent_scores.get)
    
    def _estimate_search_volume(self, keyword: str) -> Optional[int]:
        """
        Estimates search volume based on keyword characteristics.
        In production, this would integrate with keyword APIs.
        """
        # Placeholder estimation logic
        base_volume = 1000
        
        # Long-tail keywords have lower volume
        word_count = len(keyword.split())
        if word_count > 4:
            base_volume = base_volume // (word_count - 2)
        
        # Question keywords typically have good volume
        if self._is_question_format(keyword):
            base_volume = int(base_volume * 1.2)
        
        return base_volume
    
    def _estimate_difficulty(self, keyword: str) -> Optional[float]:
        """
        Estimates keyword difficulty (0-100).
        Lower is easier to rank for.
        """
        difficulty = 50.0  # baseline
        
        # Long-tail is easier
        word_count = len(keyword.split())
        if word_count > 3:
            difficulty -= (word_count - 3) * 5
        
        # Branded terms are harder if not your brand
        if any(term in keyword for term in ['best', 'top', 'review']):
            difficulty += 15
        
        return max(0, min(100, difficulty))
    
    def _has_sufficient_substantive_words(self, keyword: str) -> bool:
        """Checks if keyword has enough meaningful words."""
        words = keyword.split()
        substantive_words = [w for w in words if w not in self.common_stopwords]
        return len(substantive_words) >= 2
    
    def _is_question_format(self, keyword: str) -> bool:
        """Detects if keyword is in question format."""
        question_starters = ['how', 'what', 'why', 'who', 'where', 'when', 'which']
        return any(keyword.lower().startswith(q) for q in question_starters)
    
    def batch_validate(self, keywords: List[str]) -> List[KeywordValidationResult]:
        """Validates multiple keywords efficiently."""
        return [self.validate(kw) for kw in keywords]

# Export for framework integration
__all__ = ['KeywordValidator', 'KeywordValidationResult', 'KeywordIntent']
