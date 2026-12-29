"""
SEO/GEO Practitioner OS - Step 3: Outline Generation

Implements the Outline generation phase (Step 3) in the 5-step sequential execution pipeline.
Based on json_file.txt specification.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
from .models import GateResult


@dataclass
class OutlineConfig:
    """Configuration for outline generation."""
    research_output: Any  # ResearchOutput from step 2
    content_type: str = "article"
    target_word_count: int = 2000


@dataclass
class SectionPlan:
    """Plan for a single content section."""
    heading: str
    word_budget: int
    key_points: List[str]
    is_question: bool = False


@dataclass
class OutlineArtifact:
    """Output from Step 3: Content outline."""
    bluf_section: SectionPlan
    h2_sections: List[SectionPlan]
    total_word_count: int
    faq_questions: List[str]


class OutlineGenerator:
    """Generates content outline from research data."""
    
    def __init__(self, config: OutlineConfig):
        self.config = config
    
    def generate(self) -> OutlineArtifact:
        """Generate content outline with word budgets."""
        # Plan BLUF section
        bluf = self._plan_bluf()
        
        # Plan H2 sections
        h2_sections = self._plan_h2_sections()
        
        # Extract FAQ questions
        faq_questions = self._extract_faq_questions()
        
        # Calculate total word count
        total = bluf.word_budget + sum(s.word_budget for s in h2_sections)
        
        return OutlineArtifact(
            bluf_section=bluf,
            h2_sections=h2_sections,
            total_word_count=total,
            faq_questions=faq_questions
        )
    
    def _plan_bluf(self) -> SectionPlan:
        """Plan the BLUF section."""
        return SectionPlan(
            heading="Bottom Line Up Front",
            word_budget=100,  # 75-150 words
            key_points=["Direct answer", "Key insight", "What reader will learn"],
            is_question=False
        )
        
    def _plan_h2_sections(self) -> List[SectionPlan]:
        """Plan H2 sections with word budgets."""
        sections = []
        
        # Generate 5-8 sections based on content type
        num_sections = self._calculate_section_count()
        
        for i in range(num_sections):
            is_question = i % 2 == 0  # 50% questions
            heading = f"Section {i+1}" if not is_question else f"What is Section {i+1}?"
            sections.append(SectionPlan(
                heading=heading,
                word_budget=400,  # 300-600 words per section
                key_points=[f"Key point {j+1}" for j in range(3)],
                is_question=is_question
            ))
        
        return sections
    
    def _calculate_section_count(self) -> int:
        """Calculate number of sections based on word count."""
        # Target ~400 words per section
        return max(5, min(8, self.config.target_word_count // 400))
    
    def _extract_faq_questions(self) -> List[str]:
        """Extract FAQ questions from research."""
        if self.config.research_output and hasattr(self.config.research_output, 'paa_questions'):
            return self.config.research_output.paa_questions[:5]
        return []


class OutlineValidator:
    """Validates outline integrity (Gate 3)."""
    
    def validate_outline_integrity(
        self,
        outline: OutlineArtifact,
        target_word_count: int = 2000
    ) -> GateResult:
        """Validate outline meets requirements."""
        errors = []
        warnings = []
        
        # Check 1: BLUF section exists
        if not outline.bluf_section:
            errors.append("BLUF section missing")
        elif outline.bluf_section.word_budget < 75:
            errors.append(f"BLUF word budget too low: {outline.bluf_section.word_budget} (minimum: 75)")
        elif outline.bluf_section.word_budget > 150:
            warnings.append(f"BLUF word budget exceeds recommendation: {outline.bluf_section.word_budget} (maximum: 150)")
        
        # Check 2: Minimum H2 sections
        if len(outline.h2_sections) < 5:
            errors.append(f"Insufficient H2 sections: {len(outline.h2_sections)} (minimum: 5)")
        
        # Check 3: Question ratio (>50% should be questions)
        question_count = sum(1 for s in outline.h2_sections if s.is_question)
        question_ratio = question_count / len(outline.h2_sections) if outline.h2_sections else 0
        if question_ratio < 0.5:
            warnings.append(f"Low question ratio: {question_ratio:.1%} (target: >50%)")
        
        # Check 4: Total word count alignment
        word_diff = abs(outline.total_word_count - target_word_count)
        if word_diff > target_word_count * 0.2:  # 20% tolerance
            warnings.append(f"Word count mismatch: {outline.total_word_count} vs target {target_word_count}")
        
        return GateResult(
            gate_id="gate_3_outline_validity",
            passed=len(errors) == 0,
            errors=errors,
            warnings=warnings
        )
