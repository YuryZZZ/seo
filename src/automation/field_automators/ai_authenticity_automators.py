"""
AI Authenticity Automators (Section K)
K1-K3 automators for AI content detection and humanization.
Each automator follows BaseAutomator interface and implements
the automate() method for field generation and validation.
"""

from typing import Dict, Any, List
import re
from collections import Counter
from .base_automator import BaseAutomator


class HumanVsAIContentDetector(BaseAutomator):
    """
    K1: Human vs AI Content Detector
    
    Analyzes content to detect AI-generated patterns.
    Uses sentence length variance and other heuristics.
    """
    
    def __init__(self, config: dict = None):
        super().__init__()
        self.config = config or {}
    
    def automate(self, data: dict) -> dict:
        """
        Detect AI-generated content patterns.
        
        Args:
            data: Dictionary containing 'post_content' key with text to analyze
            
        Returns:
            Dictionary with 'ai_detection_score' (0-1, higher = more AI-like)
            and 'variance' (sentence length variance)
        """
        content = data.get('post_content', '')
        
        if not content or not content.strip():
            return {
                'ai_detection_score': 0.0,
                'variance': 0.0,
                'sentence_count': 0
            }
        
        # Split into sentences
        sentences = re.split(r'[.!?]+', content)
        sentences = [s.strip() for s in sentences if s.strip()]
        
        if not sentences:
            return {
                'ai_detection_score': 0.0,
                'variance': 0.0,
                'sentence_count': 0
            }
        
        # Calculate sentence length variance
        sentence_lengths = [len(s.split()) for s in sentences]
        
        if len(sentence_lengths) > 1:
            mean_length = sum(sentence_lengths) / len(sentence_lengths)
            variance = sum((l - mean_length) ** 2 for l in sentence_lengths) / len(sentence_lengths)
            # Normalize variance to 0-1 range
            normalized_variance = min(variance / 100, 1.0)
        else:
            normalized_variance = 0.0
        
        # AI content tends to have lower variance (more uniform structure)
        # Higher variance = more human-like
        ai_detection_score = 1.0 - normalized_variance
        
        return {
            'ai_detection_score': round(ai_detection_score, 3),
            'variance': round(normalized_variance, 3),
            'sentence_count': len(sentences),
            'avg_sentence_length': round(sum(sentence_lengths) / len(sentence_lengths), 1) if sentence_lengths else 0
        }


class AuthenticityScorer(BaseAutomator):
    """
    K2: Authenticity Scorer
    
    Scores content authenticity based on AI detection results
    and other quality metrics.
    """
    
    def __init__(self, config: dict = None):
        super().__init__()
        self.config = config or {}
    
    def automate(self, data: dict) -> dict:
        """
        Calculate authenticity score.
        
        Args:
            data: Dictionary containing 'ai_detection_score' and optionally
                  other content metrics
                  
        Returns:
            Dictionary with 'authenticity_score' (0-1, higher = more authentic)
            and 'level' (low/medium/high)
        """
        ai_score = data.get('ai_detection_score', 0.5)
        
        # Authenticity is inverse of AI detection score
        authenticity_score = 1.0 - ai_score
        
        # Determine authenticity level
        if authenticity_score >= 0.7:
            level = 'high'
        elif authenticity_score >= 0.4:
            level = 'medium'
        else:
            level = 'low'
        
        # Additional factors
        factors = []
        
        if ai_score > 0.7:
            factors.append('high_ai_patterns')
        elif ai_score > 0.4:
            factors.append('moderate_ai_patterns')
        else:
            factors.append('low_ai_patterns')
        
        if data.get('has_personal_anecdotes'):
            authenticity_score = min(1.0, authenticity_score + 0.1)
            factors.append('personal_content')
        
        if data.get('has_emotional_language'):
            authenticity_score = min(1.0, authenticity_score + 0.05)
            factors.append('emotional_language')
        
        return {
            'authenticity_score': round(authenticity_score, 3),
            'level': level,
            'factors': factors,
            'ai_detection_score': ai_score
        }


class HumanizationSuggester(BaseAutomator):
    """
    K3: Humanization Suggester
    
    Provides suggestions for making AI-generated content more human-like.
    """
    
    def __init__(self, config: dict = None):
        super().__init__()
        self.config = config or {}
        
        # Predefined suggestion templates
        self.suggestion_templates = {
            'structure': [
                'Vary sentence structure - mix short and long sentences',
                'Add transitional phrases between paragraphs',
                'Use conversational connectors like "you know" or "honestly"'
            ],
            'personal': [
                'Add personal anecdotes or experiences',
                'Include first-person perspective where appropriate',
                'Share opinions or subjective takes on the topic'
            ],
            'emotion': [
                'Add emotional language and express feelings',
                'Use rhetorical questions to engage readers',
                'Include humor or wit where appropriate'
            ],
            'imperfection': [
                'Include minor imperfections or casual language',
                'Avoid overly perfect grammar in conversational sections',
                'Add filler words occasionally for natural flow'
            ]
        }
    
    def automate(self, data: dict) -> dict:
        """
        Generate humanization suggestions.
        
        Args:
            data: Dictionary containing 'ai_detection_score' and optionally
                  content analysis results
                  
        Returns:
            Dictionary with 'suggestions' list and 'priority' level
        """
        ai_score = data.get('ai_detection_score', 0.5)
        
        suggestions = []
        priority = 'low'
        
        if ai_score > 0.7:
            # High AI detection - need significant humanization
            priority = 'high'
            suggestions.extend(self.suggestion_templates['structure'][:2])
            suggestions.extend(self.suggestion_templates['personal'][:2])
            suggestions.extend(self.suggestion_templates['emotion'][:1])
            
        elif ai_score > 0.4:
            # Moderate AI detection - some humanization needed
            priority = 'medium'
            suggestions.extend(self.suggestion_templates['structure'][:1])
            suggestions.extend(self.suggestion_templates['personal'][:1])
            suggestions.extend(self.suggestion_templates['imperfection'][:1])
            
        else:
            # Low AI detection - minimal suggestions
            priority = 'low'
            suggestions.extend(self.suggestion_templates['personal'][:1])
        
        # Add specific suggestions based on content analysis
        if data.get('uniform_sentence_lengths'):
            suggestions.append('Break up uniform sentence patterns')
        
        if data.get('lacks_first_person'):
            suggestions.append('Add first-person perspective in key sections')
        
        if data.get('no_rhetorical_questions'):
            suggestions.append('Include rhetorical questions to engage readers')
        
        return {
            'suggestions': suggestions,
            'priority': priority,
            'ai_detection_score': ai_score,
            'suggestion_count': len(suggestions)
        }
