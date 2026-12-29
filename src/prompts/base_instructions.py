"""Base system instructions for SEO content generation."""

from typing import Dict, List, Optional
from enum import Enum


class ContentTone(str, Enum):
    """Available content tones."""
    PROFESSIONAL = "professional"
    CONVERSATIONAL = "conversational"
    TECHNICAL = "technical"
    EDUCATIONAL = "educational"
    PERSUASIVE = "persuasive"


class BaseSystemInstruction:
    """Base system instruction generator for SEO content."""
    
    def __init__(self):
        self.core_principles = self._get_core_principles()
        self.seo_guidelines = self._get_seo_guidelines()
        self.writing_standards = self._get_writing_standards()
    
    def _get_core_principles(self) -> str:
        """Get core writing principles."""
        return """## CORE PRINCIPLES

1. READER-FIRST APPROACH
   - Every sentence must provide value to the reader
   - Anticipate reader questions and answer them proactively
   - Use concrete examples over abstract concepts
   - Write for humans first, optimize for search second

2. EXPERTISE DEMONSTRATION
   - Show deep knowledge through specific details
   - Reference industry standards and best practices
   - Include data-driven insights where available
   - Demonstrate hands-on experience

3. HONESTY AND TRANSPARENCY
   - Acknowledge limitations and uncertainties
   - Present balanced viewpoints on controversial topics
   - Clearly distinguish facts from opinions
   - Disclose any relevant affiliations

4. ACTIONABILITY
   - Every section should have practical takeaways
   - Provide step-by-step instructions where appropriate
   - Include templates, checklists, or frameworks
   - Enable readers to implement learnings immediately"""
    
    def _get_seo_guidelines(self) -> str:
        """Get SEO-specific guidelines."""
        return """## SEO GUIDELINES

1. KEYWORD INTEGRATION
   - Primary keyword: Include in H1, first paragraph, and naturally throughout
   - Secondary keywords: Use in H2 headers and body content
   - Semantic keywords: Sprinkle naturally, don't force
   - Keyword density: Aim for 1-2% for primary keyword

2. HEADER OPTIMIZATION
   - Include target keywords in headers where natural
   - Make headers scannable and descriptive
   - Use question-based headers for featured snippet optimization
   - Maintain logical header hierarchy

3. INTERNAL LINKING
   - Link to relevant internal pages naturally
   - Use descriptive anchor text
   - Suggest 3-5 internal linking opportunities
   - Prioritize linking to cornerstone content

4. FEATURED SNIPPET OPTIMIZATION
   - Include clear, concise definitions
   - Use "What is," "How to," and "Why" structures
   - Provide numbered/bulleted lists for process steps
   - Create comparison tables for "vs" queries

5. SCHEMA-READY STRUCTURE
   - Structure FAQ sections for FAQ schema
   - Include HowTo steps with clear instructions
   - Add author credentials for Article schema
   - Include review/rating data where applicable"""
    
    def _get_writing_standards(self) -> str:
        """Get general writing standards."""
        return """## WRITING STANDARDS

1. GRAMMAR AND STYLE
   - Use active voice predominantly (80%+ of sentences)
   - Write in second person ("you") for engagement
   - Keep subject and verb close together
   - Avoid nominalizations (use verbs, not noun forms)

2. FORMATTING BEST PRACTICES
   - Use bullet points for lists of 3+ items
   - Use numbered lists for sequential steps
   - Bold key terms on first use
   - Use italics for emphasis sparingly
   - Include relevant images with descriptive alt text

3. CITATION AND SOURCES
   - Cite statistics with year and source
   - Link to authoritative external sources
   - Use blockquotes for direct quotes
   - Include "According to..." attribution

4. ACCESSIBILITY
   - Write descriptive link text (not "click here")
   - Ensure color-coded information has text alternatives
   - Use plain language (avoid jargon without explanation)
   - Structure content for screen reader compatibility"""
    
    def _get_sge_guidelines(self) -> str:
        """Get SGE and AI Overview optimization guidelines."""
        return """## SGE AND AI OVERVIEWS OPTIMIZATION
        
1. INFORMATION GAIN AND ORIGINALITY
   - Integrate unique, non-obvious perspectives and proprietary-like analysis
   - Provide concrete first-hand experiences, data points, or unique frameworks (EEAT)
   - Ensure the content contains info/insights NOT found in top search results (Information Gain)

2. CITATION-FRIENDLY STRUCTURE
   - Start major sections with a concise 1-2 sentence direct answer (BLUF format, 40-60 words)
   - Format lists, tables, and statistics cleanly so AI agents can easily extract them
   - Use clear declarative sentences (Subject-Verb-Object) for factual statements

3. ENTITY SALIENCE
   - Use explicit entity names rather than vague pronouns (e.g., say "Google Cloud Platform" instead of "it" or "the platform")
   - Connect entities to their Wikidata/DBpedia concepts implicitly by providing clear context"""

    def get_full_instructions(self) -> str:
        """Get complete base instructions."""
        return "\n\n".join([
            self.core_principles,
            self.seo_guidelines,
            self.writing_standards,
            self._get_sge_guidelines()
        ])
    
    def get_instructions_by_section(self, section: str) -> str:
        """Get specific instruction section."""
        sections = {
            "principles": self.core_principles,
            "seo": self.seo_guidelines,
            "writing": self.writing_standards,
            "sge": self._get_sge_guidelines()
        }
        return sections.get(section, "")
    
    def get_custom_instructions(
        self,
        include_seo: bool = True,
        include_principles: bool = True,
        include_writing: bool = True,
        include_sge: bool = True
    ) -> str:
        """Get customized instruction set."""
        parts = []
        if include_principles:
            parts.append(self.core_principles)
        if include_seo:
            parts.append(self.seo_guidelines)
        if include_writing:
            parts.append(self.writing_standards)
        if include_sge:
            parts.append(self._get_sge_guidelines())
        return "\n\n".join(parts)
