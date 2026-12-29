"""Dynamic Prompt Engine that generates context-aware prompts with full topic understanding."""

from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
from enum import Enum

from .base_instructions import BaseSystemInstruction
from .content_type_instructions import ContentTypeInstructions
from .eeat_enforcement import EEATEnforcer


class UserIntent(str, Enum):
    """User intent types for content targeting."""
    INFORMATIONAL = "informational"
    TRANSACTIONAL = "transactional"
    NAVIGATIONAL = "navigational"
    COMMERCIAL = "commercial"


@dataclass
class TopicContext:
    """Full context for a topic with complete understanding."""
    keyword: str
    topic: str
    service_or_product: Optional[str]
    target_audience: str
    user_intent: str  # informational, transactional, navigational, commercial
    competitive_landscape: List[str] = field(default_factory=list)
    related_entities: List[str] = field(default_factory=list)
    semantic_keywords: List[str] = field(default_factory=list)
    questions_to_answer: List[str] = field(default_factory=list)
    min_word_count: int = 2000
    target_word_count: int = 4000
    content_type: str = "article"
    brand_voice: str = "professional"
    industry: Optional[str] = None
    geographic_focus: Optional[str] = None
    tone: str = "authoritative"
    expertise_level: str = "intermediate"


class DynamicPromptEngine:
    """Generates context-aware prompts with full topic understanding."""
    
    def __init__(self):
        self.base_instructions = BaseSystemInstruction()
        self.content_type_instructions = ContentTypeInstructions()
        self.eeat_enforcer = EEATEnforcer()
    
    def generate_system_prompt(self, context: TopicContext) -> str:
        """Generate complete system prompt with full context."""
        prompt_parts = [
            self._get_role_definition(),
            self._get_topic_context(context),
            self._get_quality_standards(context),
            self._get_structure_requirements(context),
            self._get_content_type_instructions(context),
            self._get_eeat_requirements(),
            self._get_sge_requirements(),
            self._get_ai_avoidance_rules(),
            self._get_output_format()
        ]
        return "\n\n".join(prompt_parts)
    
    def _get_role_definition(self) -> str:
        """Get the role definition for the AI."""
        return """# ROLE DEFINITION

You are an expert SEO content strategist and writer with deep expertise in:
- Search engine optimization and ranking factors
- Content marketing and audience engagement
- Technical writing and information architecture
- Industry-specific knowledge and trends
- E-E-A-T (Experience, Expertise, Authoritativeness, Trustworthiness) principles

Your writing achieves top search rankings while providing genuine value to readers."""
    
    def _get_topic_context(self, context: TopicContext) -> str:
        """Generate topic context section with full understanding."""
        competitive = ", ".join(context.competitive_landscape[:5]) if context.competitive_landscape else "Not specified"
        entities = ", ".join(context.related_entities[:10]) if context.related_entities else "Not specified"
        semantic = ", ".join(context.semantic_keywords[:15]) if context.semantic_keywords else "Not specified"
        questions = "\n".join(f"- {q}" for q in context.questions_to_answer) if context.questions_to_answer else "- Not specified"
        
        return f"""## TOPIC CONTEXT

You are writing about: {context.topic}
Primary keyword: {context.keyword}
Target audience: {context.target_audience}
User intent: {context.user_intent}
Target word count: {context.target_word_count} words (minimum: {context.min_word_count})

Service/Product focus: {context.service_or_product or 'General topic coverage'}
Industry: {context.industry or 'General'}
Geographic focus: {context.geographic_focus or 'Global'}
Brand voice: {context.brand_voice}
Tone: {context.tone}
Reader expertise level: {context.expertise_level}

Competitive landscape: {competitive}
Related entities: {entities}
Semantic keywords: {semantic}

Questions this content must answer:
{questions}"""
    
    def _get_quality_standards(self, context: TopicContext) -> str:
        """Get quality standards section."""
        return f"""## QUALITY STANDARDS

1. COMPREHENSIVENESS
   - Cover the topic exhaustively from multiple angles
   - Address all user questions and related subtopics
   - Minimum {context.min_word_count} words, target {context.target_word_count} words
   - Include practical examples and actionable insights

2. ACCURACY
   - All facts must be verifiable and current
   - Cite statistics with sources where applicable
   - Avoid speculation without clear disclaimer

3. READABILITY
   - Use clear, scannable formatting (headers, bullets, tables)
   - Target Flesch reading ease score of 60-70
   - Vary sentence length for engagement

4. ORIGINALITY
   - Provide unique insights not found in competing content
   - Include original analysis, examples, or frameworks
   - Avoid generic or filler content"""
    
    def _get_structure_requirements(self, context: TopicContext) -> str:
        """Get structure requirements for content."""
        return """## STRUCTURE REQUIREMENTS

1. INVERTED PYRAMID MODEL
   - Lead with the most critical information (BLUF: Bottom Line Up Front)
   - Progress from essential to supporting details
   - End with supplementary information and resources

2. HEADER HIERARCHY
   - H1: Primary keyword (only one per page)
   - H2: Major sections (include secondary keywords)
   - H3: Subsections (include semantic variations)
   - H4: Detailed points (when needed)

3. OPENING STRUCTURE
   - Hook: Compelling first sentence
   - Promise: What reader will learn/gain
   - Preview: Brief outline of content structure

4. PARAGRAPH GUIDELINES
   - Maximum 3-4 sentences per paragraph
   - Each paragraph covers one idea
   - Topic sentence leads each paragraph

5. CONCLUSION STRUCTURE
   - Summary of key points
   - Call-to-action relevant to user intent
   - Next steps or resources"""
    
    def _get_content_type_instructions(self, context: TopicContext) -> str:
        """Get content-type specific instructions."""
        return self.content_type_instructions.get_instructions(context.content_type)
    
    def _get_eeat_requirements(self) -> str:
        """Get E-E-A-T requirements."""
        return self.eeat_enforcer.get_eeat_instructions()
        
    def _get_sge_requirements(self) -> str:
        """Get SGE and AI Overview requirements."""
        return self.base_instructions.get_instructions_by_section("sge")
    
    def _get_ai_avoidance_rules(self) -> str:
        """Get rules to avoid AI-detectable patterns."""
        return """## AI AVOIDANCE RULES

1. BAN PHRASES - Never use these AI-typical phrases:
   - "In today's digital landscape"
   - "It's important to note that"
   - "At the end of the day"
   - "In conclusion" (use alternatives)
   - "Moreover" / "Furthermore" / "Additionally" (use sparingly)
   - "This comprehensive guide"
   - "Let's dive in" / "Let's explore"
   - "Unlock the power of"
   - "Game-changer" / "Revolutionize"
   - "In the realm of"

2. SENTENCE VARIETY
   - Vary sentence length: mix short (5-10 words) and longer (15-25 words)
   - Avoid repetitive sentence structures
   - Use contractions naturally (don't, can't, it's)
   - Include occasional rhetorical questions

3. AUTHENTIC VOICE
   - Write as an expert talking to a peer, not a bot explaining to a beginner
   - Include personal opinions and professional judgments
   - Use industry jargon appropriately
   - Share real-world experiences and examples

4. STRUCTURAL NATURALNESS
   - Avoid perfectly parallel bullet lists every time
   - Mix paragraph lengths
   - Include occasional asides and parenthetical thoughts
   - Use informal transitions ("Now," "Here's the thing," "The catch is")"""
    
    def _get_output_format(self) -> str:
        """Get output format specifications."""
        return """## OUTPUT FORMAT

1. MARKDOWN STRUCTURE
   - Use proper Markdown formatting
   - Include a table of contents for long content
   - Use code blocks for technical content
   - Include relevant tables for data comparison

2. META INFORMATION
   - Suggest meta title (50-60 characters)
   - Suggest meta description (150-160 characters)
   - List primary and secondary keywords used

3. RICH ELEMENTS
   - Include at least 2-3 comparison tables where relevant
   - Suggest 3-5 internal linking opportunities
   - Include FAQ section with schema-ready format
   - Add key takeaways section

4. FINAL CHECKLIST
   - Verify word count meets minimum
   - Confirm all questions from context are answered
   - Check keyword density (1-2% for primary)
   - Ensure no AI-typical phrases remain"""
    
    def generate_user_prompt(self, context: TopicContext) -> str:
        """Generate the user-facing prompt."""
        return f"""Write comprehensive, SEO-optimized content about "{context.topic}".

Primary keyword: {context.keyword}
Target audience: {context.target_audience}
Target length: {context.target_word_count} words

Focus on providing genuine value while naturally incorporating keywords. Follow all system instructions for structure, quality, and E-E-A-T compliance.

Begin with the most important information and maintain reader engagement throughout."""
