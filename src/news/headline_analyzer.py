"""Headline Analyzer for SEO/GEO Framework.

Analyzes news headlines for clickability, emotional tone, and Google News compliance.
"""

import re
from dataclasses import dataclass
from typing import List, Set


@dataclass
class HeadlineAnalysis:
    """Results of headline analysis."""
    clickability_score: float
    emotional_tone: str
    word_count: int
    has_numbers: bool
    has_power_words: bool
    google_news_compliant: bool
    character_count: int


class HeadlineAnalyzer:
    """Analyzes news headlines for SEO and engagement optimization."""
    
    # Power words that increase click-through rates
    POWER_WORDS: Set[str] = {
        "exclusive", "breaking", "urgent", "alert", "shocking", "surprising",
        "secret", "revealed", "hidden", "proven", "guaranteed", "instant",
        "free", "new", "now", "discover", "unlock", "master", "ultimate",
        "essential", "critical", "crucial", "vital", "important", "major",
        "massive", "huge", "big", "top", "best", "worst", "first", "last"
    }
    
    # Emotional words for tone analysis
    POSITIVE_WORDS: Set[str] = {
        "win", "wins", "victory", "success", "celebrate", "amazing", "wonderful",
        "excellent", "great", "fantastic", "love", "happy", "joy", "triumph",
        "breakthrough", "miracle", "revolutionary", "incredible", "awesome"
    }
    
    NEGATIVE_WORDS: Set[str] = {
        "crisis", "disaster", "tragedy", "horror", "shocking", "outrage",
        "scandal", "failure", "collapse", "crash", "death", "dead", "kill",
        "murder", "attack", "war", "fight", "battle", "defeat", "loss"
    }
    
    # Words that may violate Google News policies
    SENSATIONAL_WORDS: Set[str] = {
        "click here", "read more", "you won't believe", "doctors hate",
        "one weird trick", "what happens next", "this is crazy",
        "top 10", "top ten", "number 1", "number one"
    }
    
    def __init__(self) -> None:
        """Initialize the headline analyzer."""
        pass
    
    def analyze(self, headline: str) -> HeadlineAnalysis:
        """Perform comprehensive headline analysis.
        
        Args:
            headline: The headline text to analyze
            
        Returns:
            HeadlineAnalysis with all metrics
        """
        headline_clean = headline.strip()
        word_count = len(headline_clean.split())
        char_count = len(headline_clean)
        
        clickability = self.analyze_clickability(headline_clean)
        emotional_tone = self._analyze_emotional_tone(headline_clean)
        has_numbers = self._has_numbers(headline_clean)
        has_power = self._has_power_words(headline_clean)
        compliant = self.check_google_news_compliance(headline_clean)
        
        return HeadlineAnalysis(
            clickability_score=clickability,
            emotional_tone=emotional_tone,
            word_count=word_count,
            has_numbers=has_numbers,
            has_power_words=has_power,
            google_news_compliant=compliant,
            character_count=char_count
        )
    
    def analyze_clickability(self, headline: str) -> float:
        """Calculate clickability score (0-100).
        
        Args:
            headline: Headline text
            
        Returns:
            Clickability score from 0 to 100
        """
        score = 50.0  # Base score
        headline_lower = headline.lower()
        words = headline_lower.split()
        
        # Length bonus (ideal: 8-12 words)
        word_count = len(words)
        if 8 <= word_count <= 12:
            score += 15
        elif 6 <= word_count <= 15:
            score += 10
        
        # Character length bonus (ideal: 60-100 chars)
        char_count = len(headline)
        if 60 <= char_count <= 100:
            score += 10
        
        # Numbers bonus
        if self._has_numbers(headline):
            score += 10
        
        # Power words bonus
        power_count = sum(1 for word in words if word in self.POWER_WORDS)
        score += min(power_count * 5, 15)  # Cap at 15 points
        
        # Specificity indicators
        if any(char.isdigit() for char in headline):
            score += 5
        
        # Penalties
        if word_count < 5:
            score -= 15  # Too short
        elif word_count > 20:
            score -= 15  # Too long
        
        if char_count > 110:
            score -= 20  # Google News limit
        
        # All caps penalty
        if headline.isupper():
            score -= 20
        
        # Ensure score is within bounds
        return max(0.0, min(100.0, score))
    
    def check_google_news_compliance(self, headline: str) -> bool:
        """Check if headline meets Google News guidelines.
        
        Args:
            headline: Headline text
            
        Returns:
            True if compliant with Google News policies
        """
        headline_lower = headline.lower()
        
        # Check length (must be <= 110 characters)
        if len(headline) > 110:
            return False
        
        # Check for sensational/clickbait phrases
        for phrase in self.SENSATIONAL_WORDS:
            if phrase in headline_lower:
                return False
        
        # Check for excessive punctuation
        if headline.count("!") > 1 or headline.count("?") > 1:
            return False
        
        # Check for all caps words (indicates yelling)
        words = headline.split()
        caps_words = sum(1 for w in words if len(w) > 2 and w.isupper())
        if caps_words >= 2:
            return False
        
        # Check for misleading prefixes
        misleading = ["breaking:", "exclusive:", "alert:", "urgent:"]
        if any(headline_lower.startswith(m) for m in misleading):
            # Not strictly non-compliant, but flagged for review
            pass  # These are actually allowed in proper context
        
        return True
    
    def suggest_improvements(self, headline: str) -> List[str]:
        """Generate improvement suggestions for headlines.
        
        Args:
            headline: Current headline text
            
        Returns:
            List of actionable suggestions
        """
        suggestions = []
        analysis = self.analyze(headline)
        words = headline.split()
        headline_lower = headline.lower()
        
        # Length suggestions
        if analysis.word_count < 6:
            suggestions.append("Consider adding more descriptive words (aim for 8-12 words)")
        elif analysis.word_count > 15:
            suggestions.append("Headline may be too long; consider trimming to 8-12 words")
        
        # Character count
        if analysis.character_count > 110:
            suggestions.append(f"Reduce to 110 characters or fewer (currently {analysis.character_count})")
        
        # Numbers
        if not analysis.has_numbers:
            suggestions.append("Consider adding specific numbers or data points")
        
        # Power words
        if not analysis.has_power_words:
            suggestions.append("Add power words like 'exclusive', 'breaking', or 'revealed'")
        
        # Google News compliance
        if not analysis.google_news_compliant:
            for phrase in self.SENSATIONAL_WORDS:
                if phrase in headline_lower:
                    suggestions.append(f"Remove sensational phrase: '{phrase}'")
            
            if headline.count("!") > 1:
                suggestions.append("Reduce exclamation marks (max 1)")
            
            if headline.count("?") > 1:
                suggestions.append("Reduce question marks (max 1)")
        
        # Emotional balance
        if analysis.emotional_tone == "neutral":
            suggestions.append("Consider adding emotional impact words")
        
        # Specificity
        if not any(c.isdigit() for c in headline):
            suggestions.append("Add specific figures or dates for credibility")
        
        return suggestions
    
    def _analyze_emotional_tone(self, headline: str) -> str:
        """Analyze emotional tone of headline.
        
        Args:
            headline: Headline text
            
        Returns:
            Emotional tone category: 'positive', 'negative', 'neutral', 'mixed'
        """
        headline_lower = headline.lower()
        words = set(headline_lower.split())
        
        positive_count = len(words & self.POSITIVE_WORDS)
        negative_count = len(words & self.NEGATIVE_WORDS)
        
        if positive_count > 0 and negative_count > 0:
            return "mixed"
        elif positive_count > 0:
            return "positive"
        elif negative_count > 0:
            return "negative"
        else:
            return "neutral"
    
    def _has_numbers(self, headline: str) -> bool:
        """Check if headline contains numeric values.
        
        Args:
            headline: Headline text
            
        Returns:
            True if headline contains numbers
        """
        return bool(re.search(r'\d', headline))
    
    def _has_power_words(self, headline: str) -> bool:
        """Check if headline contains power words.
        
        Args:
            headline: Headline text
            
        Returns:
            True if headline contains power words
        """
        words = set(headline.lower().split())
        return len(words & self.POWER_WORDS) > 0
