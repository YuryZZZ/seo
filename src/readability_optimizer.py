"""
Readability Optimizer - Flesch-Kincaid and other readability indices.
"""
from typing import Dict, List, Tuple
import re
import math


class ReadabilityOptimizer:
    """Calculate readability scores using multiple indices."""
    
    def _count_sentences(self, text: str) -> int:
        """Count sentences by splitting on sentence terminators."""
        sentences = re.split(r'[.!?]+', text)
        return len([s for s in sentences if s.strip()])
    
    def _count_words(self, text: str) -> int:
        """Count words by splitting on whitespace."""
        words = text.split()
        return len(words)
    
    def _count_syllables(self, word: str) -> int:
        """Estimate syllable count using vowel group heuristic."""
        word = word.lower().strip()
        if not word:
            return 0
        
        # Remove non-alphabetic characters
        word = re.sub(r'[^a-z]', '', word)
        
        # Count vowel groups
        vowels = 'aeiouy'
        syllable_count = 0
        prev_is_vowel = False
        
        for char in word:
            is_vowel = char in vowels
            if is_vowel and not prev_is_vowel:
                syllable_count += 1
            prev_is_vowel = is_vowel
        
        # Silent e handling
        if word.endswith('e') and syllable_count > 1:
            syllable_count -= 1
        
        # Every word has at least one syllable
        return max(1, syllable_count)
    
    def _total_syllables(self, text: str) -> int:
        """Count total syllables in text."""
        words = re.findall(r'\b[a-zA-Z]+\b', text)
        return sum(self._count_syllables(word) for word in words)
    
    def _count_polysyllables(self, text: str) -> int:
        """Count words with 3+ syllables."""
        words = re.findall(r'\b[a-zA-Z]+\b', text)
        return sum(1 for word in words if self._count_syllables(word) >= 3)
    
    def flesch_kincaid_grade(self, text: str) -> float:
        """
        Calculate Flesch-Kincaid Grade Level.
        Formula: 0.39 * (words/sentences) + 11.8 * (syllables/words) - 15.59
        
        Returns:
            Grade level (e.g., 8.0 = 8th grade)
        """
        sentences = self._count_sentences(text)
        words = self._count_words(text)
        syllables = self._total_syllables(text)
        
        if sentences == 0 or words == 0:
            return 0.0
        
        return round(0.39 * (words / sentences) + 11.8 * (syllables / words) - 15.59, 2)
    
    def flesch_reading_ease(self, text: str) -> float:
        """
        Calculate Flesch Reading Ease score.
        Formula: 206.835 - 1.015 * (words/sentences) - 84.6 * (syllables/words)
        
        Returns:
            Score 0-100 (higher = easier to read)
            90-100: Very Easy
            80-89: Easy
            70-79: Fairly Easy
            60-69: Standard
            50-59: Fairly Difficult
            30-49: Difficult
            0-29: Very Confusing
        """
        sentences = self._count_sentences(text)
        words = self._count_words(text)
        syllables = self._total_syllables(text)
        
        if sentences == 0 or words == 0:
            return 0.0
        
        score = 206.835 - 1.015 * (words / sentences) - 84.6 * (syllables / words)
        return round(max(0, score), 2)
    
    def smog_index(self, text: str) -> float:
        """
        Calculate SMOG Index (Simple Measure of Gobbledygook).
        Formula: sqrt(polysyllables * (30/sentences)) + 3
        
        Returns:
            Years of education needed to understand the text
        """
        sentences = self._count_sentences(text)
        polysyllables = self._count_polysyllables(text)
        
        if sentences == 0:
            return 0.0
        
        if polysyllables == 0:
            return 3.0
        
        return round(math.sqrt(polysyllables * (30 / sentences)) + 3, 2)
    
    def automated_readability_index(self, text: str) -> float:
        """
        Calculate Automated Readability Index (ARI).
        Formula: 4.71 * (characters/words) + 0.5 * (words/sentences) - 21.43
        """
        sentences = self._count_sentences(text)
        words = self._count_words(text)
        characters = len(re.sub(r'\s', '', text))
        
        if sentences == 0 or words == 0:
            return 0.0
        
        return round(4.71 * (characters / words) + 0.5 * (words / sentences) - 21.43, 2)
    
    def coleman_liau_index(self, text: str) -> float:
        """
        Calculate Coleman-Liau Index.
        Formula: 0.0588 * (letters/words * 100) - 0.296 * (sentences/words * 100) - 15.8
        """
        sentences = self._count_sentences(text)
        words = self._count_words(text)
        letters = len(re.findall(r'[a-zA-Z]', text))
        
        if sentences == 0 or words == 0:
            return 0.0
        
        return round(0.0588 * (letters / words * 100) - 0.296 * (sentences / words * 100) - 15.8, 2)
    
    def _get_grade_level(self, grade: float) -> str:
        """Convert grade number to readable level."""
        if grade <= 6:
            return "Elementary"
        elif grade <= 9:
            return "Middle School"
        elif grade <= 12:
            return "High School"
        elif grade <= 16:
            return "College"
        else:
            return "Graduate"
    
    def _get_ease_description(self, score: float) -> str:
        """Convert Flesch Reading Ease score to description."""
        if score >= 90:
            return "Very Easy"
        elif score >= 80:
            return "Easy"
        elif score >= 70:
            return "Fairly Easy"
        elif score >= 60:
            return "Standard"
        elif score >= 50:
            return "Fairly Difficult"
        elif score >= 30:
            return "Difficult"
        else:
            return "Very Confusing"
    
    def get_readability_report(self, text: str) -> Dict[str, object]:
        """
        Generate comprehensive readability report with all metrics.
        
        Returns:
            Dictionary with all metrics and recommendations
        """
        fk_grade = self.flesch_kincaid_grade(text)
        flesch_ease = self.flesch_reading_ease(text)
        smog = self.smog_index(text)
        ari = self.automated_readability_index(text)
        coleman = self.coleman_liau_index(text)
        
        sentences = self._count_sentences(text)
        words = self._count_words(text)
        syllables = self._total_syllables(text)
        
        # Calculate average metrics
        avg_words_per_sentence = words / sentences if sentences > 0 else 0
        avg_syllables_per_word = syllables / words if words > 0 else 0
        
        # Generate recommendations
        recommendations = []
        if fk_grade > 12:
            recommendations.append("Consider simplifying vocabulary for broader audience")
        if avg_words_per_sentence > 20:
            recommendations.append("Break long sentences into shorter ones")
        if avg_syllables_per_word > 2.0:
            recommendations.append("Use simpler words with fewer syllables")
        if flesch_ease < 60:
            recommendations.append("Text may be difficult for general audience")
        
        return {
            "flesch_kincaid_grade": fk_grade,
            "flesch_reading_ease": flesch_ease,
            "smog_index": smog,
            "automated_readability_index": ari,
            "coleman_liau_index": coleman,
            "statistics": {
                "sentence_count": sentences,
                "word_count": words,
                "syllable_count": syllables,
                "avg_words_per_sentence": round(avg_words_per_sentence, 2),
                "avg_syllables_per_word": round(avg_syllables_per_word, 2)
            },
            "interpretation": {
                "grade_level": self._get_grade_level(fk_grade),
                "ease_description": self._get_ease_description(flesch_ease),
                "target_audience": "General" if fk_grade <= 8 else "Specialized"
            },
            "recommendations": recommendations if recommendations else ["Text readability is optimal for general audience"],
            "passes_general_target": fk_grade <= 8
        }
