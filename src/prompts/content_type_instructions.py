"""Content-type specific instructions for SEO/GEO content generation."""

from typing import Dict, List, Optional
from enum import Enum


class ContentType(str, Enum):
    """Content types supported by the framework."""
    ARTICLE = "article"
    BLOG_POST = "blog_post"
    HOW_TO_GUID = "how_to_guide"
    PRODUCT_REVIEW = "product_review"
    FAQ = "faq"
    NEWS = "news"
    LANDING_PAGE = "landing_page"
    COMPARISON = "comparison"


class ContentTypeInstructions:
    """Provides content-type-specific instructions for SEO content."""
    
    def __init__(self):
        self.instructions = self._build_instructions()
    
    def _build_instructions(self) -> Dict[str, str]:
        return {
            ContentType.ARTICLE: self._get_article_instructions(),
            ContentType.BLOG_POST: self._get_blog_post_instructions(),
            ContentType.HOW_TO_GUID: self._get_how_to_instructions(),
            ContentType.PRODUCT_REVIEW: self._get_review_instructions(),
            ContentType.FAQ: self._get_faq_instructions(),
            ContentType.NEWS: self._get_news_instructions(),
            ContentType.LANDING_PAGE: self._get_landing_instructions(),
            ContentType.COMPARISON: self._get_comparison_instructions(),
        }
    
    def get_instructions(self, content_type: str) -> str:
        """Get instructions for a specific content type."""
        ct = ContentType(content_type) if content_type in [e.value for e in ContentType] else ContentType.ARTICLE
        return self.instructions.get(ct, self._get_article_instructions())
    
    def _get_article_instructions(self) -> str:
        return """## ARTICLE CONTENT REQUIREMENTS

1. STRUCTURE
   - Compelling headline with primary keyword
   - Lead paragraph (BLUF): 75-150 words,   - Body: 2000-4000 words across 5-8 H2 sections
   - 50%+ H2s should be questions
   - Include FAQ section with 5-10 questions

2. CITATIONS
   - Cite at least 3 external authoritative sources
   - Include statistics with year and source
   - Reference industry reports or studies

3. EXPERTISE SIGNALS
   - Demonstrate first-hand experience
   - Include technical terminology appropriately
   - Show methodology where relevant

4. CALL-TO-ACTION
   - End with actionable next steps
   - Include 3-5 internal linking suggestions
   - Provide clear conclusion"""
    
    def _get_blog_post_instructions(self) -> str:
        return """## BLOG POST CONTENT REQUIREMENTS

1. STRUCTURE
   - Engaging hook in first paragraph
   - Conversational tone throughout
   - 1500-2500 words target
   - 5-7 H2 sections
   - Include personal insights or opinions

2. ENGAGEMENT
   - Use conversational language ("you", "your")
   - Include rhetorical questions
   - Add subheadings for scannability

3. SHAREABILITY
   - Include quotable statistics or facts
   - Add social sharing prompts
   - Optimize for featured snippets"""
    
    def _get_how_to_instructions(self) -> str:
        return """## HOW-TO GUIDE CONTENT REQUIREMENTS

1. STRUCTURE
   - Clear step-by-step format
   - Numbered steps (minimum 5)
   - 2000-3000 words target
   - Each step: 200-400 words

2. CLARITY
   - Use imperative verbs ("Click", "Select", "Enter")
   - Include screenshots or diagrams descriptions
   - Anticipate common mistakes

3. COMPLETENESS
   - Cover prerequisites
   - Include troubleshooting section
   - Add tips and best practices

4. SCHEMA
   - Structure for HowTo schema markup
   - Include estimated time for each step"""
    
    def _get_review_instructions(self) -> str:
        return """## PRODUCT REVIEW CONTENT REQUIREMENTS

1. STRUCTURE
   - Product overview (100-200 words)
   - Features breakdown (300-500 words)
   - Pros and cons section
   - Verdict and rating
   - 1500-2500 words target

2. OBJECTIVITY
   - Acknowledge limitations honestly
   - Compare to alternatives
   - Provide balanced assessment

3. TRUST
   - Disclose affiliate relationships
   - Based on actual testing where possible
   - Include user perspectives"""
    
    def _get_faq_instructions(self) -> str:
        return """## FAQ CONTENT REQUIREMENTS

1. STRUCTURE
   - 10-20 questions minimum
   - Direct answers (50-150 words each)
   - Group related questions
   - Include schema-ready format

2. ANSWERS
   - Start with direct answer (yes/no/how many)
   - Follow with explanation
   - Link to detailed resources

3. SCHEMA
   - Format for FAQPage schema
   - Include question and answer pairs
   - Add last updated timestamp"""
    
    def _get_news_instructions(self) -> str:
        return """## NEWS ARTICLE CONTENT REQUIREMENTS

1. STRUCTURE
   - Inverted pyramid: most important info first
   - Lead paragraph answers who/what/when/where/why
   - 500-1000 words target
   - Include dateline format

2. TIMELINESS
   - Current and breaking information
   - Include timestamp
   - Reference ongoing developments

3. ATTRIBUTION
   - Clear source citations
   - Quote key stakeholders
   - Include author credentials"""
    
    def _get_landing_instructions(self) -> str:
        return """## LANDING PAGE CONTENT REQUIREMENTS

1. STRUCTURE
   - Single focused message
   - Clear value proposition
   - 1000-2000 words target
   - Strong call-to-action

2. CONVERSION
   - Benefits-focused headlines
   - Social proof elements
   - Clear next steps

3. SEO
   - Include location keywords naturally
   - Optimize for commercial intent
   - Include local business schema"""
    
    def _get_comparison_instructions(self) -> str:
        return """## COMPARISON CONTENT REQUIREMENTS

1. STRUCTURE
   - Introduction with comparison criteria
   - Side-by-side comparison table
   - Detailed analysis sections
   - 1500-2500 words target

2. FAIRNESS
   - Equal coverage for all options
   - Objective criteria
   - Clear methodology

3. UTILITY
   - Help reader make decision
   - Include recommendation
   - Add context-specific guidance"""
