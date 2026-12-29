"""Text Analyzer for SEO/GEO Framework.
Provides text analysis utilities including word counting, readability scoring, and keyword extraction.
"""
import re
from typing import List, Dict, Optional
from collections import Counter
import math


class TextAnalyzer:
    """Analyzes text for SEO metrics including readability and keyword density."""

    # Common stop words for keyword filtering
    STOP_WORDS = frozenset([
        'a', 'an', 'the', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for',
        'of', 'with', 'by', 'from', 'is', 'are', 'was', 'were', 'be', 'been',
        'being', 'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would',
        'could', 'should', 'may', 'might', 'must', 'shall', 'can', 'this',
        'that', 'these', 'those', 'i', 'you', 'he', 'she', 'it', 'we', 'they',
        'what', 'which', 'who', 'whom', 'when', 'where', 'why', 'how', 'all',
        'each', 'every', 'both', 'few', 'more', 'most', 'other', 'some', 'such',
        'no', 'nor', 'not', 'only', 'own', 'same', 'so', 'than', 'too', 'very',
        'just', 'as', 'if', 'then', 'because', 'while', 'although', 'about',
        'into', 'through', 'during', 'before', 'after', 'above', 'below',
        'between', 'under', 'again', 'further', 'once', 'here', 'there', 'any'
    ])

    def __init__(self) -> None:
        """Initialize the TextAnalyzer."""
        self._stop_words = self.STOP_WORDS

    def count_words(self, text: str) -> int:
        """Count the number of words in text.
        
        Args:
            text: Input text to analyze.
            
        Returns:
            Number of words in the text.
        """
        if not text or not text.strip():
            return 0
        # Split on whitespace and filter empty strings
        words = [w for w in re.split(r'\s+', text.strip()) if w]
        return len(words)

    def count_sentences(self, text: str) -> int:
        """Count the number of sentences in text.
        
        Args:
            text: Input text to analyze.
            
        Returns:
            Number of sentences in the text.
        """
        if not text or not text.strip():
            return 0
        # Split on sentence-ending punctuation followed by space or end of string
        sentences = re.split(r'[.!?]+(?:\s+|$)', text.strip())
        # Filter out empty strings
        sentences = [s for s in sentences if s.strip()]
        return len(sentences) if sentences else 1

    def count_syllables(self, word: str) -> int:
        """Count syllables in a word using heuristic rules.
        
        Args:
            word: Single word to analyze.
            
        Returns:
            Estimated number of syllables.
        """
        word = word.lower().strip()
        if not word:
            return 0
        
        # Exception cases
        if len(word) <= 2:
            return 1
        
        # Count vowel groups
        vowels = 'aeiouy'
        count = 0
        prev_is_vowel = False
        
        for i, char in enumerate(word):
            is_vowel = char in vowels
            if is_vowel and not prev_is_vowel:
                count += 1
            prev_is_vowel = is_vowel
        
        # Adjust for silent 'e' at end
        if word.endswith('e') and count > 1:
            count -= 1
        
        # Adjust for 'le' at end (like 'table')
        if word.endswith('le') and len(word) > 2 and word[-3] not in vowels:
            count += 1
        
        return max(1, count)

    def get_readability_score(self, text: str) -> float:
        """Calculate Flesch-Kincaid readability ease score.
        
        Score interpretation:
        - 90-100: Very easy (5th grade)
        - 80-90: Easy (6th grade)
        - 70-80: Fairly easy (7th grade)
        - 60-70: Standard (8th-9th grade)
        - 50-60: Fairly difficult (10th-12th grade)
        - 30-50: Difficult (College)
        - 0-30: Very difficult (Graduate)
        
        Args:
            text: Input text to analyze.
            
        Returns:
            Flesch reading ease score (0-100).
        """
        if not text or not text.strip():
            return 0.0
        
        word_count = self.count_words(text)
        sentence_count = self.count_sentences(text)
        
        if word_count == 0 or sentence_count == 0:
            return 0.0
        
        # Calculate total syllables
        words = re.findall(r'\b[a-zA-Z]+\b', text.lower())
        total_syllables = sum(self.count_syllables(w) for w in words)
        
        # Flesch Reading Ease formula
        avg_sentence_length = word_count / sentence_count
        avg_syllables_per_word = total_syllables / word_count
        
        score = 206.835 - (1.015 * avg_sentence_length) - (84.6 * avg_syllables_per_word)
        
        # Clamp to valid range
        return max(0.0, min(100.0, round(score, 2)))

    def extract_keywords(self, text: str, top_n: int = 10) -> List[str]:
        """Extract top keywords from text.
        
        Args:
            text: Input text to analyze.
            top_n: Maximum number of keywords to return.
            
        Returns:
            List of top keywords sorted by frequency.
        """
        if not text or not text.strip():
            return []
        
        # Extract words (alphabetic only)
        words = re.findall(r'\b[a-zA-Z]{2,}\b', text.lower())
        
        # Filter stop words
        keywords = [w for w in words if w not in self._stop_words]
        
        # Count and sort
        word_counts = Counter(keywords)
        
        return [word for word, _ in word_counts.most_common(top_n)]

    def get_word_frequency(self, text: str) -> Dict[str, int]:
        """Get word frequency distribution from text.
        
        Args:
            text: Input text to analyze.
            
        Returns:
            Dictionary mapping words to their frequencies.
        """
        if not text or not text.strip():
            return {}
        
        # Extract words (alphabetic only)
        words = re.findall(r'\b[a-zA-Z]{2,}\b', text.lower())
        
        return dict(Counter(words))

    def get_avg_word_length(self, text: str) -> float:
        """Calculate average word length.
        
        Args:
            text: Input text to analyze.
            
        Returns:
            Average word length.
        """
        if not text or not text.strip():
            return 0.0
        
        words = re.findall(r'\b[a-zA-Z]+\b', text)
        if not words:
            return 0.0
        
        return round(sum(len(w) for w in words) / len(words), 2)

    def get_text_statistics(self, text: str) -> Dict[str, any]:
        """Get comprehensive text statistics.
        
        Args:
            text: Input text to analyze.
            
        Returns:
            Dictionary with all text statistics.
        """
        return {
            'word_count': self.count_words(text),
            'sentence_count': self.count_sentences(text),
            'readability_score': self.get_readability_score(text),
            'avg_word_length': self.get_avg_word_length(text),
            'top_keywords': self.extract_keywords(text, top_n=5),
            'word_frequency': self.get_word_frequency(text)
        }
