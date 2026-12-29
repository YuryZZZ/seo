"""Keyword Extractor for SEO/GEO Framework.
Provides keyword extraction with TF-IDF scoring and n-gram support.
"""
import re
from typing import List, Dict, Tuple, Optional
from collections import Counter
import math


class KeywordExtractor:
    """Extracts keywords from text using frequency analysis and TF-IDF scoring."""

    # Common English stop words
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
        'between', 'under', 'again', 'further', 'once', 'here', 'there', 'any',
        'also', 'get', 'got', 'like', 'make', 'made', 'said', 'says', 'see',
        'seen', 'went', 'goes', 'come', 'comes', 'take', 'takes', 'know'
    ])

    def __init__(self, min_word_length: int = 3, use_stop_words: bool = True) -> None:
        """Initialize the KeywordExtractor.
        
        Args:
            min_word_length: Minimum length for keywords.
            use_stop_words: Whether to filter stop words.
        """
        self.min_word_length = min_word_length
        self.use_stop_words = use_stop_words
        self._document_frequency: Dict[str, int] = {}
        self._document_count: int = 0

    def _tokenize(self, text: str) -> List[str]:
        """Tokenize text into words.
        
        Args:
            text: Input text.
            
        Returns:
            List of lowercase tokens.
        """
        # Extract alphabetic words
        words = re.findall(r'\b[a-zA-Z]+\b', text.lower())
        
        # Apply filters
        if self.use_stop_words:
            words = [w for w in words if w not in self.STOP_WORDS]
        
        words = [w for w in words if len(w) >= self.min_word_length]
        
        return words

    def extract(self, text: str, max_keywords: int = 10) -> List[str]:
        """Extract top keywords from text based on frequency.
        
        Args:
            text: Input text to analyze.
            max_keywords: Maximum number of keywords to return.
            
        Returns:
            List of extracted keywords sorted by frequency.
        """
        if not text or not text.strip():
            return []
        
        words = self._tokenize(text)
        
        if not words:
            return []
        
        # Count word frequencies
        word_counts = Counter(words)
        
        # Return top keywords
        return [word for word, _ in word_counts.most_common(max_keywords)]

    def extract_with_scores(self, text: str) -> Dict[str, float]:
        """Extract keywords with TF-IDF scores.
        
        Uses term frequency only if no document corpus has been built.
        Uses TF-IDF if add_document() has been called to build a corpus.
        
        Args:
            text: Input text to analyze.
            
        Returns:
            Dictionary mapping keywords to their scores.
        """
        if not text or not text.strip():
            return {}
        
        words = self._tokenize(text)
        
        if not words:
            return {}
        
        # Calculate term frequency
        word_counts = Counter(words)
        total_words = len(words)
        
        scores: Dict[str, float] = {}
        
        if self._document_count > 0:
            # Use TF-IDF scoring
            for word, count in word_counts.items():
                tf = count / total_words
                df = self._document_frequency.get(word, 0)
                # Add-1 smoothing to avoid division by zero
                idf = math.log((self._document_count + 1) / (df + 1)) + 1
                scores[word] = round(tf * idf, 4)
        else:
            # Fall back to normalized term frequency
            for word, count in word_counts.items():
                scores[word] = round(count / total_words, 4)
        
        # Sort by score descending
        return dict(sorted(scores.items(), key=lambda x: x[1], reverse=True))

    def extract_ngrams(self, text: str, n: int = 2) -> List[str]:
        """Extract n-grams from text.
        
        Args:
            text: Input text to analyze.
            n: Size of n-grams (2 for bigrams, 3 for trigrams, etc.).
            
        Returns:
            List of n-grams sorted by frequency.
        """
        if not text or not text.strip():
            return []
        
        if n < 2:
            return self._tokenize(text)
        
        words = self._tokenize(text)
        
        if len(words) < n:
            return []
        
        # Generate n-grams
        ngrams = []
        for i in range(len(words) - n + 1):
            ngram = ' '.join(words[i:i + n])
            ngrams.append(ngram)
        
        # Count and sort
        ngram_counts = Counter(ngrams)
        
        return [ngram for ngram, _ in ngram_counts.most_common()]

    def extract_ngrams_with_scores(self, text: str, n: int = 2) -> Dict[str, float]:
        """Extract n-grams with frequency scores.
        
        Args:
            text: Input text to analyze.
            n: Size of n-grams.
            
        Returns:
            Dictionary mapping n-grams to their normalized frequency.
        """
        if not text or not text.strip():
            return {}
        
        if n < 2:
            words = self._tokenize(text)
            if not words:
                return {}
            word_counts = Counter(words)
            total = len(words)
            return {w: round(c / total, 4) for w, c in word_counts.most_common()}
        
        words = self._tokenize(text)
        
        if len(words) < n:
            return {}
        
        # Generate n-grams
        ngrams = []
        for i in range(len(words) - n + 1):
            ngram = ' '.join(words[i:i + n])
            ngrams.append(ngram)
        
        # Count and calculate normalized frequency
        ngram_counts = Counter(ngrams)
        total = len(ngrams)
        
        result = {ngram: round(count / total, 4) for ngram, count in ngram_counts.most_common()}
        
        return result

    def add_document(self, text: str) -> None:
        """Add a document to the corpus for IDF calculation.
        
        Args:
            text: Document text to add.
        """
        if not text or not text.strip():
            return
        
        words = set(self._tokenize(text))
        
        for word in words:
            self._document_frequency[word] = self._document_frequency.get(word, 0) + 1
        
        self._document_count += 1

    def clear_corpus(self) -> None:
        """Clear the document corpus."""
        self._document_frequency.clear()
        self._document_count = 0

    def get_keyword_density(self, text: str, keyword: str) -> float:
        """Calculate keyword density in text.
        
        Args:
            text: Input text to analyze.
            keyword: Keyword to check density for.
            
        Returns:
            Keyword density as a percentage (0-100).
        """
        if not text or not text.strip() or not keyword:
            return 0.0
        
        words = self._tokenize(text)
        
        if not words:
            return 0.0
        
        keyword_lower = keyword.lower()
        count = sum(1 for w in words if w == keyword_lower)
        
        return round((count / len(words)) * 100, 2)
