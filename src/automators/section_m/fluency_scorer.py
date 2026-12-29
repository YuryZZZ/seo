"""Fluency Scorer (M1)
Scores content fluency, grammar, and style consistency.
"""

import re
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))

from src.automators.base_automator import BaseAutomator, AutomatorResult


class FluencyScorer(BaseAutomator):
    """
    Scores content for fluency, grammar issues, and style consistency.
    
    Returns a score from 1-10 based on:
    - Grammar and syntax correctness
    - Awkward phrasing detection
    - Repetition analysis
    - Style consistency
    """
    
    # Common grammar patterns to flag
    GRAMMAR_PATTERNS = [
        (r'\b(is|are|was|were)\s+\w+ed\b', 'Passive voice detected'),
        (r'\b(their|there|they\'re)\b', 'Potential homophone confusion'),
        (r'\b(its|it\'s)\b', 'Potential its/it\'s confusion'),
        (r'\b(your|you\'re)\b', 'Potential your/you\'re confusion'),
        (r'\s{2,}', 'Multiple consecutive spaces'),
        (r'\b(a)\s+([aeiou]\w*)\b', 'Possible article error (a before vowel)'),
        (r'\b(an)\s+([^aeiou][a-z]*)\b', 'Possible article error (an before consonant)'),
        (r',\s*,', 'Double comma detected'),
        (r'\.\s*\.', 'Double period detected'),
        (r'[^.!?]\s+[.!?]', 'Space before punctuation'),
    ]
    
    # Awkward phrase patterns
    AWKWARD_PATTERNS = [
        (r'\b(in order to)\b', 'Consider using "to" instead'),
        (r'\b(at this point in time)\b', 'Consider using "now" instead'),
        (r'\b(due to the fact that)\b', 'Consider using "because" instead'),
        (r'\b(in the event that)\b', 'Consider using "if" instead'),
        (r'\b(for the purpose of)\b', 'Consider using "for" or "to" instead'),
        (r'\b(until such time as)\b', 'Consider using "until" instead'),
        (r'\b(at which point in time)\b', 'Consider simplifying'),
        (r'\b(the reason is because)\b', 'Consider "the reason is that"'),
    ]
    
    # Style markers
    FORMAL_MARKERS = [
        r'\b(therefore|however|furthermore|moreover|consequently|nevertheless)\b',
        r'\b(it is|there are|one must|it should be noted)\b',
    ]
    
    INFORMAL_MARKERS = [
        r'\b(gonna|wanna|gotta|kinda|sorta)\b',
        r'\b(stuff|things|guys|folks)\b',
        r'!{2,}',  # Multiple exclamation marks
    ]
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        super().__init__(config)
        self.min_score = 1
        self.max_score = 10
    
    def run(self, content: str) -> AutomatorResult:
        """
        Main entry point for the automator.
        
        Args:
            content: The text content to score
            
        Returns:
            AutomatorResult with fluency analysis
        """
        return self.score(content)
    
    def score(self, content: str) -> AutomatorResult:
        """
        Score content for fluency.
        
        Args:
            content: The text content to score
            
        Returns:
            AutomatorResult with fluency_score, grammar_issues, style_consistency
        """
        if not content or not content.strip():
            return AutomatorResult(
                success=False,
                data={
                    'fluency_score': 0,
                    'grammar_issues': [],
                    'style_consistency': {'score': 0, 'issues': []},
                    'repetition_score': 0,
                    'awkward_phrasing': []
                },
                error="Empty content provided"
            )
        
        # Analyze components
        grammar_issues = self._check_grammar(content)
        awkward_phrases = self._check_awkward_phrasing(content)
        style_analysis = self._check_style_consistency(content)
        repetition_score = self._check_repetition(content)
        
        # Calculate overall fluency score
        fluency_score = self._calculate_fluency_score(
            grammar_issues, awkward_phrases, style_analysis, repetition_score
        )
        
        return AutomatorResult(
            success=True,
            data={
                'fluency_score': fluency_score,
                'grammar_issues': grammar_issues,
                'style_consistency': style_analysis,
                'repetition_score': repetition_score,
                'awkward_phrasing': awkward_phrases,
                'word_count': len(content.split()),
                'sentence_count': len(re.split(r'[.!?]+', content))
            }
        )
    
    def _check_grammar(self, content: str) -> List[Dict[str, Any]]:
        """Check for common grammar issues."""
        issues = []
        content_lower = content.lower()
        
        for pattern, message in self.GRAMMAR_PATTERNS:
            matches = re.finditer(pattern, content_lower, re.IGNORECASE)
            for match in matches:
                issues.append({
                    'type': 'grammar',
                    'message': message,
                    'match': match.group(),
                    'position': match.start()
                })
        
        return issues
    
    def _check_awkward_phrasing(self, content: str) -> List[Dict[str, Any]]:
        """Check for awkward or verbose phrasing."""
        phrases = []
        content_lower = content.lower()
        
        for pattern, suggestion in self.AWKWARD_PATTERNS:
            matches = re.finditer(pattern, content_lower, re.IGNORECASE)
            for match in matches:
                phrases.append({
                    'type': 'awkward',
                    'phrase': match.group(),
                    'suggestion': suggestion,
                    'position': match.start()
                })
        
        return phrases
    
    def _check_style_consistency(self, content: str) -> Dict[str, Any]:
        """Check for style consistency (formal vs informal mix)."""
        content_lower = content.lower()
        
        formal_count = 0
        informal_count = 0
        issues = []
        
        for pattern in self.FORMAL_MARKERS:
            matches = re.findall(pattern, content_lower)
            formal_count += len(matches)
        
        for pattern in self.INFORMAL_MARKERS:
            matches = re.findall(pattern, content_lower)
            informal_count += len(matches)
        
        # Check for mixing
        total_markers = formal_count + informal_count
        if total_markers > 0:
            formal_ratio = formal_count / total_markers
            informal_ratio = informal_count / total_markers
            
            # If both are significant, there's inconsistency
            if formal_ratio > 0.3 and informal_ratio > 0.3:
                issues.append({
                    'type': 'style_mix',
                    'message': 'Content mixes formal and informal language',
                    'formal_markers': formal_count,
                    'informal_markers': informal_count
                })
        
        # Calculate style score
        if len(issues) == 0:
            style_score = 10
        elif len(issues) == 1:
            style_score = 7
        else:
            style_score = max(3, 10 - len(issues) * 2)
        
        return {
            'score': style_score,
            'formal_markers': formal_count,
            'informal_markers': informal_count,
            'issues': issues,
            'detected_style': 'formal' if formal_count > informal_count else 'informal' if informal_count > formal_count else 'neutral'
        }
    
    def _check_repetition(self, content: str) -> float:
        """Check for word repetition."""
        words = re.findall(r'\b[a-zA-Z]+\b', content.lower())
        if len(words) < 5:
            return 10.0
        
        # Count word frequencies
        word_counts = {}
        for word in words:
            if len(word) > 3:  # Skip short words
                word_counts[word] = word_counts.get(word, 0) + 1
        
        # Check for excessive repetition
        total_significant = sum(1 for w in words if len(w) > 3)
        unique_significant = len(word_counts)
        
        if total_significant == 0:
            return 10.0
        
        # Higher ratio of unique words is better
        uniqueness_ratio = unique_significant / total_significant
        
        # Penalize words that appear too frequently
        max_acceptable_freq = max(2, total_significant // 20)
        overused = sum(1 for count in word_counts.values() if count > max_acceptable_freq)
        
        score = uniqueness_ratio * 10 - overused * 0.5
        return max(1.0, min(10.0, score))
    
    def _calculate_fluency_score(
        self,
        grammar_issues: List[Dict],
        awkward_phrases: List[Dict],
        style_analysis: Dict,
        repetition_score: float
    ) -> int:
        """Calculate overall fluency score."""
        base_score = 10.0
        
        # Deduct for grammar issues
        base_score -= len(grammar_issues) * 0.5
        
        # Deduct for awkward phrasing
        base_score -= len(awkward_phrases) * 0.3
        
        # Factor in style consistency
        base_score = (base_score + style_analysis['score']) / 2
        
        # Factor in repetition score
        base_score = (base_score + repetition_score) / 2
        
        return max(self.min_score, min(self.max_score, int(round(base_score))))
