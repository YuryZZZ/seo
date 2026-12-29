"""
SEO/GEO Practitioner OS - Step 4: Content Execution

Implements the Content execution phase (Step 4) of the 5-step sequential execution pipeline.
Based on json_file.txt specification.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
from .models import GateResult, TruthMode


@dataclass
class ContentConfig:
    """Configuration for content execution."""
    outline_artifact: Any = None  # OutlineArtifact from step 3
    truth_mode: TruthMode = TruthMode.EXPLANATORY_AUTHORITY_ONLY
    formality_level: str = "professional"
    min_word_count: int = 2000
    max_word_count: int = 10000


@dataclass
class SectionContent:
    """Content for a single section."""
    heading: str
    content: str
    word_count: int
    citations: List[str] = field(default_factory=list)
    internal_links: List[Dict[str, str]] = field(default_factory=list)
    external_links: List[Dict[str, str]] = field(default_factory=list)


@dataclass
class ContentArtifact:
    """Output from Step 4: Generated content."""
    bluf_content: str
    sections: List[SectionContent]
    total_word_count: int
    all_citations: List[str]
    all_internal_links: List[Dict[str, str]]
    all_external_links: List[Dict[str, str]]


# Banned phrases for AI avoidance
BANNED_PHRASES = [
    "Furthermore", "Moreover", "Additionally", "Consequently", "Therefore",
    "In conclusion", "To summarize", "It is worth noting that",
    "In today's fast-paced world", "In the ever-evolving landscape",
    "This comprehensive guide", "Whether you're a beginner or an expert",
    "Seamless", "Robust solution", "Cutting-edge", "Leverage", "Utilize",
    "Delve deeper", "Unlock the power of", "A testament to",
    "Navigate the complexities of", "Game-changer", "Revolutionize"
]

# Preferred transitions
PREFERRED_TRANSITIONS = [
    "Here's the catch...", "The brutal reality is...",
    "Now, you might be wondering...", "Look at it from the other side...",
    "So, why does this matter?"
]


class ContentExecutor:
    """Executes content generation following outline."""
    
    def __init__(self, config: ContentConfig):
        self.config = config
    
    def execute(self) -> ContentArtifact:
        """Execute content generation from outline."""
        sections = []
        all_citations = []
        all_internal = []
        all_external = []
        
        # Generate BLUF
        bluf = self._generate_bluf()
        
        # Generate sections from outline
        if self.config.outline_artifact:
            for section_plan in self.config.outline_artifact.h2_sections:
                section = self._generate_section(section_plan)
                sections.append(section)
                all_citations.extend(section.citations)
                all_internal.extend(section.internal_links)
                all_external.extend(section.external_links)
        
        total_words = len(bluf.split()) + sum(s.word_count for s in sections)
        
        return ContentArtifact(
            bluf_content=bluf,
            sections=sections,
            total_word_count=total_words,
            all_citations=all_citations,
            all_internal_links=all_internal,
            all_external_links=all_external
        )
    
    def _generate_bluf(self) -> str:
        """Generate BLUF section content."""
        # Placeholder - in real implementation, this would use LLM
        return "BLUF content would be generated here with 75-150 words, direct answer, no fluff."
    
    def _generate_section(self, section_plan: Any) -> SectionContent:
        """Generate content for a single section."""
        # Placeholder - in real implementation, this would use LLM
        content = f"## {section_plan.heading}\n\nContent for this section would be generated here."
        
        return SectionContent(
            heading=section_plan.heading,
            content=content,
            word_count=len(content.split()),
            citations=[],
            internal_links=[],
            external_links=[]
        )
    
    def _check_banned_phrases(self, text: str) -> List[str]:
        """Check for banned phrases in text."""
        found = []
        text_lower = text.lower()
        for phrase in BANNED_PHRASES:
            if phrase.lower() in text_lower:
                found.append(phrase)
        return found


class ContentValidator:
    """Validates content integrity (Gate 4)."""
    
    def validate_content_integrity(
        self,
        content: ContentArtifact,
        min_words: int = 2000,
        max_words: int = 10000,
        truth_mode: TruthMode = TruthMode.EXPLANATORY_AUTHORITY_ONLY
    ) -> GateResult:
        """Validate content meets requirements."""
        errors = []
        warnings = []
        
        # Check 1: Word count within limits
        if content.total_word_count < min_words:
            errors.append(f"Word count below minimum: {content.total_word_count} (minimum: {min_words})")
        elif content.total_word_count > max_words:
            warnings.append(f"Word count exceeds target: {content.total_word_count} (maximum: {max_words})")
        
        # Check 2: BLUF exists and meets requirements
        if not content.bluf_content or len(content.bluf_content.split()) < 75:
            errors.append("BLUF section missing or too short (minimum: 75 words)")
        elif len(content.bluf_content.split()) > 150:
            warnings.append("BLUF section exceeds recommended length (maximum: 150 words)")
        
        # Check 3: Minimum sections
        if len(content.sections) < 5:
            errors.append(f"Insufficient sections: {len(content.sections)} (minimum: 5)")
        
        # Check 4: Banned phrases
        executor = ContentExecutor(ContentConfig())
        all_content = content.bluf_content + " " + " ".join(s.content for s in content.sections)
        banned_found = executor._check_banned_phrases(all_content)
        if banned_found:
            warnings.append(f"Banned phrases found: {', '.join(banned_found[:3])}")
        
        return GateResult(
            gate_id="gate_4_content_integrity",
            passed=len(errors) == 0,
            errors=errors,
            warnings=warnings
        )
