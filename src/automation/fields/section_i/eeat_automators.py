"""
E-E-A-T (Experience, Expertise, Authoritativeness, Trustworthiness) Field Automators
Based on 2025 research: E-E-A-T evaluated for EVERY query since 2022, Trustworthiness most critical.
"""
from typing import Any, Dict, List, Optional
from ..base_automator import (
    BaseFieldAutomator, FieldSpec, FieldType, AutomationLevel, ValidationResult
)
import re
import json
import logging

logger = logging.getLogger(__name__)


class EEATScoreAutomator(BaseFieldAutomator):
    """
    Calculates overall E-E-A-T Score based on Google Quality Rater Guidelines.
    
    Research basis (2025):
    - E-E-A-T evaluated for EVERY query since 2022
    - Trustworthiness is the most critical factor
    - 16 quality signals identified
    - Focus on Who (creator), How (production method), Why (purpose)
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="I1",
            name="E-E-A-T Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=False,
            min_value=0,
            max_value=100
        )
        super().__init__(spec, logger)
        
    def check_dependencies(self, input_data: Dict[str, Any]) -> ValidationResult:
        """Requires: Author info, Content quality, External signals."""
        # Can calculate with partial data
        return ValidationResult(True, None)
    
    def _calculate_eeat_score(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> float:
        """
        Calculate E-E-A-T score based on 16 quality signals.
        
        Components (weighted by importance):
        1. Trustworthiness (40 points) - Most critical
        2. Authoritativeness (25 points)
        3. Expertise (20 points)
        4. Experience (15 points)
        """
        score = 0.0
        
        # 1. Trustworthiness (40 points) - Most critical
        trust_signals = [
            ('https', input_data.get('D8', '').startswith('TLS')),  # HTTPS/TLS
            ('accurate_info', bool(input_data.get('C7'))),  # Citations
            ('transparent', bool(input_data.get('author_bio'))),  # Author transparency
            ('no_deceptive', self._check_no_deceptive_content(input_data)),
            ('clear_sourcing', bool(input_data.get('C7'))),  # External citations
            ('contact_info', bool(input_data.get('contact_page'))),  # Contact info
        ]
        trust_score = sum(5.71 for _, present in trust_signals if present)
        score += min(trust_score, 40)
        
        # 2. Authoritativeness (25 points)
        authority_signals = [
            ('backlinks', input_data.get('backlink_count', 0) > 10),
            ('mentions', input_data.get('mention_count', 0) > 5),
            ('awards', bool(input_data.get('awards'))),
            ('media_citations', bool(input_data.get('media_citations'))),
            ('speaker_events', bool(input_data.get('speaking_engagements'))),
        ]
        authority_score = sum(5 for _, present in authority_signals if present)
        score += min(authority_score, 25)
        
        # 3. Expertise (20 points)
        expertise_signals = [
            ('author_quals', bool(input_data.get('author_qualifications'))),
            ('detailed_content', input_data.get('C5', '1') in ['3', '3 - Extensive']),
            ('technical_depth', self._check_technical_depth(input_data)),
            ('industry_knowledge', bool(input_data.get('industry_terms'))),
        ]
        expertise_score = sum(5 for _, present in expertise_signals if present)
        score += min(expertise_score, 20)
        
        # 4. Experience (15 points)
        experience_signals = [
            ('firsthand', bool(input_data.get('firsthand_experience'))),
            ('case_studies', bool(input_data.get('case_studies'))),
            ('personal_anecdotes', self._check_personal_anecdotes(input_data)),
        ]
        experience_score = sum(5 for _, present in experience_signals if present)
        score += min(experience_score, 15)
        
        return min(score, 100.0)
    
    def _check_no_deceptive_content(self, input_data: Dict[str, Any]) -> bool:
        """Check for deceptive content patterns."""
        content = str(input_data.get('post_content', '')).lower()
        deceptive_patterns = [
            'click here now', 'limited time offer', 'act immediately',
            'you won\'t believe', 'shocking truth', 'secret revealed'
        ]
        return not any(pattern in content for pattern in deceptive_patterns)
    
    def _check_technical_depth(self, input_data: Dict[str, Any]) -> bool:
        """Check for technical depth in content."""
        content = str(input_data.get('post_content', ''))
        # Check for technical indicators
        technical_indicators = [
            len(re.findall(r'\d+%|\d+\.\d+', content)) > 2,  # Statistics
            len(re.findall(r'[A-Z]{2,}', content)) > 3,  # Acronyms
            bool(re.search(r'step \d+|phase \d+', content)),  # Process
        ]
        return sum(technical_indicators) >= 2
    
    def _check_personal_anecdotes(self, input_data: Dict[str, Any]) -> bool:
        """Check for personal anecdotes/experience."""
        content = str(input_data.get('post_content', '')).lower()
        experience_indicators = [
            'in my experience', 'i found that', 'when i tried',
            'our team discovered', 'we learned', 'i\'ve seen'
        ]
        return any(indicator in content for indicator in experience_indicators)


class AuthorSchemaAutomator(BaseFieldAutomator):
    """
    Generates Person schema for author E-E-A-T.
    
    Research basis (2025):
    - Detailed author bios with qualifications required
    - Author Schema helps with Knowledge Panel eligibility
    - sameAs links to verified profiles critical
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="I2",
            name="Author Schema (Person)",
            field_type=FieldType.OBJECT,
            automation_level=AutomationLevel.AUTO,
            required=False
        )
        super().__init__(spec, logger)
        
    def check_dependencies(self, input_data: Dict[str, Any]) -> ValidationResult:
        """Requires: Author information."""
        if not input_data.get('author_name'):
            return ValidationResult(False, None, "Missing author_name")
        return ValidationResult(True, None)
    
    def _generate_author_schema(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Generate Person schema for author."""
        schema = {
            "@context": "https://schema.org",
            "@type": "Person",
            "name": input_data.get('author_name', ''),
            "url": input_data.get('author_url', ''),
        }
        
        # Add optional fields
        if input_data.get('author_bio'):
            schema["description"] = input_data['author_bio']
        
        if input_data.get('author_image'):
            schema["image"] = input_data['author_image']
        
        if input_data.get('author_job_title'):
            schema["jobTitle"] = input_data['author_job_title']
        
        if input_data.get('author_organization'):
            schema["worksFor"] = {
                "@type": "Organization",
                "name": input_data['author_organization']
            }
        
        # Add sameAs for profile links (critical for E-E-A-T)
        same_as = []
        profile_fields = [
            ('linkedin_url', 'https://www.linkedin.com/'),
            ('twitter_url', 'https://twitter.com/'),
            ('github_url', 'https://github.com/'),
        ]
        for field, prefix in profile_fields:
            if input_data.get(field):
                same_as.append(input_data[field] if input_data[field].startswith('http') else prefix + input_data[field])
        
        if same_as:
            schema["sameAs"] = same_as
        
        return schema


class TrustworthinessScoreAutomator(BaseFieldAutomator):
    """
    Calculates Trustworthiness Score (most critical E-E-A-T component).
    
    Research basis (2025):
    - Trustworthiness is the most critical E-E-A-T factor
    - Includes: accurate info, transparency, clear sourcing, contact info
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="I3",
            name="Trustworthiness Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=False,
            min_value=0,
            max_value=100
        )
        super().__init__(spec, logger)
        
    def check_dependencies(self, input_data: Dict[str, Any]) -> ValidationResult:
        """Can calculate with any available data."""
        return ValidationResult(True, None)
    
    def _calculate_trust_score(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> float:
        """
        Calculate trustworthiness score.
        
        Factors:
        1. Security (20 points) - HTTPS, SSL
        2. Transparency (20 points) - Author info, contact
        3. Accuracy (20 points) - Citations, sources
        4. Consistency (20 points) - NAP, dates
        5. Privacy (20 points) - GDPR, privacy policy
        """
        score = 0.0
        
        # 1. Security (20 points)
        if input_data.get('D8', '').startswith('TLS'):
            score += 10
        if input_data.get('D7', {}).get('CSP') == 'Enabled':
            score += 10
        
        # 2. Transparency (20 points)
        if input_data.get('author_name'):
            score += 7
        if input_data.get('author_bio'):
            score += 7
        if input_data.get('contact_page'):
            score += 6
        
        # 3. Accuracy (20 points)
        if input_data.get('C7'):  # External citations
            score += 10
        if input_data.get('last_fact_check'):
            score += 10
        
        # 4. Consistency (20 points)
        if input_data.get('A13'):  # Publication date
            score += 7
        if input_data.get('A15'):  # Content history
            score += 7
        if input_data.get('nap_consistent'):
            score += 6
        
        # 5. Privacy (20 points)
        if input_data.get('D9'):  # GDPR compliance
            score += 10
        if input_data.get('privacy_policy'):
            score += 10
        
        return min(score, 100.0)


class AuthoritativenessScoreAutomator(BaseFieldAutomator):
    """
    Calculates Authoritativeness Score.
    
    Research basis (2025):
    - Backlinks, mentions, awards build authority
    - Being known as a go-to source is crucial
    - Media citations and speaking engagements signal authority
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="I4",
            name="Authoritativeness Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=False,
            min_value=0,
            max_value=100
        )
        super().__init__(spec, logger)
        
    def check_dependencies(self, input_data: Dict[str, Any]) -> ValidationResult:
        """Can calculate with any available data."""
        return ValidationResult(True, None)
    
    def _calculate_authority_score(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> float:
        """
        Calculate authoritativeness score.
        
        Factors:
        1. Backlinks (30 points)
        2. Mentions (25 points)
        3. Recognition (25 points)
        4. Content authority (20 points)
        """
        score = 0.0
        
        # 1. Backlinks (30 points)
        backlink_count = input_data.get('backlink_count', 0)
        if backlink_count > 100:
            score += 30
        elif backlink_count > 50:
            score += 25
        elif backlink_count > 20:
            score += 20
        elif backlink_count > 10:
            score += 15
        elif backlink_count > 5:
            score += 10
        
        # 2. Mentions (25 points)
        mention_count = input_data.get('mention_count', 0)
        if mention_count > 50:
            score += 25
        elif mention_count > 20:
            score += 20
        elif mention_count > 10:
            score += 15
        elif mention_count > 5:
            score += 10
        
        # 3. Recognition (25 points)
        if input_data.get('awards'):
            score += 10
        if input_data.get('media_citations'):
            score += 10
        if input_data.get('speaking_engagements'):
            score += 5
        
        # 4. Content authority (20 points)
        if input_data.get('guest_posts'):
            score += 7
        if input_data.get('industry_publications'):
            score += 7
        if input_data.get('expert_quotes'):
            score += 6
        
        return min(score, 100.0)


class ExperienceDemonstrationAutomator(BaseFieldAutomator):
    """
    Generates Experience Demonstration text.
    
    Research basis (2025):
    - Personal anecdotes and firsthand knowledge required
    - Real-world experience must be demonstrated
    - Include before/after examples
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="I5",
            name="Experience Demonstration",
            field_type=FieldType.TEXT,
            automation_level=AutomationLevel.SEMI,  # Requires human review
            required=False
        )
        super().__init__(spec, logger)
        
    def check_dependencies(self, input_data: Dict[str, Any]) -> ValidationResult:
        """Requires: Author info, Content."""
        if not input_data.get('author_name') or not input_data.get('post_content'):
            return ValidationResult(False, None, "Missing author_name or post_content")
        return ValidationResult(True, None)
    
    def _generate_experience_text(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> str:
        """Generate experience demonstration suggestions."""
        suggestions = []
        author = input_data.get('author_name', 'The author')
        topic = input_data.get('A2', 'this topic')  # Focus keyword
        content = str(input_data.get('post_content', ''))
        
        # Check for existing experience signals
        experience_indicators = [
            ('in my experience', 'Personal experience already mentioned'),
            ('i found that', 'Personal findings already mentioned'),
            ('our team', 'Team experience already mentioned'),
            ('we discovered', 'Team discovery already mentioned'),
        ]
        
        for indicator, message in experience_indicators:
            if indicator in content.lower():
                suggestions.append(f"✓ {message}")
        
        # Suggest additions if missing
        if not any(ind in content.lower() for ind, _ in experience_indicators):
            suggestions.extend([
                f"⚠ ADD: Personal anecdote from {author}'s experience with {topic}",
                f"⚠ ADD: Before/after example or case study",
                f"⚠ ADD: Specific challenges encountered and solutions found",
                f"⚠ ADD: Timeframe (e.g., 'After 6 months of testing...')",
            ])
        
        # Check for specific experience types
        if 'case study' not in content.lower():
            suggestions.append("⚠ CONSIDER: Adding a case study section")
        
        if 'example' not in content.lower():
            suggestions.append("⚠ CONSIDER: Adding concrete examples")
        
        return "\n".join(suggestions) if suggestions else "✓ Experience signals present in content"
