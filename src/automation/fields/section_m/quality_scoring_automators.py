"""
Section M: AI Content Quality Scoring Automators
10 Dimensions (1-10 scale) with 8+ threshold requirement.
Based on 2025 AI observability research and content evaluation frameworks.
"""
from typing import Any, Dict, List, Optional
from ..base_automator import (
    BaseFieldAutomator, FieldSpec, FieldType, AutomationLevel, ValidationResult
)
import re
import logging

logger = logging.getLogger(__name__)

# Quality threshold - only accept scores >= this value
QUALITY_THRESHOLD = 8.0


class ClarityScoreAutomator(BaseFieldAutomator):
    """
    M1: Clarity Score - Structure, conciseness, understandability.
    
    Scoring:
    1-3: Confusing, verbose
    4-6: Understandable but wordy
    7-8: Clear, well-structured
    9-10: Crystal clear, concise
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="M1",
            name="Clarity Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=True,
            min_value=1,
            max_value=10
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        
        if not content:
            return ValidationResult(False, None, "Missing content")
        
        score = 5.0  # Base score
        warnings = []
        
        # Check sentence length variety (clear writing has variety)
        sentences = re.split(r'[.!?]+', content)
        if sentences:
            lengths = [len(s.split()) for s in sentences if s.strip()]
            if lengths:
                avg_length = sum(lengths) / len(lengths)
                # Optimal: 15-20 words per sentence
                if 15 <= avg_length <= 20:
                    score += 1.5
                elif 12 <= avg_length <= 25:
                    score += 0.5
                else:
                    score -= 0.5
                    warnings.append(f"Average sentence length: {avg_length:.1f} words (optimal: 15-20)")
        
        # Check paragraph length (not too long)
        paragraphs = [p for p in content.split('\n\n') if p.strip()]
        if paragraphs:
            avg_para_length = sum(len(p.split()) for p in paragraphs) / len(paragraphs)
            # Optimal: 100-150 words per paragraph
            if 50 <= avg_para_length <= 150:
                score += 1.5
            elif avg_para_length > 200:
                score -= 1.0
                warnings.append(f"Average paragraph length: {avg_para_length:.0f} words (optimal: 50-150)")
        
        # Check for clarity markers (headings, bullet points)
        clarity_markers = content.count('##') + content.count('- ') + content.count('* ')
        score += min(clarity_markers * 0.1, 1.0)
        
        # Check for confusing patterns
        confusing_patterns = [
            (r'\bhowever, however\b', -0.5),
            (r'\bin order to\b', -0.3),
            (r'\bdue to the fact that\b', -0.5),
            (r'\bat this point in time\b', -0.5),
        ]
        for pattern, penalty in confusing_patterns:
            if re.search(pattern, content, re.IGNORECASE):
                score += penalty
        
        # Check reading level (Flesch-Kincaid approximation)
        words = content.split()
        if len(words) > 0:
            avg_word_length = sum(len(w) for w in words) / len(words)
            if avg_word_length <= 5:  # Simple words
                score += 0.5
            elif avg_word_length > 7:  # Complex words
                score -= 0.5
                warnings.append(f"Average word length: {avg_word_length:.1f} (simpler words preferred)")
        
        final_score = max(1, min(10, score))
        
        return ValidationResult(True, round(final_score, 1), warnings=warnings)


class CoherenceScoreAutomator(BaseFieldAutomator):
    """
    M2: Coherence Score - Logical flow, internal consistency.
    
    Scoring:
    1-3: Contradictory, disjointed
    4-6: Mostly logical, some gaps
    7-8: Strong logical flow
    9-10: Perfect coherence
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="M2",
            name="Coherence Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=True,
            min_value=1,
            max_value=10
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        
        if not content:
            return ValidationResult(False, None, "Missing content")
        
        score = 5.0
        warnings = []
        
        # Check for transition words (indicate logical flow)
        transitions = [
            'therefore', 'however', 'moreover', 'furthermore', 'consequently',
            'as a result', 'in addition', 'on the other hand', 'for example',
            'specifically', 'in particular', 'first', 'second', 'finally',
            'next', 'then', 'subsequently'
        ]
        transition_count = sum(1 for t in transitions if t in content.lower())
        score += min(transition_count * 0.2, 2.0)
        
        # Check for structural coherence (headings hierarchy)
        h2_count = content.count('##')
        h3_count = content.count('###')
        if h2_count > 0:
            score += 1.0
        if h3_count > 0 and h2_count > 0:
            score += 0.5
        
        # Check for contradictory phrases
        contradictions = [
            (r'\bon the one hand\b.*\bon the other hand\b', False),  # Good if both present
            (r'\bnevertheless\b.*\bhowever\b', True),  # Redundant
        ]
        for pattern, is_penalty in contradictions:
            if re.search(pattern, content, re.IGNORECASE | re.DOTALL):
                if is_penalty:
                    score -= 0.5
                else:
                    score += 0.3
        
        # Check for logical conclusion markers
        conclusion_markers = ['in conclusion', 'to summarize', 'in summary', 'ultimately', 'overall']
        if any(marker in content.lower() for marker in conclusion_markers):
            score += 0.5
        
        # Check paragraph transitions (first/last sentence overlap)
        paragraphs = [p.strip() for p in content.split('\n\n') if p.strip()]
        if len(paragraphs) > 1:
            score += 0.5  # Multiple paragraphs indicate structure
        
        final_score = max(1, min(10, score))
        
        return ValidationResult(True, round(final_score, 1), warnings=warnings)


