"""
Section A: Core Fundamentals & Identification Field Automators
Implements automation for A1-A19 fields.
"""
from typing import Any, Dict, List, Optional
from ..base_automator import (
    BaseFieldAutomator, FieldSpec, FieldType, AutomationLevel, ValidationResult
)
import re
import logging
from datetime import datetime

logger = logging.getLogger(__name__)


class SEOTitleAutomator(BaseFieldAutomator):
    """
    Auto-generates SEO-optimized titles.
    
    Research basis (2025):
    - 50-60 characters optimal length
    - Keywords front-loaded for better rankings
    - Google rewrites 63% of titles
    - Modifiers like "2025", "guide", "best" capture long-tail variations
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="A7",
            name="SEO Title",
            field_type=FieldType.STRING,
            automation_level=AutomationLevel.AUTO,
            required=True,
            max_length=60
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        """Generate SEO-optimized title from focus keyword and content."""
        focus_kw = input_data.get('A2', '')  # Focus Keyword
        content_type = input_data.get('content_type', 'guide')
        year = datetime.now().year
        
        if not focus_kw:
            return ValidationResult(False, None, "Missing focus keyword (A2)")
        
        # Title templates based on content type
        templates = {
            'guide': f"{focus_kw.title()}: Complete Guide ({year})",
            'tutorial': f"How to {focus_kw} - Step-by-Step Tutorial",
            'listicle': f"{focus_kw.title()}: Top 10 Tips for {year}",
            'review': f"{focus_kw.title()} Review: Pros, Cons & Verdict",
            'comparison': f"{focus_kw.title()} vs Competitors: Which is Better?",
            'default': f"{focus_kw.title()}: Everything You Need to Know ({year})"
        }
        
        title = templates.get(content_type, templates['default'])
        
        # Ensure within 60 chars
        if len(title) > 60:
            title = title[:57] + "..."
        
        return ValidationResult(True, title)


class URLSlugAutomator(BaseFieldAutomator):
    """
    Auto-generates URL slugs.
    
    Research basis (2025):
    - Lowercase, hyphens, keyword-rich
    - Short and descriptive
    - Avoid extraneous parameters
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="A9",
            name="URL Slug",
            field_type=FieldType.STRING,
            automation_level=AutomationLevel.AUTO,
            required=True
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        """Generate URL slug from focus keyword or title."""
        focus_kw = input_data.get('A2', '')
        seo_title = input_data.get('A7', '')
        
        source = seo_title if seo_title else focus_kw
        if not source:
            return ValidationResult(False, None, "Missing focus keyword (A2) or SEO title (A7)")
        
        # Convert to slug
        slug = source.lower()
        slug = re.sub(r'[^a-z0-9\s-]', '', slug)  # Remove special chars
        slug = re.sub(r'\s+', '-', slug)  # Spaces to hyphens
        slug = re.sub(r'-+', '-', slug)  # Multiple hyphens to single
        slug = slug.strip('-')  # Remove leading/trailing hyphens
        
        # Limit length
        if len(slug) > 75:
            slug = '-'.join(slug.split('-')[:10])
        
        return ValidationResult(True, slug)


class MetaDescriptionAutomator(BaseFieldAutomator):
    """
    Auto-generates meta descriptions.
    
    Research basis (2025):
    - 150-160 chars (120 for mobile)
    - Google rewrites 63% but custom increases CTR 5.8%
    - Active voice with clear CTAs
    - Include target keywords (bolded in SERPs)
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="B1",
            name="Meta Description",
            field_type=FieldType.STRING,
            automation_level=AutomationLevel.AUTO,
            required=True,
            max_length=160
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        """Generate compelling meta description."""
        focus_kw = input_data.get('A2', '')
        content_goal = input_data.get('C2', '')
        excerpt = input_data.get('B2', '')
        
        if not focus_kw:
            return ValidationResult(False, None, "Missing focus keyword (A2)")
        
        # Use excerpt if available and appropriate length
        if excerpt and 120 <= len(excerpt) <= 160:
            return ValidationResult(True, excerpt)
        
        # Generate from template
        templates = [
            f"Discover everything about {focus_kw}. {content_goal[:80] if content_goal else 'Expert insights and actionable tips.'}",
            f"Learn {focus_kw} with our comprehensive guide. {content_goal[:70] if content_goal else 'Get started today!'}",
            f"Master {focus_kw} in minutes. {content_goal[:75] if content_goal else 'Practical tips from experts.'}",
        ]
        
        description = templates[0]
        
        # Trim to 160 chars
        if len(description) > 160:
            description = description[:157] + "..."
        
        return ValidationResult(True, description)


class BLUFParagraphAutomator(BaseFieldAutomator):
    """
    Auto-generates BLUF (Bottom Line Up Front) paragraphs.
    
    Research basis (2025):
    - 40-60 words optimal for voice search
    - Critical for featured snippets
    - Increases voice search capture by 40.7%
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="C13",
            name="BLUF Paragraph",
            field_type=FieldType.STRING,
            automation_level=AutomationLevel.AUTO,
            required=False
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        """Generate BLUF paragraph from content summary."""
        focus_kw = input_data.get('A2', '')
        content = input_data.get('post_content', '')
        primary_answer = input_data.get('primary_answer', '')
        
        if not focus_kw:
            return ValidationResult(False, None, "Missing focus keyword (A2)")
        
        # Extract first paragraph if it's BLUF-ready
        first_para = content.split('\n\n')[0] if content else ''
        word_count = len(first_para.split())
        
        # If first paragraph is 40-60 words, use it
        if 40 <= word_count <= 60 and focus_kw.lower() in first_para.lower():
            return ValidationResult(True, first_para.strip())
        
        # Generate BLUF from primary answer or content
        if primary_answer:
            bluf = f"{focus_kw.title()}: {primary_answer}"
        else:
            # Extract key points from content
            sentences = content.split('. ')[:3]
            bluf = f"{focus_kw.title()} is {'. '.join(sentences[:2])}."
        
        # Ensure 40-60 words
        words = bluf.split()
        if len(words) > 60:
            bluf = ' '.join(words[:55]) + '...'
        elif len(words) < 40:
            bluf += ' This guide covers everything you need to know.'
        
        return ValidationResult(True, bluf)


