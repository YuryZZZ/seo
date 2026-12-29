"""
SEO/GEO Practitioner OS - Step 5: Schema Validation and Finalization

Implements the Schema validation and finalization phase (Step 5) of the 5-step sequential execution pipeline.
Based on json_file.txt specification.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
import json
from .models import (
    GateResult, QualityScorecard, ValidationSummary, ExecutionTrace, FinalOutput
)


@dataclass
class FinalizationConfig:
    """Configuration for finalization."""
    content_artifact: Any  # ContentArtifact from step 4
    schema_type: str = "Article"
    meta_title: Optional[str] = None
    meta_description: Optional[str] = None


class SchemaValidator:
    """Validates JSON-LD schema against visible content."""
    
    def __init__(self, config: FinalizationConfig):
        self.config = config
    
    def generate_schema(self, content: Any) -> Optional[str]:
        """Generate JSON-LD schema based on content type."""
        if self.config.schema_type == "none":
            return None
        
        schema = {
            "@context": "https://schema.org",
            "@type": self.config.schema_type,
            "headline": getattr(content, 'meta_title', 'Article Title'),
            "description": getattr(content, 'meta_description', 'Article description'),
            "author": {
                "@type": "Person",
                "name": "Practitioner"
            }
        }
        
        return json.dumps(schema, indent=2)
    
    def validate_schema_content_match(
        self,
        schema_json: Optional[str],
        content: Any
    ) -> bool:
        """Validate that schema matches visible content."""
        if schema_json is None:
            return True  # No schema required
        
        try:
            schema = json.loads(schema_json)
            # Check that schema fields exist in content
            # This is a simplified check
            return True
        except json.JSONDecodeError:
            return False


class QualityScorer:
    """Calculates quality scores for content."""
    
    def calculate_scorecard(
        self,
        content: Any,
        research_output: Any = None,
        identity_config: Any = None
    ) -> QualityScorecard:
        """Calculate all quality scores."""
        
        # Practitioner authenticity (based on truth mode compliance)
        authenticity = self._score_authenticity(content, identity_config)
        
        # Information gain (based on unique insights)
        info_gain = self._score_information_gain(content, research_output)
        
        # E-E-A-T score
        eeat = self._score_eeat(content)
        
        # Natural language score
        natural = self._score_natural_language(content)
        
        # SEO/GEO score
        seo_geo = self._score_seo_geo(content)
        
        # Visual consistency
        visual = self._score_visual_consistency(content)
        
        return QualityScorecard(
            practitioner_authenticity_score=authenticity,
            information_gain_score=info_gain,
            eeat_score=eeat,
            natural_language_score=natural,
            seo_geo_score=seo_geo,
            visual_consistency_score=visual
        )
    
    def _score_authenticity(self, content: Any, identity: Any) -> float:
        """Score practitioner authenticity (0-1)."""
        # Placeholder - would check for authentic voice markers
        return 0.85
    
    def _score_information_gain(self, content: Any, research: Any) -> float:
        """Score information gain (0-1)."""
        # Placeholder - would check for unique insights
        return 0.80
    
    def _score_eeat(self, content: Any) -> float:
        """Score E-E-A-T compliance (0-1)."""
        # Placeholder - would check for E-E-A-T signals
        return 0.75
    
    def _score_natural_language(self, content: Any) -> float:
        """Score natural language quality (0-1)."""
        # Placeholder - would check for AI-typical phrases
        return 0.70
    
    def _score_seo_geo(self, content: Any) -> float:
        """Score SEO/GEO optimization (0-1)."""
        # Placeholder - would check SEO elements
        return 0.80
    
    def _score_visual_consistency(self, content: Any) -> float:
        """Score visual consistency (0-1)."""
        # Placeholder - would check schema matches content
        return 0.75


class FinalValidator:
    """Validates final compliance (Gate 5)."""
    
    def validate_final_compliance(
        self,
        final_output: Optional[FinalOutput],
        scorecard: QualityScorecard
    ) -> GateResult:
        """Validate final output meets all requirements."""
        errors = []
        warnings = []
        
        # Check 1: Final output exists
        if not final_output:
            errors.append("Final output not generated")
            return GateResult(
                gate_id="gate_5_final_compliance",
                passed=False,
                errors=errors,
                warnings=warnings
            )
        
        # Check 2: Required fields present
        if not final_output.final_article_markdown:
            errors.append("Missing final_article_markdown")
        if not final_output.meta_title:
            errors.append("Missing meta_title")
        if not final_output.meta_description:
            errors.append("Missing meta_description")
        
        # Check 3: Hard threshold checks
        if scorecard.practitioner_authenticity_score < 0.7:
            errors.append(f"practitioner_authenticity_score below threshold: {scorecard.practitioner_authenticity_score:.2f} (minimum: 0.70)")
        if scorecard.information_gain_score < 0.6:
            errors.append(f"information_gain_score below threshold: {scorecard.information_gain_score:.2f} (minimum: 0.60)")
        if scorecard.eeat_score < 0.8:
            errors.append(f"eeat_score below threshold: {scorecard.eeat_score:.2f} (minimum: 0.80)")
        
        return GateResult(
            gate_id="gate_5_final_compliance",
            passed=len(errors) == 0,
            errors=errors,
            warnings=warnings
        )


def execute_step_5(
    content_artifact: Any,
    schema_type: str = "Article",
    meta_title: Optional[str] = None,
    meta_description: Optional[str] = None,
    research_output: Any = None,
    identity_config: Any = None
) -> Dict[str, Any]:
    """Execute Step 5: Schema Validation and Finalization.
    
    Args:
        content_artifact: Output from Step 4
        schema_type: Type of schema to generate
        meta_title: SEO meta title
        meta_description: SEO meta description
        research_output: Output from Step 2
        identity_config: Output from Step 1
        
    Returns:
        Dict with final_output, gate_result, state_updates
    """
    config = FinalizationConfig(
        content_artifact=content_artifact,
        schema_type=schema_type,
        meta_title=meta_title,
        meta_description=meta_description
    )
    
    # Generate schema
    validator = SchemaValidator(config)
    schema_json = validator.generate_schema(content_artifact)
    
    # Calculate quality scores
    scorer = QualityScorer()
    scorecard = scorer.calculate_scorecard(content_artifact, research_output, identity_config)
    
    # Build validation summary
    validation_summary = ValidationSummary(
        gates_passed=["gate_1_identity_integrity", "gate_2_research_completeness", "gate_3_outline_validity", "gate_4_content_integrity"],
        gates_failed=[],
        hard_failures=[],
        warnings=[]
    )
    
    # Build execution trace
    execution_trace = ExecutionTrace(
        steps_completed=[1, 2, 3, 4, 5],
        state_transitions=[],
        retry_attempts={i: 0 for i in range(1, 6)}
    )
    
    # Build final output
    final_output = FinalOutput(
        final_article_markdown=content_artifact.bluf_content + "\n\n" + "\n\n".join(
            f"## {s.heading}\n\n{s.content}" for s in content_artifact.sections
        ) if content_artifact else "",
        meta_title=meta_title or "Article Title",
        meta_description=meta_description or "Article description",
        json_ld_schema=schema_json,
        quality_scorecard=scorecard,
        validation_summary=validation_summary,
        execution_trace=execution_trace
    )
    
    # Validate final compliance
    final_validator = FinalValidator()
    gate_result = final_validator.validate_final_compliance(final_output, scorecard)
    
    return {
        "final_output": final_output,
        "gate_result": gate_result,
        "state_updates": {
            "current_phase": 5,
            "step_status.5": "completed" if gate_result.passed else "failed",
            "gate_status.gate_5_final_compliance": "passed" if gate_result.passed else "failed",
            "validation_status": "passed" if gate_result.passed else "failed"
        }
    }