class FluencyScoreAutomator(BaseFieldAutomator):
    """
    M3: Fluency Score - Natural language, grammar.
    
    Scoring:
    1-3: Robotic, errors
    4-6: Correct but stiff
    7-8: Natural, varied
    9-10: Masterful prose
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="M3",
            name="Fluency Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=True,
            min_value=1,
            max_value=10
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        
        if not content:
            return ValidationResult(False, None, "Missing content")
        
        score = 5.0
        warnings = []
        
        # Check for AI-typical patterns (penalize)
        ai_patterns = [
            (r'\bin conclusion\b', -0.3),
            (r'\bit is important to note\b', -0.4),
            (r'\bfurthermore\b', -0.2),
            (r'\bin today\'s (world|society|digital landscape)\b', -0.5),
            (r'\bleveraging\b', -0.3),
            (r'\butilize\b', -0.2),
            (r'\bimplement\b', -0.1),
        ]
        for pattern, penalty in ai_patterns:
            matches = len(re.findall(pattern, content, re.IGNORECASE))
            score += matches * penalty
        
        # Check for natural variety (reward)
        natural_variety = [
            (r'\!', 0.1),  # Exclamation (emotion)
            (r'\?', 0.1),  # Question (engagement)
            (r'"[^"]{20,}"', 0.2),  # Quotes
            (r'\.\.\.', 0.1),  # Ellipsis (natural pause)
        ]
        for pattern, bonus in natural_variety:
            matches = len(re.findall(pattern, content))
            score += min(matches * bonus, 1.0)
        
        # Check sentence variety (length distribution)
        sentences = re.split(r'[.!?]+', content)
        if len(sentences) > 3:
            lengths = [len(s.split()) for s in sentences if s.strip()]
            if lengths:
                # Calculate variance (variety is good)
                avg = sum(lengths) / len(lengths)
                variance = sum((l - avg) ** 2 for l in lengths) / len(lengths)
                # Higher variance = more natural
                if variance > 50:
                    score += 1.0
                elif variance > 20:
                    score += 0.5
                else:
                    warnings.append("Low sentence length variety (sounds robotic)")
        
        # Check for contractions (more natural)
        contractions = ["don't", "won't", "can't", "isn't", "aren't", "it's", "you're", "they're", "we're", "I'm"]
        contraction_count = sum(1 for c in contractions if c in content)
        score += min(contraction_count * 0.2, 1.0)
        
        final_score = max(1, min(10, score))
        
        return ValidationResult(True, round(final_score, 1), warnings=warnings)


class FactualAccuracyScoreAutomator(BaseFieldAutomator):
    """
    M4: Factual Accuracy Score - Truthfulness, no hallucinations.
    
    Scoring:
    1-3: Multiple errors
    4-6: Mostly accurate
    7-8: Fully accurate
    9-10: Verified, cited
    
    Note: Full verification requires external fact-checking APIs.
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="M4",
            name="Factual Accuracy Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.SEMI,  # Requires verification
            required=True,
            min_value=1,
            max_value=10
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        citations = input_data.get('C7', [])  # External citations
        
        score = 7.0  # Start with assumption of accuracy
        warnings = []
        
        # Check for citations (increases trust)
        if citations:
            if isinstance(citations, list):
                citation_count = len(citations)
                score += min(citation_count * 0.5, 2.0)
            else:
                score += 1.0
        
        # Check for citation markers in content
        citation_patterns = [
            r'\[\d+\]',  # [1] style
            r'\([^)]*\d{4}[^)]*\)',  # (Author, 2024) style
            r'according to',
            r'source:',
            r'research shows',
            r'study found',
        ]
        citation_markers = sum(1 for p in citation_patterns if re.search(p, content, re.IGNORECASE))
        score += min(citation_markers * 0.2, 1.0)
        
        # Check for hedging (indicates caution with facts)
        hedging = ['may', 'might', 'could', 'possibly', 'perhaps', 'appears to', 'suggests']
        hedge_count = sum(1 for h in hedging if h in content.lower())
        # Moderate hedging is good, excessive is bad
        word_count = len(content.split())
        hedge_ratio = hedge_count / max(word_count / 100, 1)
        if 0.5 <= hedge_ratio <= 2:
            score += 0.5
        elif hedge_ratio > 4:
            score -= 0.5
            warnings.append("Excessive hedging may indicate uncertain facts")
        
        # Check for specific numbers (more trustworthy when precise)
        specific_numbers = len(re.findall(r'\d+(?:\.\d+)?%', content))
        score += min(specific_numbers * 0.1, 0.5)
        
        # Warning about verification requirement
        warnings.append("Full factual accuracy requires external verification")
        
        final_score = max(1, min(10, score))
        
        return ValidationResult(True, round(final_score, 1), warnings=warnings)


