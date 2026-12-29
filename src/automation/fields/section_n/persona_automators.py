"""
Section N: Professional Persona Automators
Implements N1-N10 fields for professional, experienced human voice with humor.
"""
from typing import Any, Dict, List, Optional
from ..base_automator import (
    BaseFieldAutomator, FieldSpec, FieldType, AutomationLevel, ValidationResult
)
import re
import logging

logger = logging.getLogger(__name__)


class PersonaToneAutomator(BaseFieldAutomator):
    """
    N1: Persona Tone - Professional, Friendly, Authoritative, Conversational.
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="N1",
            name="Persona Tone",
            field_type=FieldType.ENUM,
            automation_level=AutomationLevel.SEMI,
            required=True,
            options=["professional", "friendly", "authoritative", "conversational"]
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        
        if not content:
            return ValidationResult(False, None, "Missing content")
        
        # Detect tone from content
        tone = "professional"  # Default
        
        # Check for conversational markers
        conversational_markers = [
            "you", "your", "let's", "here's", "imagine", "think about",
            "picture this"
        ]
        conversational_count = sum(1 for m in conversational_markers if m in content.lower())
        
        if conversational_count > 3:
            tone = "conversational"
        elif conversational_count > 1:
            tone = "friendly"
        
        # Check for authoritative markers
        authoritative_markers = [
            "must", "should", "critical", "essential", "important",
            "research shows", "studies indicate", "experts agree"
        ]
        auth_count = sum(1 for m in authoritative_markers if m in content.lower())
        
        if auth_count > 3:
            tone = "authoritative"
        
        return ValidationResult(True, tone)


class HumorLevelAutomator(BaseFieldAutomator):
    """
    N2: Humor Level - None, Subtle, Moderate, High.
    Target: 1-2 instances per 1000 words (subtle).
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="N2",
            name="Humor Level",
            field_type=FieldType.ENUM,
            automation_level=AutomationLevel.SEMI,
            required=True,
            options=["none", "subtle", "moderate", "high"]
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        
        if not content:
            return ValidationResult(False, None, "Missing content")
        
        # Detect humor markers
        humor_patterns = [
            r'\b(lol|haha|hehe|😉|😄)\b',  # Explicit humor
            r'\b(funny|amusing|hilarious|joke|witty|humor)\b',  # Mentioned humor
            r'(?<|!>)',  # Rhetorical questions
            r"believe it or not",  # Conversational asides
            r"spoiler alert",  # Playful
            r"confession time",  # Self-deprecating
        ]
        
        humor_count = 0
        for pattern in humor_patterns:
            humor_count += len(re.findall(pattern, content, re.IGNORECASE))
        
        word_count = len(content.split())
        humor_per_1k = humor_count / max(word_count / 1000, 1)
        
        if humor_per_1k > 3:
            level = "high"
        elif humor_per_1k > 1:
            level = "moderate"
        elif humor_per_1k > 0.5:
            level = "subtle"
        else:
            level = "none"
        
        return ValidationResult(True, level)


