"""
Section B: Content Optimization & Readability Automators
This module handles content quality metrics, readability scoring, and optimization automations.
"""

import re
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Any
from textstat import textstat
import nltk
from nltk.tokenize import sent_tokenize, word_tokenize
from collections import Counter

try:
    nltk.download('punkt', quiet=True)
    nltk.download('averaged_perceptron_tagger', quiet=True)
except:
    pass

@dataclass
class ContentOptimizer:
    """Automates content optimization metrics and scoring."""
    
    @staticmethod
    def calculate_readability_scores(text: str) -> Dict[str, float]:
        """
        Calculate multiple readability scores for content.
        
        Args:
            text: Content text to analyze
            
        Returns:
            Dictionary with readability scores
        """
        if not text or len(text.strip()) < 100:
            return {
                "flesch_reading_ease": 0.0,
                "flesch_kincaid_grade": 0.0,
                "gunning_fog": 0.0,
                "smog_index": 0.0,
                "coleman_liau_index": 0.0,
                "automated_readability_index": 0.0,
                "dale_chall_readability": 0.0
            }
        
        return {
            "flesch_reading_ease": textstat.flesch_reading_ease(text),
            "flesch_kincaid_grade": textstat.flesch_kincaid_grade(text),
            "gunning_fog": textstat.gunning_fog(text),
            "smog_index": textstat.smog_index(text),
            "coleman_liau_index": textstat.coleman_liau_index(text),
            "automated_readability_index": textstat.automated_readability_index(text),
            "dale_chall_readability": textstat.dale_chall_readability_score(text)
        }
    
    @staticmethod
    def analyze_sentence_structure(text: str) -> Dict[str, Any]:
        """
        Analyze sentence structure and variety.
        
        Args:
            text: Content to analyze
            
        Returns:
            Sentence structure metrics
        """
        sentences = sent_tokenize(text)
        if not sentences:
            return {
                "sentence_count": 0,
                "avg_sentence_length": 0,
                "sentence_length_variance": 0,
                "short_sentences_percent": 0,
                "medium_sentences_percent": 0,
                "long_sentences_percent": 0
            }
        
        sentence_lengths = [len(word_tokenize(s)) for s in sentences]
        avg_length = sum(sentence_lengths) / len(sentence_lengths)
        
        # Categorize sentences
        short = len([l for l in sentence_lengths if l < 15])
        medium = len([l for l in sentence_lengths if 15 <= l <= 25])
        long = len([l for l in sentence_lengths if l > 25])
        
        return {
            "sentence_count": len(sentences),
            "avg_sentence_length": avg_length,
            "sentence_length_variance": math.sqrt(
                sum((l - avg_length) ** 2 for l in sentence_lengths) / len(sentence_lengths)
            ) if len(sentence_lengths) > 1 else 0,
            "short_sentences_percent": (short / len(sentences)) * 100,
            "medium_sentences_percent": (medium / len(sentences)) * 100,
            "long_sentences_percent": (long / len(sentences)) * 100
        }
    
    @staticmethod
    def calculate_content_metrics(text: str) -> Dict[str, Any]:
        """
        Calculate comprehensive content metrics.
        
        Args:
            text: Content to analyze
            
        Returns:
            Dictionary of content metrics
        """
        words = word_tokenize(text)
        sentences = sent_tokenize(text)
        
        # Word analysis
        word_count = len(words)
        unique_words = len(set(w.lower() for w in words))
        lexical_density = (unique_words / word_count * 100) if word_count > 0 else 0
        
        # Paragraph analysis (approximate)
        paragraphs = [p for p in text.split('\n') if p.strip()]
        avg_paragraph_length = sum(len(word_tokenize(p)) for p in paragraphs) / len(paragraphs) if paragraphs else 0
        
        # Readability
        readability = ContentOptimizer.calculate_readability_scores(text)
        
        # Sentence structure
        sentence_structure = ContentOptimizer.analyze_sentence_structure(text)
        
        return {
            "word_count": word_count,
            "unique_word_count": unique_words,
            "lexical_density_percent": lexical_density,
            "sentence_count": len(sentences),
            "paragraph_count": len(paragraphs),
            "avg_paragraph_length": avg_paragraph_length,
            **readability,
            **sentence_structure
        }
    
    @staticmethod
    def optimize_for_readability(text: str, target_grade: float = 8.0) -> str:
        """
        Optimize text for target readability grade.
        
        Args:
            text: Text to optimize
            target_grade: Target Flesch-Kincaid grade level
            
        Returns:
            Optimized text
        """
        sentences = sent_tokenize(text)
        optimized_sentences = []
        
        for sentence in sentences:
            words = word_tokenize(sentence)
            if len(words) > 30:  # Split long sentences
                # Simple splitting at conjunctions
                split_points = ['and', 'but', 'or', 'however', 'therefore', 'moreover']
                for conjunction in split_points:
                    if conjunction in sentence.lower():
                        parts = sentence.split(conjunction, 1)
                        if len(parts) == 2:
                            optimized_sentences.append(parts[0].strip() + ' ' + conjunction + '.')
                            optimized_sentences.append(parts[1].strip().capitalize())
                            break
                else:
                    # Split at midpoint
                    midpoint = len(words) // 2
                    optimized_sentences.append(' '.join(words[:midpoint]) + '.')
                    optimized_sentences.append(' '.join(words[midpoint:]).capitalize())
            else:
                optimized_sentences.append(sentence)
        
        return ' '.join(optimized_sentences)