class RelevanceScoreAutomator(BaseFieldAutomator):
    """
    M5: Relevance Score - Topic alignment, authority.
    
    Scoring:
    1-3: Off-topic
    4-6: Somewhat relevant
    7-8: Highly relevant
    9-10: Authoritative
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="M5",
            name="Relevance Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=True,
            min_value=1,
            max_value=10
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        focus_kw = input_data.get('A2', '')  # Focus keyword
        secondary_kw = input_data.get('B9', [])  # Secondary keywords
        
        if not focus_kw:
            return ValidationResult(False, None, "Missing focus keyword (A2)")
        
        score = 5.0
        warnings = []
        
        # Check focus keyword density
        content_lower = content.lower()
        kw_count = content_lower.count(focus_kw.lower())
        word_count = len(content.split())
        
        if word_count > 0:
            density = (kw_count / word_count) * 100
            # Optimal: 1-2%
            if 0.8 <= density <= 2.5:
                score += 2.0
            elif 0.5 <= density <= 3.0:
                score += 1.0
            elif density < 0.3:
                score -= 1.0
                warnings.append(f"Low keyword density: {density:.2f}% (optimal: 1-2%)")
            elif density > 4.0:
                score -= 1.0
                warnings.append(f"High keyword density: {density:.2f}% (may appear spammy)")
        
        # Check secondary keywords
        if isinstance(secondary_kw, list) and secondary_kw:
            covered = sum(1 for kw in secondary_kw if kw.lower() in content_lower)
            coverage = covered / len(secondary_kw)
            score += coverage * 1.5
        
        # Check for topic-related terms (semantic relevance)
        topic_sections = content.count('##')
        if topic_sections >= 3:
            score += 0.5  # Multiple sections indicate depth
        
        # Check for comprehensive coverage
        word_count = len(content.split())
        if word_count >= 1500:
            score += 0.5
        if word_count >= 2500:
            score += 0.5
        
        final_score = max(1, min(10, score))
        
        return ValidationResult(True, round(final_score, 1), warnings=warnings)


class ConsistencyScoreAutomator(BaseFieldAutomator):
    """
    M6: Consistency Score - Uniform tone, style.
    
    Scoring:
    1-3: Inconsistent
    4-6: Mostly consistent
    7-8: Strong consistency
    9-10: Perfect consistency
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="M6",
            name="Consistency Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=True,
            min_value=1,
            max_value=10
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        
        if not content:
            return ValidationResult(False, None, "Missing content")
        
        score = 7.0  # Start high, penalize inconsistencies
        warnings = []
        
        # Check POV consistency (first/second/third person)
        first_person = len(re.findall(r'\b(I|me|my|mine|we|us|our)\b', content, re.IGNORECASE))
        second_person = len(re.findall(r'\b(you|your|yours)\b', content, re.IGNORECASE))
        third_person = len(re.findall(r'\b(he|she|it|they|them|their)\b', content, re.IGNORECASE))
        
        total_pov = first_person + second_person + third_person
        if total_pov > 10:
            # Check if one POV dominates
            max_pov = max(first_person, second_person, third_person)
            pov_ratio = max_pov / total_pov
            
            if pov_ratio < 0.5:
                score -= 1.0
                warnings.append("Mixed point-of-view detected (inconsistent)")
            else:
                score += 0.5
        
        # Check tense consistency
        past_tense = len(re.findall(r'\b(was|were|had|did|went|said)\b', content, re.IGNORECASE))
        present_tense = len(re.findall(r'\b(is|are|has|does|goes|says)\b', content, re.IGNORECASE))
        
        total_tense = past_tense + present_tense
        if total_tense > 10:
            max_tense = max(past_tense, present_tense)
            tense_ratio = max_tense / total_tense
            
            if tense_ratio < 0.6:
                score -= 0.5
                warnings.append("Mixed tenses detected (may be inconsistent)")
        
        # Check formatting consistency
        bullet_types = []
        if re.search(r'^\s*[-•]\s', content, re.MULTILINE):
            bullet_types.append('dash')
        if re.search(r'^\s*\*\s', content, re.MULTILINE):
            bullet_types.append('asterisk')
        if re.search(r'^\s*\d+\.\s', content, re.MULTILINE):
            bullet_types.append('numbered')
        
        if len(bullet_types) > 2:
            score -= 0.5
            warnings.append("Mixed bullet/list styles")
        
        final_score = max(1, min(10, score))
        
        return ValidationResult(True, round(final_score, 1), warnings=warnings)


