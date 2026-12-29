"""
AI Authenticity Score Automator (K1)
Calculates AI authenticity score based on statistical analysis.
"""

import re
import statistics
from dataclasses import dataclass, field
from typing import Dict, Any, List


@dataclass
class AuthenticityResult:
    authenticity_score: float
    confidence_level: str
    component_scores: Dict[str, float] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)


class AIAuthenticityScoreAutomator:
    AI_TRANSITION_PHRASES = [
        'furthermore', 'moreover', 'additionally', 'in conclusion',
        'it is important to note', 'it should be noted', 'in summary'
    ]
    HUMAN_INDICATORS = [
        'i think', 'i believe', 'in my opinion', 'honestly',
        'actually', 'basically', 'pretty much', 'kind of'
    ]
    
    def analyze(self, content: str) -> AuthenticityResult:
        text = re.sub(r'<[^>]+>', '', content)
        sentences = [s.strip() for s in re.split(r'[.!?]+', text) if s.strip()]
        words = re.findall(r'\b\w+\b', text.lower())
        
        if len(words) < 50:
            return AuthenticityResult(0.0, 'insufficient_content')
        
        scores = {
            'variance': self._calc_variance(sentences),
            'diversity': self._calc_diversity(words),
            'ai_phrases': self._calc_ai_phrases(text),
            'human': self._calc_human(text)
        }
        
        final = sum(scores.values()) / len(scores)
        confidence = 'high_human' if final >= 70 else 'mixed' if final >= 50 else 'high_ai'
        
        return AuthenticityResult(final, confidence, scores)
    
    def _calc_variance(self, sentences: List[str]) -> float:
        lengths = [len(s.split()) for s in sentences]
        return min(statistics.variance(lengths) / 50 * 100, 100.0) if len(lengths) > 1 else 50.0
    
    def _calc_diversity(self, words: List[str]) -> float:
        return (len(set(words)) / len(words)) * 100 if words else 50.0
    
    def _calc_ai_phrases(self, text: str) -> float:
        count = sum(1 for p in self.AI_TRANSITION_PHRASES if p in text.lower())
        return max(0, 100 - count * 10)
    
    def _calc_human(self, text: str) -> float:
        count = sum(1 for p in self.HUMAN_INDICATORS if p in text.lower())
        return min(count * 10, 100)
