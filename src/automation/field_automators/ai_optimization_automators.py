"""
AI Optimization Automators (Section E)
E1-E17 automators for GEO/AI search optimization field generation
Optimizes content for LLM readability and entity recognition
"""

from abc import abstractmethod
from typing import Dict, List, Optional, Any
import re
from .base_automator import BaseAutomator


class LLMClarityAutomator(BaseAutomator):
    """
    E1: LLM Clarity Score Automator
    
    Analyzes content clarity for LLM comprehension.
    Calculates readability metrics optimized for AI parsing.
    """
    
    def __init__(self, config: dict = None):
        super().__init__()
        self.name = "LLMClarityAutomator"
        self.config = config or {}
    
    def automate(self, row_data: dict) -> dict:
        """
        Calculate LLM clarity score based on sentence structure.
        
        Args:
            row_data: Dictionary containing 'post_content' key
            
        Returns:
            Dictionary with clarity score and readability grade
        """
        content = row_data.get('post_content', '')
        
        if not content or not content.strip():
            return {
                'llm_clarity_score': 0.0,
                'readability_grade': 'no_content'
            }
        
        # Split content into sentences
        sentences = re.split(r'[.!?]+', content)
        sentences = [s.strip() for s in sentences if s.strip()]
        
        if not sentences:
            return {
                'llm_clarity_score': 0.0,
                'readability_grade': 'no_sentences'
            }
        
        # Calculate average sentence length
        word_counts = [len(s.split()) for s in sentences]
        avg_len = sum(word_counts) / max(len(sentences), 1)
        
        # Optimal sentence length for LLM comprehension: 15-20 words
        # Score decreases for very short (< 10) or very long (> 30) sentences
        if avg_len <= 15:
            score = max(0, min(1, avg_len / 15))
        elif avg_len <= 25:
            score = 1.0  # Optimal range
        else:
            score = max(0, min(1, 1 - (avg_len - 25) / 30))
        
        # Determine readability grade
        if score >= 0.8:
            grade = 'excellent'
        elif score >= 0.7:
            grade = 'good'
        elif score >= 0.5:
            grade = 'needs_improvement'
        else:
            grade = 'poor'
        
        return {
            'llm_clarity_score': round(score, 3),
            'readability_grade': grade,
            'avg_sentence_length': round(avg_len, 1),
            'sentence_count': len(sentences)
        }


class EntityDensityAutomator(BaseAutomator):
    """
    E2: Entity Density Automator
    
    Measures entity density for AI/LLM recognition.
    Extracts named entities and calculates density metrics.
    """
    
    def __init__(self, config: dict = None):
        super().__init__()
        self.name = "EntityDensityAutomator"
        self.config = config or {}
        # Common words to exclude from entity detection
        self.stop_words = {
            'The', 'A', 'An', 'This', 'That', 'These', 'Those',
            'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday',
            'January', 'February', 'March', 'April', 'May', 'June',
            'July', 'August', 'September', 'October', 'November', 'December'
        }
    
    def automate(self, row_data: dict) -> dict:
        """
        Calculate entity density score and extract primary entities.
        
        Args:
            row_data: Dictionary containing 'post_content' key
            
        Returns:
            Dictionary with entity density score and primary entities
        """
        content = row_data.get('post_content', '')
        
        if not content or not content.strip():
            return {
                'entity_density_score': 0.0,
                'primary_entities': [],
                'entity_count': 0
            }
        
        # Extract entities (capitalized phrases of 1-4 words)
        entities = re.findall(r'\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3}\b', content)
        
        # Filter out stop words and count occurrences
        entity_counts = {}
        for entity in entities:
            if entity not in self.stop_words and len(entity) > 2:
                entity_counts[entity] = entity_counts.get(entity, 0) + 1
        
        # Sort by frequency
        sorted_entities = sorted(entity_counts.items(), key=lambda x: x[1], reverse=True)
        unique_entities = [e[0] for e in sorted_entities[:10]]
        
        # Calculate word count
        words = content.split()
        word_count = max(len(words), 1)
        
        # Calculate density (entities per 100 words)
        total_entities = len(entities)
        density = (total_entities / word_count) * 100
        
        # Normalize score (optimal density: 5-15 entities per 100 words)
        if density < 3:
            score = density / 3 * 0.5
        elif density <= 15:
            score = 0.5 + (density - 3) / 12 * 0.5
        else:
            score = max(0.3, 1.0 - (density - 15) / 20)
        
        return {
            'entity_density_score': round(min(score, 1.0), 3),
            'primary_entities': unique_entities,
            'entity_count': total_entities,
            'unique_entity_count': len(entity_counts),
            'density_per_100_words': round(density, 2)
        }