class ExpertiseLevelAutomator(BaseFieldAutomator):
    """
    N3: Expertise Level - Beginner, Intermediate, Expert, Master.
    Determined by content depth and technical accuracy.
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="N3",
            name="Expertise Level",
            field_type=FieldType.ENUM,
            automation_level=AutomationLevel.SEMI,
            required=True,
            options=["beginner", "intermediate", "expert", "master"]
        )
        super().__init(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        content_depth = input_data.get('C5', '1')  # Content depth
        
        if not content:
            return ValidationResult(False, None, "Missing content")
        
        level = "intermediate"  # Default
        
        # Check for expertise indicators
        word_count = len(content.split())
        
        # Technical terms indicate expertise
        technical_terms = len(re.findall(r'\b(API|algorithm|framework|implementation|architecture|optimization)\b', content, re.IGNORECASE))
        
        # Citations indicate expertise
        citations = len(re.findall(r'\[\d+\]|\([^)]+\d{4}[^)]*\)', content))
        
        # Advanced concepts
        advanced_patterns = len(re.findall(r'\b(because|therefore|consequently|as a result|thus)\b', content, re.IGNORECASE))
        
        expertise_score = 0
        
        if content_depth in ['3', '3 - Extensive']:
            expertise_score += 2
        
        if technical_terms > 5:
            expertise_score += 1
        
        if citations > 2:
            expertise_score += 1
        
        if advanced_patterns > 3:
            expertise_score += 1
        
        if word_count > 2500:
            expertise_score += 1
        
        if expertise_score >= 5:
            level = "master"
        elif expertise_score >= 3:
            level = "expert"
        elif expertise_score >= 1:
            level = "intermediate"
        
        return ValidationResult(True, level)


class PersonalVoiceElementsAutomator(BaseFieldAutomator):
    """
    N4: Personal Voice Elements - Anecdotes, opinions, humor, cultural refs.
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="N4",
            name="Personal Voice Elements",
            field_type=FieldType.ARRAY,
            automation_level=AutomationLevel.SEMI,
            required=True
        )
        super().__init(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        
        if not content:
            return ValidationResult(False, None, "Missing content")
        
        elements = []
        
        # Check for anecdotes
        anecdote_patterns = [
            r'I (once|remember|recall|experienced)',
            r'In my (experience|opinion|view)',
            r'When I (was|worked|started)',
            r'I\'ve (seen|noticed|found)',
            r'Our team (discovered|learned|found)',
            r'Personally, I',
        ]
        
        for pattern in anecdote_patterns:
            if re.search(pattern, content, re.IGNORECASE):
                elements.append("anecdotes")
                break
        
        # Check for opinions
        opinion_patterns = [
            r'I (believe|think|feel)',
            r'in my opinion',
            r'from my perspective',
            r'I would argue',
        ]
        
        for pattern in opinion_patterns:
            if re.search(pattern, content, re.IGNORECASE):
                elements.append("opinions")
                break
        
        # Check for humor
        humor_patterns = [
            r'\b(lol|haha|😉|😄)',
            r'(?<|!>)',
            r"funny enough",
            r"believe it or not",
        ]
        
        for pattern in humor_patterns:
            if re.search(pattern, content, re.IGNORECASE):
                elements.append("humor")
                break
        
        # Check for cultural references
        cultural_patterns = [
            r'\b(movies?|films?|music|songs?|books?)\b',
            r'(like|as|similar to)',
            r'(game of thrones|star wars|marvel)',
        ]
        
        for pattern in cultural_patterns:
            if re.search(pattern, content, re.IGNORECASE):
                elements.append("cultural_refs")
                break
        
        if not elements:
            elements.append("neutral")
        
        return ValidationResult(True, list(set(elements)))


class EmotionalDepthScoreAutomator(BaseFieldAutomator):
    """
    N5: Emotional Depth Score (1-10).
    Measures emotional variety and depth.
    Target: 7+
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="N5",
            name="Emotional Depth Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=True,
            min_value=1,
            max_value=10
        )
        super().__init(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        
        if not content:
            return ValidationResult(False, None, "Missing content")
        
        score = 5.0
        warnings = []
        
        # Check for emotional words
        emotional_words = [
            'love', 'hate', 'fear', 'hope', 'joy', 'sadness', 'anger',
            'excitement', 'passion', 'worry', 'frustration', 'delight',
            'surprise', 'amazing', 'terrible', 'wonderful', 'horrible',
            'beautiful', 'inspiring', 'touching', 'heartbreaking'
        ]
        
        emotional_count = sum(1 for word in emotional_words if word in content.lower())
        score += min(emotional_count * 0.3, 2.0)
        
        # Check for personal pronouns (indicates personal connection)
        personal_pronouns = len(re.findall(r'\b(I|me|my|we|us|our)\b', content, re.IGNORECASE))
        word_count = len(content.split())
        pronoun_ratio = personal_pronouns / max(word_count / 100, 1)
        
        if pronoun_ratio > 2:
            score += 1.5
        elif pronoun_ratio > 1:
            score += 0.5
        else:
            warnings.append("Low personal pronoun usage (may lack emotional depth)")
        
        # Check for exclamation marks (indicates emotion)
        exclamation_count = content.count('!')
        score += min(exclamation_count * 0.2, 1.0)
        
        # Check for questions (engages reader)
        question_count = content.count('?')
        score += min(question_count * 0.1, 0.5)
        
        final_score = max(1, min(10, score))
        
        return ValidationResult(True, round(final_score, 1), warnings=warnings)


class CulturalNuanceScoreAutomator(BaseFieldAutomator):
    """
    N6: Cultural Nuance Score (1-10).
    Measures cultural awareness and references.
    Target: 7+
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="N6",
            name="Cultural Nuance Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=True,
            min_value=1,
            max_value=10
        )
        super().__init(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        
        if not content:
            return ValidationResult(False, None, "Missing content")
        
        score = 5.0
        warnings = []
        
        # Check for cultural references
        cultural_refs = [
            'movie', 'film', 'music', 'song', 'book', 'novel',
            'tv show', 'series', 'celebrity', 'artist', 'band',
            'game', 'sport', 'team', 'athlete', 'brand'
        ]
        
        ref_count = sum(1 for ref in cultural_refs if ref in content.lower())
        score += min(ref_count * 0.3, 1.5)
        
        # Check for idioms/expressions
        idioms = [
            'piece of cake', 'break a leg', 'hit the nail on the head',
            'elephant in the room', 'tip of the iceberg', 'best of both worlds',
            'game changer', 'silver lining', 'rolling with the punches'
        ]
        
        idiom_count = sum(1 for idiom in idioms if idiom in content.lower())
        score += min(idiom_count * 0.5, 1.0)
        
        # Check for regional references
        regional_patterns = [
            r'\b(NYC|New York|LA|Los Angeles|London|Paris|Tokyo)\b',
            r'\b(American|British|European|Asian|Western)\b',
        ]
        
        regional_count = sum(len(re.findall(p, content, re.IGNORECASE)) for p in regional_patterns)
        score += min(regional_count * 0.3, 0.5)
        
        final_score = max(1, min(10, score))
        
        return ValidationResult(True, round(final_score, 1), warnings=warnings)


class AdaptabilityScoreAutomator(BaseFieldAutomator):
    """
    N7: Adaptability Score (1-10).
    Measures how well content adapts to context and audience.
    Target: 7+
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="N7",
            name="Adaptability Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=True,
            min_value=1,
            max_value=10
        )
        super().__init(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        target_audience = input_data.get('C4', '')  # Target audience
        
        if not content:
            return ValidationResult(False, None, "Missing content")
        
        score = 5.0
        warnings = []
        
        # Check for audience-appropriate language
        if target_audience:
            if 'beginner' in target_audience.lower():
                # Should avoid jargon
                jargon_words = ['synergy', 'paradigm', 'leverage', 'optimize', 'implement']
                jargon_count = sum(1 for word in jargon_words if word in content.lower())
                if jargon_count > 3:
                    score -= 1.5
                    warnings.append("Too much jargon for beginner audience")
                else:
                    score += 1.0
            elif 'expert' in target_audience.lower():
                # Should have technical depth
                technical_words = ['API', 'algorithm', 'framework', 'architecture']
                technical_count = sum(1 for word in technical_words if word in content.lower())
                if technical_count > 2:
                    score += 1.0
                else:
                    warnings.append("May lack technical depth for expert audience")
        
        # Check for context switching (adapts to different contexts)
        context_markers = [
            'however', 'on the other hand', 'alternatively', 'in contrast',
            'similarly', 'likewise', 'for example', 'for instance'
        ]
        
        context_count = sum(1 for marker in context_markers if marker in content.lower())
        score += min(context_count * 0.2, 1.0)
        
        final_score = max(1, min(10, score))
        
        return ValidationResult(True, round(final_score, 1), warnings=warnings)


class PersonalInsightCountAutomator(BaseFieldAutomator):
    """
    N8: Personal Insight Count.
    Number of personal insights/anecdotes.
    Target: 1-2 per 1000 words.
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="N8",
            name="Personal Insight Count",
            field_type=FieldType.INTEGER,
            automation_level=AutomationLevel.AUTO,
            required=True,
            min_value=0
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        
        if not content:
            return ValidationResult(False, None, "Missing content")
        
        # Count personal insight markers
        insight_patterns = [
            r'I (once|remember|recall|experienced)',
            r'In my (experience|opinion|view)',
            r'When I (was|worked|started)',
            r'I\'ve (seen|noticed|found)',
            r'Our team (discovered|learned|found)',
            r'Personally, I',
            r'I learned',
            r'I discovered',
        ]
        
        count = 0
        for pattern in insight_patterns:
            count += len(re.findall(pattern, content, re.IGNORECASE))
        
        return ValidationResult(True, count)


class HumorInstancesAutomator(BaseFieldAutomator):
    """
    N9: Humor Instances.
    Number of appropriate humor elements.
    Target: 1-2 per 1000 words (subtle).
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="N9",
            name="Humor Instances",
            field_type=FieldType.INTEGER,
            automation_level=AutomationLevel.AUTO,
            required=True,
            min_value=0
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        
        if not content:
            return ValidationResult(False, None, "Missing content")
        
        # Count humor markers
        humor_patterns = [
            r'\b(lol|haha|hehe|😉|😄)\b',
            r'(?<|!>)',
            r"funny enough",
            r"believe it or not",
            r"spoiler alert",
            r"confession time",
            r"plot twist",
            r"here's the thing",
        ]
        
        count = 0
        for pattern in humor_patterns:
            count += len(re.findall(pattern, content, re.IGNORECASE))
        
        return ValidationResult(True, count)


class VoiceAuthenticityScoreAutomator(BaseFieldAutomator):
    """
    N10: Voice Authenticity Score (1-10).
    Measures how authentic/human the voice sounds.
    Target: 8+
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="N10",
            name="Voice Authenticity Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=True,
            min_value=1,
            max_value=10
        )
        super().__init(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        
        if not content:
            return ValidationResult(False, None, "Missing content")
        
        score = 5.0
        warnings = []
        
        # Penalize AI patterns (robotic)
        ai_patterns = [
            (r'\bin addition\b', -0.5),
            (r'\bmoreover\b', -0.5),
            (r'\bfurthermore\b', -0.4),
            (r'\badditionally\b', -0.4),
            (r'\bin conclusion\b', -0.3),
            (r'\bto summarize\b', -0.3),
            (r'\bit is important to note that\b', -0.5),
            (r'\bplays a crucial role\b', -0.4),
        ]
        
        for pattern, penalty in ai_patterns:
            matches = len(re.findall(pattern, content, re.IGNORECASE))
            score += matches * penalty
        
        # Reward human patterns
        human_patterns = [
            (r'!', 0.2),  # Exclamation
            (r'\?', 0.1),  # Question
            (r"'(re|ve|ll|d|m|s)", 0.15),  # Contractions
            (r'"[^"]{10,}"', 0.2),  # Quotes
            (r'\.\.\.', 0.1),  # Ellipsis
            (r'\b(I think|I believe|in my experience)\b', 0.3),  # Personal
        ]
        
        for pattern, bonus in human_patterns:
            matches = len(re.findall(pattern, content, re.IGNORECASE))
            score += min(matches * bonus, 1.5)
        
        # Check sentence variety (humans vary, AI is uniform)
        sentences = re.split(r'[.!?]+', content)
        if len(sentences) > 5:
            lengths = [len(s.split()) for s in sentences if s.strip()]
            if lengths:
                avg = sum(lengths) / len(lengths)
                if avg > 0:
                    std_dev = (sum((l - avg) ** 2 for l in lengths) / len(lengths)) ** 0.5
                    cv = std_dev / avg
                    if cv > 0.6:
                        score += 1.5
                    elif cv > 0.4:
                        score += 0.5
                    else:
                        warnings.append("Uniform sentence lengths (AI pattern)")
        
        final_score = max(1, min(10, score))
        
        return ValidationResult(True, round(final_score, 1), warnings=warnings)
