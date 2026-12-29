"""
Content Depth Automator (C5)
Analyzes content depth, word count, and topic coverage.
"""
import re
from collections import Counter
from typing import Dict, Any, List, Optional
from bs4 import BeautifulSoup

from ..base_automator import BaseAutomator, AutomatorResult


class ContentDepthAutomator(BaseAutomator):
    """
    C5: Content Depth Automator
    
    Analyzes content metrics including word count, paragraphs,
    sentences, keyword density, and reading level.
    """
    
    def analyze(self, content: str, topic: str = "", competitor_words: int = 0) -> AutomatorResult:
        """
        Analyze content depth and coverage metrics.
        
        Args:
            content: HTML or plain text content to analyze
            topic: Primary topic/keyword for density calculation
            competitor_words: Word count of competitor content for comparison
            
        Returns:
            AutomatorResult with word_count, paragraph_count, avg_sentence_length,
            keyword_density, reading_level, coverage_score
        """
        if not content:
            return AutomatorResult(
                success=False,
                data={
                    "word_count": 0,
                    "paragraph_count": 0,
                    "avg_sentence_length": 0.0,
                    "keyword_density": 0.0,
                    "reading_level": "N/A",
                    "coverage_score": 0
                },
                recommendations=["No content provided for depth analysis"]
            )
        
        try:
            # Strip HTML tags
            soup = BeautifulSoup(content, 'html.parser')
            text = soup.get_text(separator=' ', strip=True)
            
            # Count words
            words = re.findall(r'\b\w+\b', text.lower())
            word_count = len(words)
            
            # Count paragraphs
            paragraphs = [p for p in text.split('\n\n') if p.strip()]
            paragraph_count = max(1, len(paragraphs))
            
            # Count sentences
            sentences = re.split(r'[.!?]+', text)
            sentences = [s.strip() for s in sentences if s.strip()]
            sentence_count = max(1, len(sentences))
            
            # Average sentence length
            total_sentence_words = sum(len(re.findall(r'\b\w+\b', s)) for s in sentences)
            avg_sentence_length = total_sentence_words / sentence_count
            
            # Keyword density
            keyword_density = 0.0
            if topic and word_count > 0:
                topic_words = re.findall(r'\b\w+\b', topic.lower())
                topic_count = sum(1 for word in words if word in topic_words)
                keyword_density = round((topic_count / word_count) * 100, 2)
            
            # Flesch reading ease approximation
            syllable_count = self._count_syllables(text)
            if word_count > 0 and sentence_count > 0:
                flesch = 206.835 - (1.015 * (word_count / sentence_count)) - (84.6 * (syllable_count / word_count))
                reading_level = self._get_reading_level(flesch)
            else:
                reading_level = "N/A"
            
            # Coverage score (0-100)
            coverage_score = self._calculate_coverage_score(word_count, competitor_words, keyword_density)
            
            recommendations = []
            if word_count < 300:
                recommendations.append(f"Content is thin ({word_count} words). Aim for at least 300 words.")
            if avg_sentence_length > 25:
                recommendations.append("Sentences are long. Consider breaking them up for readability.")
            if keyword_density > 3 and topic:
                recommendations.append(f"Keyword density ({keyword_density}%) may be too high. Avoid keyword stuffing.")
            if keyword_density < 0.5 and topic:
                recommendations.append(f"Keyword density ({keyword_density}%) is low. Include the topic more naturally.")
            
            return AutomatorResult(
                success=True,
                data={
                    "word_count": word_count,
                    "paragraph_count": paragraph_count,
                    "sentence_count": sentence_count,
                    "avg_sentence_length": round(avg_sentence_length, 1),
                    "keyword_density": keyword_density,
                    "reading_level": reading_level,
                    "coverage_score": coverage_score
                },
                recommendations=recommendations
            )
            
        except Exception as e:
            return AutomatorResult(
                success=False,
                data={
                    "word_count": 0,
                    "paragraph_count": 0,
                    "avg_sentence_length": 0.0,
                    "keyword_density": 0.0,
                    "reading_level": "Error",
                    "coverage_score": 0
                },
                recommendations=[f"Error analyzing content: {str(e)}"]
            )
    
    def _count_syllables(self, text: str) -> int:
        """Approximate syllable count using vowel groups."""
        vowels = re.findall(r'[aeiouy]+', text.lower())
        return len(vowels)
    
    def _get_reading_level(self, flesch: float) -> str:
        """Convert Flesch score to reading level."""
        if flesch >= 90:
            return "Elementary"
        elif flesch >= 80:
            return "Middle School"
        elif flesch >= 70:
            return "High School"
        elif flesch >= 60:
            return "College"
        elif flesch >= 50:
            return "College Graduate"
        else:
            return "Professional"
    
    def _calculate_coverage_score(self, word_count: int, competitor_words: int, keyword_density: float) -> int:
        """Calculate coverage score based on multiple factors."""
        score = 0
        
        # Word count score (up to 40 points)
        if word_count >= 1500:
            score += 40
        elif word_count >= 1000:
            score += 35
        elif word_count >= 600:
            score += 25
        elif word_count >= 300:
            score += 15
        
        # Competitor comparison (up to 30 points)
        if competitor_words > 0:
            ratio = word_count / competitor_words
            if ratio >= 1.0:
                score += 30
            elif ratio >= 0.8:
                score += 20
            elif ratio >= 0.6:
                score += 10
        else:
            score += 15  # No competitor data, give partial credit
        
        # Keyword density score (up to 30 points)
        if 1.0 <= keyword_density <= 2.5:
            score += 30
        elif 0.5 <= keyword_density <= 3.5:
            score += 20
        elif keyword_density > 0:
            score += 10
        
        return min(100, score)