@dataclass
class ReadabilityAutomator:
    """Automates readability improvements and scoring."""
    
    @staticmethod
    def generate_readability_report(text: str) -> Dict[str, Any]:
        """
        Generate comprehensive readability report.
        
        Args:
            text: Content to analyze
            
        Returns:
            Readability report with suggestions
        """
        metrics = ContentOptimizer.calculate_content_metrics(text)
        readability_scores = ContentOptimizer.calculate_readability_scores(text)
        
        # Generate suggestions
        suggestions = []
        
        if readability_scores["flesch_kincaid_grade"] > 12:
            suggestions.append("Consider simplifying sentence structure for broader audience.")
        elif readability_scores["flesch_kincaid_grade"] < 6:
            suggestions.append("Consider adding more depth and complexity for authoritative content.")
        
        sentence_structure = ContentOptimizer.analyze_sentence_structure(text)
        if sentence_structure["long_sentences_percent"] > 40:
            suggestions.append("Reduce percentage of long sentences (currently {:.1f}%).".format(
                sentence_structure["long_sentences_percent"]
            ))
        
        if metrics["lexical_density_percent"] < 40:
            suggestions.append("Increase lexical diversity for better SEO performance.")
        
        return {
            "metrics": metrics,
            "readability_scores": readability_scores,
            "suggestions": suggestions,
            "grade_level_interpretation": ReadabilityAutomator.interpret_grade_level(
                readability_scores["flesch_kincaid_grade"]
            )
        }
    
    @staticmethod
    def interpret_grade_level(grade: float) -> str:
        """
        Interpret Flesch-Kincaid grade level.
        
        Args:
            grade: Grade level score
            
        Returns:
            Interpretation string
        """
        if grade <= 6:
            return "Very Easy - Suitable for general public"
        elif grade <= 8:
            return "Easy - Suitable for most audiences"
        elif grade <= 10:
            return "Standard - Appropriate for educated audiences"
        elif grade <= 12:
            return "Difficult - College level"
        else:
            return "Very Difficult - Academic/professional"

@dataclass
class ContentStructureAutomator:
    """Automates content structure optimization."""
    
    @staticmethod
    def analyze_headings_structure(text: str) -> Dict[str, Any]:
        """
        Analyze heading structure and hierarchy.
        
        Args:
            text: Content with HTML headings
            
        Returns:
            Heading structure analysis
        """
        # Extract headings (assuming HTML-like format or markdown)
        h1_pattern = r'<h1[^>]*>(.*?)</h1>|^# (.*?)$'
        h2_pattern = r'<h2[^>]*>(.*?)</h2>|^## (.*?)$'
        h3_pattern = r'<h3[^>]*>(.*?)</h3>|^### (.*?)$'
        
        h1_matches = re.findall(h1_pattern, text, re.MULTILINE | re.IGNORECASE)
        h2_matches = re.findall(h2_pattern, text, re.MULTILINE | re.IGNORECASE)
        h3_matches = re.findall(h3_pattern, text, re.MULTILINE | re.IGNORECASE)
        
        # Flatten matches
        h1_headings = [m[0] or m[1] for m in h1_matches if m[0] or m[1]]
        h2_headings = [m[0] or m[1] for m in h2_matches if m[0] or m[1]]
        h3_headings = [m[0] or m[1] for m in h3_matches if m[0] or m[1]]
        
        # Analyze heading questions
        h2_questions = sum(1 for h in h2_headings if h.strip().endswith('?'))
        h3_questions = sum(1 for h in h3_headings if h.strip().endswith('?'))
        
        return {
            "h1_count": len(h1_headings),
            "h2_count": len(h2_headings),
            "h3_count": len(h3_headings),
            "h2_questions_percent": (h2_questions / len(h2_headings) * 100) if h2_headings else 0,
            "h3_questions_percent": (h3_questions / len(h3_headings) * 100) if h3_headings else 0,
            "heading_depth_score": min(100, (len(h2_headings) + len(h3_headings)) * 10),
            "recommended_headings": ContentStructureAutomator.recommend_headings_structure(
                len(h2_headings), len(h3_headings)
            )
        }
    
    @staticmethod
    def recommend_headings_structure(h2_count: int, h3_count: int) -> List[str]:
        """
        Recommend heading structure improvements.
        
        Args:
            h2_count: Number of H2 headings
            h3_count: Number of H3 headings
            
        Returns:
            List of recommendations
        """
        recommendations = []
        
        if h2_count < 3:
            recommendations.append("Increase H2 headings to at least 3 for better content structure.")
        elif h2_count > 10:
            recommendations.append("Consider reducing H2 count or grouping related sections.")
        
        if h3_count < h2_count * 2 and h2_count > 0:
            recommendations.append("Add more H3 subheadings to support H2 sections.")
        
        return recommendations

# Export automators
__all__ = ['ContentOptimizer', 'ReadabilityAutomator', 'ContentStructureAutomator']
