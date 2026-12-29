"""Sentiment Analyzer for SEO/GEO Framework.

Provides sentiment analysis capabilities using lexicon-based approach.
"""

from dataclasses import dataclass
from typing import Tuple, List
import re

@dataclass
class SentimentResult:
    """Result of sentiment analysis.
    
    Attributes:
        score: Sentiment score from -1 (negative) to 1 (positive)
        label: Classification label ('positive', 'negative', 'neutral')
        confidence: Confidence level of the analysis (0 to 1)
    """
    score: float
    label: str
    confidence: float

class SentimentAnalyzer:
    """Lexicon-based sentiment analyzer.
    
    Uses predefined word lists to determine sentiment polarity.
    Suitable for basic sentiment analysis without external dependencies.
    """
    
    POSITIVE_WORDS = {
        'good', 'great', 'excellent', 'amazing', 'best', 'love', 'perfect',
        'awesome', 'fantastic', 'wonderful', 'outstanding', 'superb', 'brilliant',
        'happy', 'pleased', 'satisfied', 'recommend', 'impressive', 'beautiful',
        'easy', 'smooth', 'fast', 'reliable', 'quality', 'helpful', 'friendly'
    }
    
    NEGATIVE_WORDS = {
        'bad', 'terrible', 'awful', 'worst', 'hate', 'poor', 'horrible',
        'disappointing', 'frustrating', 'annoying', 'slow', 'broken', 'useless',
        'waste', 'difficult', 'hard', 'complicated', 'expensive', 'rude',
        'unprofessional', 'problem', 'issue', 'error', 'fail', 'wrong'
    }
    
    INTENSIFIERS = {
        'very', 'extremely', 'incredibly', 'absolutely', 'completely',
        'totally', 'really', 'quite', 'pretty', 'highly'
    }
    
    NEGATORS = {
        'not', 'no', 'never', 'none', 'nobody', 'nothing', 'neither',
        'hardly', 'barely', 'scarcely'
    }
    
    def analyze(self, text: str) -> SentimentResult:
        """Analyze sentiment of input text.
        
        Args:
            text: Input text to analyze
            
        Returns:
            SentimentResult with score, label, and confidence
        """
        words = re.findall(r'\b\w+\b', text.lower())
        pos_count = 0
        neg_count = 0
        
        i = 0
        while i < len(words):
            word = words[i]
            multiplier = 1.0
            
            # Check for intensifier before current word
            if i > 0 and words[i-1] in self.INTENSIFIERS:
                multiplier = 1.5
            
            # Check for negation (affects next word or phrase)
            negated = False
            if i > 0 and words[i-1] in self.NEGATORS:
                negated = True
            
            if word in self.POSITIVE_WORDS:
                if negated:
                    neg_count += 1 * multiplier
                else:
                    pos_count += 1 * multiplier
            elif word in self.NEGATIVE_WORDS:
                if negated:
                    pos_count += 1 * multiplier
                else:
                    neg_count += 1 * multiplier
            
            i += 1
        
        total = pos_count + neg_count
        
        if total == 0:
            return SentimentResult(0.0, 'neutral', 1.0)
        
        score = (pos_count - neg_count) / total
        
        if score > 0.1:
            label = 'positive'
        elif score < -0.1:
            label = 'negative'
        else:
            label = 'neutral'
        
        confidence = min(total / 5, 1.0)
        
        return SentimentResult(round(score, 3), label, round(confidence, 3))
    
    def analyze_batch(self, texts: List[str]) -> List[SentimentResult]:
        """Analyze sentiment for multiple texts.
        
        Args:
            texts: List of input texts
            
        Returns:
            List of SentimentResult objects
        """
        return [self.analyze(text) for text in texts]
