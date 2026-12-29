"""Clarity Scorer Automator (M1)
Scores content clarity based on readability metrics."""

import re
from typing import Dict, Any, List
from dataclasses import dataclass, field

from ..base_automator import BaseAutomator, AutomatorResult


@dataclass
class ClarityMetrics:
    """Metrics for clarity scoring."""
    avg_sentence_length: float = 0.0
    avg_word_length: float = 0.0
    passive_voice_count: int = 0
    complex_word_ratio: float = 0.0
    readability_level: str = "Standard"
    issues_found: List[str] = field(default_factory=list)


class ClarityScorer(BaseAutomator):
    """
    Scores content clarity on a 1-10 scale.
    
    Analyzes:
    - Sentence length (optimal: 15-20 words)
    - Word complexity (syllables per word)
    - Passive voice usage
    - Readability level
    """
    
    # Passive voice indicators
    PASSIVE_PATTERNS = [
        r'\b(is|are|was|were|be|been|being)\s+\w+ed\b',
        r'\b(is|are|was|were|be|been|being)\s+\w+en\b',
        r'\bhas\s+been\s+\w+ed\b',
        r'\bhave\s+been\s+\w+ed\b',
    ]
    
    # Common complex word suffixes
    COMPLEX_SUFFIXES = (
        'ation', 'ition', 'sion', 'tion', 'ment', 'ness',
        'ity', 'ance', 'ence', 'able', 'ible', 'ful', 'less'
    )
    
    def __init__(self):
        super().__init__()
        self._metrics: ClarityMetrics = ClarityMetrics()
    
    @property
    def name(self) -> str:
        return "clarity_scorer"
    
    def _count_syllables(self, word: str) -> int:
        """Estimate syllable count for a word."""
        word = word.lower().strip()
        if len(word) <= 2:
            return 1
        
        vowels = 'aeiouy'
        count = 0
        prev_is_vowel = False
        
        for char in word:
            is_vowel = char in vowels
            if is_vowel and not prev_is_vowel:
                count += 1
            prev_is_vowel = is_vowel
        
        # Adjust for silent 'e'
        if word.endswith('e') and count > 1:
            count -= 1
        
        return max(1, count)
    
    def _is_complex_word(self, word: str) -> bool:
        """Check if a word is complex (3+ syllables or complex suffix)."""
        word = word.lower()
        if self._count_syllables(word) >= 3:
            return True
        return any(word.endswith(suffix) for suffix in self.COMPLEX_SUFFIXES)
    
    def _detect_passive_voice(self, content: str) -> int:
        """Count instances of passive voice constructions."""
        count = 0
        content_lower = content.lower()
        for pattern in self.PASSIVE_PATTERNS:
            matches = re.findall(pattern, content_lower)
            count += len(matches)
        return count
    
    def _split_sentences(self, content: str) -> List[str]:
        """Split content into sentences."""
        # Basic sentence splitting
        sentences = re.split(r'[.!?]+', content)
        return [s.strip() for s in sentences if s.strip()]
    
    def _split_words(self, text: str) -> List[str]:
        """Extract words from text."""
        return re.findall(r'\b[a-zA-Z]+\b', text)
    
    def _calculate_readability(self, avg_sentence_len: float, avg_syllables: float) -> str:
        """Determine readability level based on metrics."""
        # Simplified Flesch-Kincaid-like categorization
        if avg_sentence_len <= 12 and avg_syllables <= 1.3:
            return "Elementary"
        elif avg_sentence_len <= 15 and avg_syllables <= 1.5:
            return "Middle School"
        elif avg_sentence_len <= 18 and avg_syllables <= 1.7:
            return "High School"
        elif avg_sentence_len <= 22 and avg_syllables <= 1.9:
            return "College"
        else:
            return "Graduate"
    
    def _identify_issues(self, metrics: ClarityMetrics) -> List[str]:
        """Identify clarity issues based on metrics."""
        issues = []
        
        if metrics.avg_sentence_length > 25:
            issues.append(f"Sentences too long (avg: {metrics.avg_sentence_length:.1f} words)")
        elif metrics.avg_sentence_length > 20:
            issues.append(f"Sentences slightly long (avg: {metrics.avg_sentence_length:.1f} words)")
        
        if metrics.complex_word_ratio > 0.25:
            issues.append(f"Too many complex words ({metrics.complex_word_ratio*100:.1f}%)")
        
        if metrics.passive_voice_count > 3:
            issues.append(f"Excessive passive voice ({metrics.passive_voice_count} instances)")
        elif metrics.passive_voice_count > 1:
            issues.append(f"Some passive voice detected ({metrics.passive_voice_count} instances)")
        
        if metrics.avg_word_length > 6:
            issues.append(f"Words too long on average ({metrics.avg_word_length:.1f} chars)")
        
        return issues
    
    def _calculate_score(self, metrics: ClarityMetrics) -> int:
        """Calculate overall clarity score (1-10)."""
        score = 10.0
        
        # Penalize long sentences
        if metrics.avg_sentence_length > 25:
            score -= 2.0
        elif metrics.avg_sentence_length > 20:
            score -= 1.0
        elif metrics.avg_sentence_length > 18:
            score -= 0.5
        
        # Penalize complex words
        if metrics.complex_word_ratio > 0.25:
            score -= 2.0
        elif metrics.complex_word_ratio > 0.20:
            score -= 1.0
        elif metrics.complex_word_ratio > 0.15:
            score -= 0.5
        
        # Penalize passive voice
        if metrics.passive_voice_count > 5:
            score -= 2.0
        elif metrics.passive_voice_count > 3:
            score -= 1.0
        elif metrics.passive_voice_count > 1:
            score -= 0.5
        
        # Penalize long words
        if metrics.avg_word_length > 6:
            score -= 1.0
        elif metrics.avg_word_length > 5.5:
            score -= 0.5
        
        return max(1, min(10, round(score)))
    
    def score(self, content: str) -> AutomatorResult:
        """
        Score content clarity.
        
        Args:
            content: The text content to analyze
            
        Returns:
            AutomatorResult with clarity_score, readability_level, issues_found
        """
        if not content or not content.strip():
            return AutomatorResult(
                success=False,
                data={
                    "clarity_score": 0,
                    "readability_level": "Unknown",
                    "issues_found": ["Empty content provided"]
                },
                error="Empty content provided"
            )
        
        # Split content
        sentences = self._split_sentences(content)
        words = self._split_words(content)
        
        if not sentences or not words:
            return AutomatorResult(
                success=False,
                data={
                    "clarity_score": 0,
                    "readability_level": "Unknown",
                    "issues_found": ["No valid sentences or words found"]
                },
                error="No valid content to analyze"
            )
        
        # Calculate metrics
        total_words = len(words)
        total_sentences = len(sentences)
        
        avg_sentence_length = total_words / total_sentences if total_sentences > 0 else 0
        avg_word_length = sum(len(w) for w in words) / total_words if total_words > 0 else 0
        
        # Count complex words and syllables
        complex_words = sum(1 for w in words if self._is_complex_word(w))
        complex_word_ratio = complex_words / total_words if total_words > 0 else 0
        
        total_syllables = sum(self._count_syllables(w) for w in words)
        avg_syllables = total_syllables / total_words if total_words > 0 else 0
        
        # Detect passive voice
        passive_voice_count = self._detect_passive_voice(content)
        
        # Determine readability level
        readability_level = self._calculate_readability(avg_sentence_length, avg_syllables)
        
        # Create metrics object
        metrics = ClarityMetrics(
            avg_sentence_length=avg_sentence_length,
            avg_word_length=avg_word_length,
            passive_voice_count=passive_voice_count,
            complex_word_ratio=complex_word_ratio,
            readability_level=readability_level,
            issues_found=[]
        )
        
        # Identify issues
        metrics.issues_found = self._identify_issues(metrics)
        
        # Calculate final score
        clarity_score = self._calculate_score(metrics)
        
        return AutomatorResult(
            success=True,
            data={
                "clarity_score": clarity_score,
                "readability_level": readability_level,
                "issues_found": metrics.issues_found,
                "metrics": {
                    "avg_sentence_length": round(avg_sentence_length, 2),
                    "avg_word_length": round(avg_word_length, 2),
                    "complex_word_ratio": round(complex_word_ratio, 3),
                    "passive_voice_count": passive_voice_count,
                    "total_sentences": total_sentences,
                    "total_words": total_words
                }
            }
        )
    
    def run(self, content: str) -> AutomatorResult:
        """Execute clarity scoring (alias for score method)."""
        return self.score(content)