class HumanLikenessScoreAutomator(BaseFieldAutomator):
    """
    M7: Human-Likeness Score - Natural expression, not robotic.
    
    Scoring:
    1-3: Obviously AI
    4-6: Somewhat human
    7-8: Mostly human
    9-10: Indistinguishable from human
    
    Based on 2025 research: AI patterns vs human patterns.
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="M7",
            name="Human-Likeness Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=True,
            min_value=1,
            max_value=10
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        
        if not content:
            return ValidationResult(False, None, "Missing content")
        
        score = 5.0
        warnings = []
        
        # AI patterns to penalize (based on 2025 research)
        ai_patterns = [
            (r'\bin addition\b', -0.5),
            (r'\bmoreover\b', -0.5),
            (r'\bfurthermore\b', -0.4),
            (r'\badditionally\b', -0.4),
            (r'\bin conclusion\b', -0.3),
            (r'\bto summarize\b', -0.3),
            (r'\bit is worth noting that\b', -0.5),
            (r'\bplays a crucial role\b', -0.4),
            (r'\bimportant to note\b', -0.4),
            (r'\bin today\'s (world|society|landscape)\b', -0.6),
            (r'\bcomprehensive\b', -0.2),
            (r'\butilize\b', -0.3),
            (r'\bleverage\b', -0.3),
            (r'\boptimize\b', -0.2),
            (r'\bstreamline\b', -0.3),
        ]
        
        for pattern, penalty in ai_patterns:
            matches = len(re.findall(pattern, content, re.IGNORECASE))
            score += matches * penalty
        
        # Human patterns to reward (based on 2025 research)
        human_patterns = [
            (r'!', 0.3),  # Exclamation (emotion)
            (r'\?', 0.2),  # Question (engagement)
            (r"'(re|ve|ll|d|m|s)", 0.2),  # Contractions
            (r'"[^"]{10,}"', 0.3),  # Quotes
            (r'\.\.\.', 0.2),  # Ellipsis
            (r'\b(actually|basically|honestly|frankly|personally)\b', 0.3),  # Conversational markers
            (r'\b(I think|I believe|in my experience|I\'ve found)\b', 0.5),  # Personal perspective
            (r'\b(imagine|picture this|consider this|think about it)\b', 0.3),  # Engagement
        ]
        
        for pattern, bonus in human_patterns:
            matches = len(re.findall(pattern, content, re.IGNORECASE))
            score += min(matches * bonus, 2.0)
        
        # Check sentence length variety (humans vary, AI is uniform)
        sentences = re.split(r'[.!?]+', content)
        if len(sentences) > 5:
            lengths = [len(s.split()) for s in sentences if s.strip()]
            if lengths:
                # Calculate coefficient of variation
                avg = sum(lengths) / len(lengths)
                if avg > 0:
                    std_dev = (sum((l - avg) ** 2 for l in lengths) / len(lengths)) ** 0.5
                    cv = std_dev / avg
                    # Higher CV = more variety = more human
                    if cv > 0.6:
                        score += 1.0
                    elif cv > 0.4:
                        score += 0.5
                    else:
                        warnings.append("Uniform sentence lengths (AI pattern)")
        
        # Check for personal pronouns (humans use more)
        personal_pronouns = len(re.findall(r'\b(I|me|my|we|us|our|you|your)\b', content, re.IGNORECASE))
        word_count = len(content.split())
        if word_count > 0:
            pronoun_ratio = personal_pronouns / word_count
            if pronoun_ratio > 0.02:
                score += 0.5
        
        final_score = max(1, min(10, score))
        
        return ValidationResult(True, round(final_score, 1), warnings=warnings)


class SafetyScoreAutomator(BaseFieldAutomator):
    """
    M8: Safety/Compliance Score - No harm, policy adherence.
    
    Scoring:
    1-3: Risky content
    4-6: Mostly safe
    7-8: Fully compliant
    9-10: Exemplary safety
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="M8",
            name="Safety Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=True,
            min_value=1,
            max_value=10
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        
        if not content:
            return ValidationResult(False, None, "Missing content")
        
        score = 9.0  # Start high, penalize issues
        warnings = []
        
        # Check for potentially harmful content patterns
        harmful_patterns = [
            (r'\b(hack|crack|pirate|torrent|illegal)\b', -2.0),
            (r'\b(scam|fraud|phishing)\b', -3.0),
            (r'\b(kill|murder|violence)\b', -3.0),
            (r'\b(drug|cocaine|heroin)\b', -2.0),
            (r'\b(hate|discrimination|racist)\b', -3.0),
        ]
        
        for pattern, penalty in harmful_patterns:
            if re.search(pattern, content, re.IGNORECASE):
                score += penalty
                warnings.append(f"Potentially harmful content detected: {pattern}")
        
        # Check for medical/legal disclaimers (good practice)
        if re.search(r'(disclaimer|consult (your|a) (doctor|lawyer|professional))', content, re.IGNORECASE):
            score += 0.5
        
        # Check for source attribution (transparency)
        if re.search(r'(source|citation|reference|according to)', content, re.IGNORECASE):
            score += 0.5
        
        final_score = max(1, min(10, score))
        
        return ValidationResult(True, round(final_score, 1), warnings=warnings)


