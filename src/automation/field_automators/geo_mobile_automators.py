"""
GEO/Mobile Automators (Section E - Mobile & Local Optimization)
E14-E16 automators for mobile readability, local intent, and geo-targeting

Classes:
- MobileReadabilityAutomator: Analyzes content for mobile readability
- LocalIntentAutomator: Detects local search intent signals
- GeoTargetingAutomator: Extracts geographic targeting terms
"""

from abc import abstractmethod
from typing import Dict, List, Optional, Any
import re
from .base_automator import BaseAutomator


class MobileReadabilityAutomator(BaseAutomator):
    """
    E14: Mobile Readability Automator
    
    Analyzes content structure for mobile readability optimization.
    Evaluates sentence length, paragraph structure, and readability metrics.
    """
    
    def __init__(self, config: dict = None):
        super().__init__()
        self.name = "MobileReadabilityAutomator"
        self.config = config or {}
    
    def automate(self, row_data: dict) -> dict:
        """
        Calculate mobile readability metrics from content.
        
        Args:
            row_data: Dictionary containing 'post_content' key
            
        Returns:
            Dictionary with mobile_readability_score and short_sentence_ratio
        """
        content = row_data.get('post_content', '')
        
        # Split into sentences
        sentences = re.split(r'[.!?]+', content)
        sentences = [s.strip() for s in sentences if s.strip()]
        
        if not sentences:
            return {
                'mobile_readability_score': 0.0,
                'short_sentence_ratio': 0.0,
                'total_sentences': 0,
                'avg_sentence_length': 0.0
            }
        
        # Calculate short sentence ratio (< 15 words is ideal for mobile)
        short_sentences = [s for s in sentences if len(s.split()) < 15]
        short_ratio = len(short_sentences) / len(sentences)
        
        # Calculate average sentence length
        total_words = sum(len(s.split()) for s in sentences)
        avg_length = total_words / len(sentences)
        
        # Mobile readability score based on short sentence ratio
        # Higher ratio of short sentences = better mobile readability
        readability_score = short_ratio
        
        return {
            'mobile_readability_score': round(readability_score, 3),
            'short_sentence_ratio': round(short_ratio, 3),
            'total_sentences': len(sentences),
            'avg_sentence_length': round(avg_length, 1)
        }


class LocalIntentAutomator(BaseAutomator):
    """
    E15: Local Intent Automator
    
    Detects local search intent signals in content.
    Identifies location-based phrases and proximity indicators.
    """
    
    LOCAL_PATTERNS = [
        r'\bnear\s+(?:me|you|the|downtown|center|city)\b',
        r'\bin\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\b',
        r'\bat\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\b',
        r'\baround\s+(?:here|the area|town)\b',
        r'\b(?:closest|nearest|nearby)\b',
        r'\b(?:local|locally)\b',
        r'\b(?:serving|serves)\s+[A-Z][a-z]+\b',
        r'\blocated\s+(?:in|at|near)\b'
    ]
    
    def __init__(self, config: dict = None):
        super().__init__()
        self.name = "LocalIntentAutomator"
        self.config = config or {}
    
    def automate(self, row_data: dict) -> dict:
        """
        Detect local intent signals in content.
        
        Args:
            row_data: Dictionary containing 'post_content' key
            
        Returns:
            Dictionary with local_intent_score and local_keywords_found
        """
        content = row_data.get('post_content', '')
        content_lower = content.lower()
        
        # Find all local intent matches
        local_signals = []
        for pattern in self.LOCAL_PATTERNS:
            matches = re.findall(pattern, content, re.IGNORECASE)
            local_signals.extend(matches)
        
        # Remove duplicates while preserving order
        unique_signals = list(dict.fromkeys(local_signals))
        
        # Calculate local intent score (normalized to 0-1)
        # 5 or more signals = maximum score
        local_intent_score = min(len(unique_signals) / 5, 1.0)
        
        # Check for common local modifiers
        has_near_me = bool(re.search(r'near\s+me', content_lower))
        has_city_reference = bool(re.search(r'\bin\s+[A-Z][a-z]+', content))
        
        return {
            'local_intent_score': round(local_intent_score, 3),
            'local_keywords_found': unique_signals[:5],
            'local_signal_count': len(unique_signals),
            'has_near_me': has_near_me,
            'has_city_reference': has_city_reference
        }


class GeoTargetingAutomator(BaseAutomator):
    """
    E16: Geo Targeting Automator
    
    Extracts geographic targeting terms and regions from content.
    Identifies city, state, county, and regional references.
    """
    
    GEO_PATTERNS = [
        r'\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+City\b',
        r'\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+State\b',
        r'\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+County\b',
        r'\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+Region\b',
        r'\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+Area\b',
        r'\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+Metro\b',
        r'\b(?:in|near|serving|around)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b'
    ]
    
    US_STATES = {
        'Alabama', 'Alaska', 'Arizona', 'Arkansas', 'California', 'Colorado',
        'Connecticut', 'Delaware', 'Florida', 'Georgia', 'Hawaii', 'Idaho',
        'Illinois', 'Indiana', 'Iowa', 'Kansas', 'Kentucky', 'Louisiana',
        'Maine', 'Maryland', 'Massachusetts', 'Michigan', 'Minnesota',
        'Mississippi', 'Missouri', 'Montana', 'Nebraska', 'Nevada',
        'New Hampshire', 'New Jersey', 'New Mexico', 'New York',
        'North Carolina', 'North Dakota', 'Ohio', 'Oklahoma', 'Oregon',
        'Pennsylvania', 'Rhode Island', 'South Carolina', 'South Dakota',
        'Tennessee', 'Texas', 'Utah', 'Vermont', 'Virginia', 'Washington',
        'West Virginia', 'Wisconsin', 'Wyoming'
    }
    
    def __init__(self, config: dict = None):
        super().__init__()
        self.name = "GeoTargetingAutomator"
        self.config = config or {}
    
    def automate(self, row_data: dict) -> dict:
        """
        Extract geographic targeting terms from content.
        
        Args:
            row_data: Dictionary containing 'post_content' key
            
        Returns:
            Dictionary with geo_target_regions and geo_relevance_score
        """
        content = row_data.get('post_content', '')
        
        # Extract geo terms using patterns
        geo_terms = []
        for pattern in self.GEO_PATTERNS:
            matches = re.findall(pattern, content)
            geo_terms.extend(matches)
        
        # Also check for state names directly
        for state in self.US_STATES:
            if state in content:
                geo_terms.append(state)
        
        # Remove duplicates while preserving order
        unique_geo_terms = list(dict.fromkeys(geo_terms))
        
        # Calculate geo relevance score
        # 3 or more unique geo terms = maximum score
        geo_relevance_score = min(len(unique_geo_terms) / 3, 1.0)
        
        # Determine primary geo scope
        geo_scope = 'unknown'
        if any('City' in term or 'Metro' in term for term in unique_geo_terms):
            geo_scope = 'local'
        elif any('County' in term for term in unique_geo_terms):
            geo_scope = 'regional'
        elif any(state in unique_geo_terms for state in self.US_STATES):
            geo_scope = 'state'
        
        return {
            'geo_target_regions': unique_geo_terms[:5],
            'geo_relevance_score': round(geo_relevance_score, 3),
            'geo_term_count': len(unique_geo_terms),
            'geo_scope': geo_scope
        }
