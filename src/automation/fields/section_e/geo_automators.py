"""
GEO (Generative Engine Optimization) Field Automators
Based on 2025 research: 527% AI traffic growth, ChatGPT 47.9% Wikipedia citations, Perplexity 500M queries/month.
"""
from typing import Any, Dict, List, Optional
from ..base_automator import (
    BaseFieldAutomator, FieldSpec, FieldType, AutomationLevel, ValidationResult
)
import re
import logging

logger = logging.getLogger(__name__)


class GEOCitationScoreAutomator(BaseFieldAutomator):
    """
    Calculates GEO Citation Score based on content optimization for AI systems.
    
    Research basis (2025):
    - 527% increase in AI-referred sessions Jan-May 2025
    - ChatGPT cites Wikipedia 47.9% of time
    - Perplexity processes 500M queries/month
    - 43% professionals use ChatGPT for work
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="E12",
            name="GEO Citation Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=False,
            min_value=0,
            max_value=100
        )
        super().__init__(spec, logger)
        
    def check_dependencies(self, input_data: Dict[str, Any]) -> ValidationResult:
        """Requires: Schema markup, FAQ content, Entity coverage."""
        required_fields = ['D4', 'C11', 'J1']
        missing = [f for f in required_fields if f not in input_data or not input_data[f]]
        
        if missing:
            return ValidationResult(
                False, None, 
                f"Missing required fields for GEO calculation: {missing}"
            )
        return ValidationResult(True, None)
    
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        dep_check = self.check_dependencies(input_data)
        if not dep_check.is_valid:
            return dep_check
        score = self._calculate_geo_score(input_data, context)
        return ValidationResult(True, score)
    
    def _calculate_geo_score(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> float:
        """
        Calculate GEO score based on 2025 research.
        
        Factors:
        1. Schema markup presence (20 points)
        2. FAQ content (20 points) - Perplexity prefers FAQPage schema 2.3x more
        3. Entity coverage (20 points)
        4. Wikipedia-style structure (15 points) - ChatGPT prefers encyclopedic content
        5. Citation-ready content (15 points)
        6. Question-answer format (10 points)
        """
        score = 0.0
        
        # 1. Schema markup (20 points)
        schema_data = input_data.get('D4', {})
        if schema_data:
            score += 10
            # Bonus for FAQPage schema
            if isinstance(schema_data, dict) and 'FAQPage' in str(schema_data):
                score += 10  # Perplexity preference
        
        # 2. FAQ content (20 points)
        faq_content = input_data.get('C11', {})
        if faq_content:
            score += 15
            # Bonus for structured FAQ
            if isinstance(faq_content, dict) and faq_content.get('has_questions'):
                score += 5
        
        # 3. Entity coverage (20 points)
        entity_score = input_data.get('J1', 0)
        if entity_score:
            score += min(entity_score * 0.2, 20)  # Up to 20 points
        
        # 4. Wikipedia-style structure (15 points)
        content = input_data.get('post_content', '')
        wikipedia_signals = [
            r'==.*==',  # H2 headers
            r'===.*===',  # H3 headers
            r'\[\[.*\]\]',  # Wiki-style links
            r'\{\{.*\}\}',  # Templates
            r'<ref>',  # Citations
        ]
        wiki_matches = sum(1 for pattern in wikipedia_signals if re.search(pattern, content))
        score += min(wiki_matches * 3, 15)
        
        # 5. Citation-ready content (15 points)
        citation_signals = [
            'according to',
            'research shows',
            'study found',
            'data indicates',
            'source:',
        ]
        citation_matches = sum(1 for signal in citation_signals if signal.lower() in content.lower())
        score += min(citation_matches * 3, 15)
        
        # 6. Question-answer format (10 points)
        qa_patterns = [
            r'\?\s*$',  # Questions at end of sentences
            r'Q:.*A:',  # Q&A format
            r'question:.*answer:',  # Question-answer
        ]
        qa_matches = sum(1 for pattern in qa_patterns if re.search(pattern, content, re.MULTILINE | re.IGNORECASE))
        score += min(qa_matches * 3.33, 10)
        
        return min(score, 100.0)


class AIOverviewEligibilityAutomator(BaseFieldAutomator):
    """
    Calculates AI Overview Eligibility score.
    
    Research basis (2025):
    - 36% more likely in AI summaries with comprehensive schema
    - 97% of AI Overview citations come from top 20 organic results
    - FAQPage schema has highest citation probability
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="E13",
            name="AI Overview Eligibility",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=False,
            min_value=0,
            max_value=100
        )
        super().__init__(spec, logger)
        
    def check_dependencies(self, input_data: Dict[str, Any]) -> ValidationResult:
        """Requires: Featured snippet readiness, Schema markup, Content depth."""
        required_fields = ['E4', 'D4', 'C5']
        missing = [f for f in required_fields if f not in input_data]
        
        if missing:
            return ValidationResult(
                False, None,
                f"Missing required fields for AI Overview calculation: {missing}"
            )
        return ValidationResult(True, None)
    
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        dep_check = self.check_dependencies(input_data)
        if not dep_check.is_valid:
            return dep_check
        score = self._calculate_ai_overview_score(input_data, context)
        return ValidationResult(True, score)
    
    def _calculate_ai_overview_score(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> float:
        """
        Calculate AI Overview eligibility.
        
        Factors:
        1. Featured snippet readiness (25 points)
        2. Schema completeness (25 points)
        3. Content depth (20 points)
        4. E-E-A-T signals (15 points)
        5. Question-answer structure (15 points)
        """
        score = 0.0
        
        # 1. Featured snippet readiness (25 points)
        snippet_score = input_data.get('E4', 0)
        if isinstance(snippet_score, (int, float)):
            score += snippet_score * 2.5  # Scale to 25 points max
        
        # 2. Schema completeness (25 points)
        schema_data = input_data.get('D4', {})
        if schema_data:
            score += 10
            # Bonus for specific types
            schema_types = ['Article', 'FAQPage', 'HowTo']
            for schema_type in schema_types:
                if schema_type in str(schema_data):
                    score += 5  # Up to 15 bonus
        
        # 3. Content depth (20 points)
        depth = input_data.get('C5', '1')
        depth_scores = {'1': 7, '2': 13, '3': 20, '3 - Extensive': 20}
        score += depth_scores.get(str(depth), 10)
        
        # 4. E-E-A-T signals (15 points)
        eeat_score = input_data.get('I1', 0)
        if isinstance(eeat_score, (int, float)):
            score += eeat_score * 0.15
        
        # 5. Question-answer structure (15 points)
        content = input_data.get('post_content', '')
        question_count = content.count('?')
        score += min(question_count * 1.5, 15)
        
        return min(score, 100.0)


class VoiceQueryMatchScoreAutomator(BaseFieldAutomator):
    """
    Calculates Voice Query Match Score.
    
    Research basis (2025):
    - 40.7% voice answers from Featured Snippets
    - 75% local searches via voice by 2025
    - Voice queries 3x more likely to be local
    - Optimal answer length: 30 words for voice
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="E16",
            name="Voice Query Match Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=False,
            min_value=0,
            max_value=100
        )
        super().__init__(spec, logger)
        
    def check_dependencies(self, input_data: Dict[str, Any]) -> ValidationResult:
        """Requires: Voice search optimization, Featured snippet readiness, Targeted voice queries."""
        required_fields = ['E1', 'E4', 'E2']
        missing = [f for f in required_fields if f not in input_data]
        
        if missing:
            return ValidationResult(
                False, None,
                f"Missing required fields for Voice Query calculation: {missing}"
            )
        return ValidationResult(True, None)
    
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        dep_check = self.check_dependencies(input_data)
        if not dep_check.is_valid:
            return dep_check
        score = self._calculate_voice_score(input_data, context)
        return ValidationResult(True, score)
    
    def _calculate_voice_score(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> float:
        """
        Calculate voice query match score.
        
        Factors:
        1. Featured snippet capture (30 points)
        2. Conversational content (25 points)
        3. Answer length optimization (20 points)
        4. Question-based content (15 points)
        5. Local intent signals (10 points)
        """
        score = 0.0
        
        # 1. Featured snippet capture (30 points)
        snippet_score = input_data.get('E4', 0)
        if isinstance(snippet_score, (int, float)):
            score += snippet_score * 3  # Scale to 30 points
        
        # 2. Conversational content (25 points)
        voice_opt = input_data.get('E1', '')
        if voice_opt:
            conversational_signals = [
                'how to', 'what is', 'why does', 'when should',
                'where can', 'which is', 'who is'
            ]
            matches = sum(1 for signal in conversational_signals if signal in voice_opt.lower())
            score += min(matches * 4, 25)
        
        # 3. Answer length optimization (20 points)
        content = input_data.get('post_content', '')
        # Find paragraphs that could be voice answers (30-60 words)
        paragraphs = content.split('\n\n')
        optimal_paragraphs = 0
        for para in paragraphs:
            word_count = len(para.split())
            if 30 <= word_count <= 60:
                optimal_paragraphs += 1
        score += min(optimal_paragraphs * 5, 20)
        
        # 4. Question-based content (15 points)
        voice_queries = input_data.get('E2', [])
        if isinstance(voice_queries, list):
            score += min(len(voice_queries) * 3, 15)
        
        # 5. Local intent signals (10 points)
        local_keywords = ['near me', 'nearby', 'local', 'closest', 'around here']
        local_matches = sum(1 for kw in local_keywords if kw in content.lower())
        score += min(local_matches * 2, 10)
        
        return min(score, 100.0)


class ConversationalKeywordScoreAutomator(BaseFieldAutomator):
    """
    Calculates Conversational Keyword Score.
    
    Research basis (2025):
    - 75% local searches via voice by 2025
    - Voice queries are full sentences, not fragments
    - Question-based keywords critical
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="E17",
            name="Conversational Keyword Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=False,
            min_value=0,
            max_value=100
        )
        super().__init__(spec, logger)
        
    def check_dependencies(self, input_data: Dict[str, Any]) -> ValidationResult:
        """Requires: Focus keyword, Targeted voice queries, Content."""
        required_fields = ['A2', 'E2']
        missing = [f for f in required_fields if f not in input_data]
        
        if missing:
            return ValidationResult(False, None, f"Missing: {missing}")
        return ValidationResult(True, None)
    
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        dep_check = self.check_dependencies(input_data)
        if not dep_check.is_valid:
            return dep_check
        score = self._calculate_conversational_score(input_data, context)
        return ValidationResult(True, score)
    
    def _calculate_conversational_score(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> float:
        """
        Calculate conversational keyword score.
        
        Factors:
        1. Question words presence (30 points)
        2. Natural phrasing (25 points)
        3. Long-tail structure (25 points)
        4. Voice query alignment (20 points)
        """
        score = 0.0
        
        focus_kw = str(input_data.get('A2', ''))
        voice_queries = input_data.get('E2', [])
        
        # 1. Question words (30 points)
        question_words = ['how', 'what', 'why', 'when', 'where', 'which', 'who']
        question_matches = sum(1 for word in question_words if word in focus_kw.lower())
        score += question_matches * 4.28  # Up to 30
        
        # 2. Natural phrasing (25 points)
        natural_phrases = [
            'guide to', 'step by step', 'easy way to', 'best way to',
            'tips for', 'how do i', 'what are the'
        ]
        phrase_matches = sum(1 for phrase in natural_phrases if phrase in focus_kw.lower())
        score += phrase_matches * 3.57  # Up to 25
        
        # 3. Long-tail structure (25 points)
        word_count = len(focus_kw.split())
        if word_count >= 4:
            score += 25
        elif word_count >= 3:
            score += 18
        elif word_count >= 2:
            score += 10
        
        # 4. Voice query alignment (20 points)
        if isinstance(voice_queries, list) and voice_queries:
            alignment = sum(1 for vq in voice_queries if focus_kw.lower() in str(vq).lower())
            score += min(alignment * 5, 20)
        
        return min(score, 100.0)