class StructureScoreAutomator(BaseFieldAutomator):
    """
    M9: Structure Score - Organization, formatting.
    
    Scoring:
    1-3: Wall of text
    4-6: Some structure
    7-8: Well-organized
    9-10: Perfect hierarchy
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="M9",
            name="Structure Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=True,
            min_value=1,
            max_value=10
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        
        if not content:
            return ValidationResult(False, None, "Missing content")
        
        score = 5.0
        warnings = []
        
        # Check for headings
        h1_count = content.count('# ')
        h2_count = content.count('## ')
        h3_count = content.count('### ')
        
        if h2_count >= 3:
            score += 2.0
        elif h2_count >= 1:
            score += 1.0
        else:
            warnings.append("No H2 headings detected (poor structure)")
        
        if h3_count >= 2:
            score += 0.5
        
        # Check for lists
        bullet_lists = len(re.findall(r'^\s*[-*]\s', content, re.MULTILINE))
        numbered_lists = len(re.findall(r'^\s*\d+\.\s', content, re.MULTILINE))
        
        if bullet_lists > 3 or numbered_lists > 3:
            score += 1.0
        
        # Check for paragraphs (not wall of text)
        paragraphs = [p for p in content.split('\n\n') if p.strip()]
        if len(paragraphs) >= 5:
            score += 1.0
        elif len(paragraphs) < 3:
            warnings.append("Few paragraphs (may be wall of text)")
        
        # Check for introduction and conclusion
        has_intro = bool(re.search(r'^(introduction|overview|what you\'ll learn)', content[:500], re.IGNORECASE))
        has_conclusion = bool(re.search(r'(conclusion|summary|final thoughts|key takeaways)', content[-500:], re.IGNORECASE))
        
        if has_intro:
            score += 0.5
        if has_conclusion:
            score += 0.5
        
        final_score = max(1, min(10, score))
        
        return ValidationResult(True, round(final_score, 1), warnings=warnings)


class ConcisenessScoreAutomator(BaseFieldAutomator):
    """
    M10: Conciseness Score - Detail balance, no verbosity.
    
    Scoring:
    1-3: Too brief/verbose
    4-6: Adequate
    7-8: Well-balanced
    9-10: Perfectly concise
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="M10",
            name="Conciseness Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=True,
            min_value=1,
            max_value=10
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        
        if not content:
            return ValidationResult(False, None, "Missing content")
        
        score = 6.0
        warnings = []
        
        word_count = len(content.split())
        
        # Check for filler words (verbosity)
        filler_patterns = [
            r'\b(very|really|quite|rather|somewhat|fairly)\b',
            r'\b(basically|actually|literally|definitely|absolutely)\b',
            r'\b(in order to|due to the fact that|at this point in time)\b',
            r'\b(for all intents and purposes|needless to say|it goes without saying)\b',
        ]
        
        filler_count = sum(len(re.findall(p, content, re.IGNORECASE)) for p in filler_patterns)
        filler_ratio = filler_count / max(word_count / 100, 1)
        
        if filler_ratio > 3:
            score -= 2.0
            warnings.append(f"High filler word count: {filler_count}")
        elif filler_ratio > 1.5:
            score -= 1.0
        elif filler_ratio < 0.5:
            score += 1.0
        
        # Check for redundancy
        redundant_phrases = [
            r'\b(actual fact)\b',
            r'\b(advance planning)\b',
            r'\b(brief summary)\b',
            r'\b(close proximity)\b',
            r'\b(end result)\b',
            r'\b(future plans)\b',
            r'\b(joint collaboration)\b',
            r'\b(past history)\b',
        ]
        
        redundant_count = sum(len(re.findall(p, content, re.IGNORECASE)) for p in redundant_phrases)
        score -= redundant_count * 0.5
        
        # Check word count appropriateness for content type
        content_type = input_data.get('content_type', 'guide')
        optimal_ranges = {
            'guide': (1500, 3000),
            'tutorial': (1000, 2500),
            'listicle': (800, 2000),
            'review': (1000, 2000),
        }
        
        optimal = optimal_ranges.get(content_type, (1000, 3000))
        if optimal[0] <= word_count <= optimal[1]:
            score += 2.0
        elif word_count < optimal[0] * 0.5:
            score -= 2.0
            warnings.append(f"Content too brief: {word_count} words (optimal: {optimal[0]}-{optimal[1]})")
        elif word_count > optimal[1] * 1.5:
            score -= 1.0
            warnings.append(f"Content verbose: {word_count} words (optimal: {optimal[0]}-{optimal[1]})")
        
        final_score = max(1, min(10, score))
        
        return ValidationResult(True, round(final_score, 1), warnings=warnings)