class KeywordDifficultyScoreAutomator(BaseFieldAutomator):
    """
    Calculates keyword difficulty score.
    
    Research basis (2025):
    - Based on search volume, competition, and SERP analysis
    - 0-100 scale
    - Considers domain authority of ranking pages
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="A16",
            name="Keyword Difficulty Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=False,
            min_value=0,
            max_value=100
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        """Calculate keyword difficulty score."""
        focus_kw = input_data.get('A2', '')
        
        if not focus_kw:
            return ValidationResult(False, None, "Missing focus keyword (A2)")
        
        # In production, this would call SEMrush/Ahrefs API
        # For now, calculate based on word count and competitiveness signals
        
        word_count = len(focus_kw.split())
        
        # Long-tail keywords are generally easier
        base_difficulty = max(0, 80 - (word_count * 10))
        
        # Adjust for competitive modifiers
        competitive_terms = ['best', 'top', 'review', 'vs', 'how to']
        for term in competitive_terms:
            if term in focus_kw.lower():
                base_difficulty += 10
        
        # Cap at 100
        difficulty = min(base_difficulty, 100)
        
        return ValidationResult(True, round(difficulty, 1))


class TopicalAuthorityScoreAutomator(BaseFieldAutomator):
    """
    Calculates topical authority score.
    
    Research basis (2025):
    - Based on content cluster coverage
    - Internal linking density
    - Semantic relevance
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="A17",
            name="Topical Authority Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=False,
            min_value=0,
            max_value=100
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        """Calculate topical authority score."""
        cluster_mapping = input_data.get('A6', {})
        internal_links = input_data.get('C6', {})
        content_depth = input_data.get('C5', '1')
        
        score = 0.0
        
        # Cluster coverage (40 points)
        if cluster_mapping:
            if isinstance(cluster_mapping, dict):
                if cluster_mapping.get('pillar'):
                    score += 20
                if cluster_mapping.get('spokes'):
                    score += min(len(cluster_mapping['spokes']) * 5, 20)
        
        # Internal linking (30 points)
        if internal_links:
            link_count = internal_links.get('count', 0) if isinstance(internal_links, dict) else 0
            score += min(link_count * 3, 30)
        
        # Content depth (30 points)
        depth_scores = {'1': 10, '2': 20, '3': 30, '3 - Extensive': 30}
        score += depth_scores.get(str(content_depth), 10)
        
        return ValidationResult(True, min(score, 100.0))


class CTRPredictionScoreAutomator(BaseFieldAutomator):
    """
    Predicts CTR based on title/meta optimization.
    
    Research basis (2025):
    - Title keywords front-loaded
    - Meta description includes CTA
    - Emotional triggers
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="A18",
            name="CTR Prediction Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=False,
            min_value=0,
            max_value=100
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        """Predict CTR score."""
        seo_title = input_data.get('A7', '')
        meta_desc = input_data.get('B1', '')
        focus_kw = input_data.get('A2', '')
        
        score = 50.0  # Base score
        
        # Title optimization (25 points)
        if seo_title:
            # Keywords front-loaded
            if focus_kw and seo_title.lower().startswith(focus_kw.lower()[:10]):
                score += 15
            # Optimal length
            if 50 <= len(seo_title) <= 60:
                score += 10
        
        # Meta description optimization (25 points)
        if meta_desc:
            # Includes keyword
            if focus_kw and focus_kw.lower() in meta_desc.lower():
                score += 10
            # Includes CTA
            cta_words = ['learn', 'discover', 'find', 'get', 'start', 'try']
            if any(word in meta_desc.lower() for word in cta_words):
                score += 10
            # Optimal length
            if 150 <= len(meta_desc) <= 160:
                score += 5
        
        return ValidationResult(True, min(score, 100.0))


class ContentFreshnessScoreAutomator(BaseFieldAutomator):
    """
    Calculates content freshness score.
    
    Research basis (2025):
    - Publication date recency
    - Update frequency
    - Content relevance to current trends
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="A19",
            name="Content Freshness Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=False,
            min_value=0,
            max_value=100
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        """Calculate freshness score."""
        pub_date = input_data.get('A13')
        content_history = input_data.get('A15', '')
        
        score = 50.0
        
        # Publication date recency (50 points)
        if pub_date:
            if isinstance(pub_date, str):
                try:
                    pub_date = datetime.strptime(pub_date, '%Y-%m-%d %H:%M:%S')
                except:
                    pub_date = datetime.strptime(pub_date, '%Y-%m-%d')
            
            if isinstance(pub_date, datetime):
                days_old = (datetime.now() - pub_date).days
                if days_old < 30:
                    score += 50
                elif days_old < 90:
                    score += 40
                elif days_old < 180:
                    score += 30
                elif days_old < 365:
                    score += 20
                else:
                    score += 10
        
        # Content updates (50 points)
        if content_history:
            update_signals = ['updated', 'revised', 'refreshed', '2025', '2026']
            matches = sum(1 for signal in update_signals if signal in content_history.lower())
            score += min(matches * 10, 50)
        
        return ValidationResult(True, min(score, 100.0))