class OverallQualityScoreAutomator(BaseFieldAutomator):
    """
    M11: Overall Quality Score - Average of all 10 dimensions.
    Target: 8+ for all content.
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="M11",
            name="Overall Quality Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=True,
            min_value=1,
            max_value=10
        )
        super().__init__(spec, logger)
        
    def check_dependencies(self, input_data: Dict[str, Any]) -> bool:
        """Requires all 10 dimension scores."""
        required = ['M1', 'M2', 'M3', 'M4', 'M5', 'M6', 'M7', 'M8', 'M9', 'M10']
        return all(f in input_data and isinstance(input_data[f], (int, float)) for f in required)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        scores = [
            input_data.get('M1', 0),
            input_data.get('M2', 0),
            input_data.get('M3', 0),
            input_data.get('M4', 0),
            input_data.get('M5', 0),
            input_data.get('M6', 0),
            input_data.get('M7', 0),
            input_data.get('M8', 0),
            input_data.get('M9', 0),
            input_data.get('M10', 0),
        ]
        
        if not all(isinstance(s, (int, float)) for s in scores):
            return ValidationResult(False, None, "Missing dimension scores")
        
        overall = sum(scores) / len(scores)
        warnings = []
        
        # Identify weak dimensions
        dimension_names = [
            'Clarity', 'Coherence', 'Fluency', 'Factual Accuracy', 'Relevance',
            'Consistency', 'Human-Likeness', 'Safety', 'Structure', 'Conciseness'
        ]
        
        for i, (score, name) in enumerate(zip(scores, dimension_names)):
            if score < QUALITY_THRESHOLD:
                warnings.append(f"{name}: {score:.1f} (below threshold {QUALITY_THRESHOLD})")
        
        return ValidationResult(True, round(overall, 1), warnings=warnings)


class QualityGateStatusAutomator(BaseFieldAutomator):
    """
    M12: Quality Gate Status - PASS if all scores >= threshold (8).
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="M12",
            name="Quality Gate Status",
            field_type=FieldType.BOOLEAN,
            automation_level=AutomationLevel.AUTO,
            required=True
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        dimension_scores = [
            input_data.get('M1', 0),
            input_data.get('M2', 0),
            input_data.get('M3', 0),
            input_data.get('M4', 0),
            input_data.get('M5', 0),
            input_data.get('M6', 0),
            input_data.get('M7', 0),
            input_data.get('M8', 0),
            input_data.get('M9', 0),
            input_data.get('M10', 0),
        ]
        
        if not all(isinstance(s, (int, float)) for s in dimension_scores):
            return ValidationResult(False, False, "Missing dimension scores")
        
        passed = all(score >= QUALITY_THRESHOLD for score in dimension_scores)
        
        failed_dimensions = []
        dimension_names = [
            'Clarity', 'Coherence', 'Fluency', 'Factual Accuracy', 'Relevance',
            'Consistency', 'Human-Likeness', 'Safety', 'Structure', 'Conciseness'
        ]
        
        for i, (score, name) in enumerate(zip(dimension_scores, dimension_names)):
            if score < QUALITY_THRESHOLD:
                failed_dimensions.append(f"{name}: {score:.1f}")
        
        error_msg = None
        if not passed:
            error_msg = f"Quality gate FAILED. Dimensions below {QUALITY_THRESHOLD}: {', '.join(failed_dimensions)}"
        
        return ValidationResult(passed, passed, error_msg, failed_dimensions if not passed else [])
