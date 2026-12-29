"""
SEO/GEO Practitioner OS - Core Data Models

Implements the 5-step sequential execution pipeline with gates.
Based on json_file.txt specification.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
from enum import Enum


class StepStatus(str, Enum):
    """Status of each execution step."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class GateStatus(str, Enum):
    """Status of validation gates."""
    PENDING = "pending"
    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"


class FailureAction(str, Enum):
    """Failure action types."""
    HARD_FAIL = "HARD_FAIL"
    REWRITE_WITHIN_STEP = "REWRITE_WITHIN_STEP"
    RETURN_TO_PREVIOUS_STEP = "RETURN_TO_PREVIOUS_STEP"
    HALT_AND_REPORT = "HALT_AND_REPORT"


class TruthMode(str, Enum):
    """Truth mode based on experience data availability."""
    FIRST_PERSON_PERMITTED = "first_person_permitted"
    EXPLANATORY_AUTHORITY_ONLY = "explanatory_authority_only"


@dataclass
class ExecutionState:
    """Complete execution state for the state machine."""
    current_phase: int = 0
    step_status: Dict[int, StepStatus] = field(default_factory=lambda: {i: StepStatus.PENDING for i in range(1, 6)})
    gate_status: Dict[str, GateStatus] = field(default_factory=lambda: {
        "gate_1_identity_integrity": GateStatus.PENDING,
        "gate_2_research_completeness": GateStatus.PENDING,
        "gate_3_outline_validity": GateStatus.PENDING,
        "gate_4_content_integrity": GateStatus.PENDING,
        "gate_5_final_compliance": GateStatus.PENDING
    })
    phase_outputs: Dict[str, Any] = field(default_factory=dict)
    accumulated_errors: List[str] = field(default_factory=list)
    retry_counters: Dict[int, int] = field(default_factory=lambda: {i: 0 for i in range(1, 6)})
    truth_mode: Optional[TruthMode] = None
    schema_type: Optional[str] = None
    validation_status: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "current_phase": self.current_phase,
            "step_status": dict(self.step_status),
            "gate_status": dict(self.gate_status),
            "phase_outputs": dict(self.phase_outputs),
            "accumulated_errors": list(self.accumulated_errors),
            "retry_counters": dict(self.retry_counters),
            "truth_mode": self.truth_mode.value if self.truth_mode else None,
            "schema_type": self.schema_type,
            "validation_status": self.validation_status
        }


@dataclass
class GateResult:
    """Result of a gate validation check."""
    gate_id: str
    passed: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


@dataclass
class QualityScorecard:
    """Quality scores for final output (0-1 scale)."""
    practitioner_authenticity_score: float = 0.0
    information_gain_score: float = 0.0
    eeat_score: float = 0.0
    natural_language_score: float = 0.0
    seo_geo_score: float = 0.0
    visual_consistency_score: float = 0.0
    
    def overall_score(self) -> float:
        """Calculate weighted overall score."""
        weights = {
            "practitioner_authenticity_score": 0.20,
            "information_gain_score": 0.20,
            "eeat_score": 0.20,
            "natural_language_score": 0.15,
            "seo_geo_score": 0.15,
            "visual_consistency_score": 0.10
        }
        return sum(getattr(self, k) * v for k, v in weights.items())

    def to_dict(self) -> Dict[str, Any]:
        return {
            "practitioner_authenticity_score": self.practitioner_authenticity_score,
            "information_gain_score": self.information_gain_score,
            "eeat_score": self.eeat_score,
            "natural_language_score": self.natural_language_score,
            "seo_geo_score": self.seo_geo_score,
            "visual_consistency_score": self.visual_consistency_score,
            "overall_score": self.overall_score()
        }



@dataclass
class ValidationSummary:
    """Summary of all validation results."""
    gates_passed: List[str] = field(default_factory=list)
    gates_failed: List[str] = field(default_factory=list)
    hard_failures: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "gates_passed": self.gates_passed,
            "gates_failed": self.gates_failed,
            "hard_failures": self.hard_failures,
            "warnings": self.warnings
        }


@dataclass
class ExecutionTrace:
    """Trace of execution steps and state transitions."""
    steps_completed: List[int] = field(default_factory=list)
    state_transitions: List[Dict[str, Any]] = field(default_factory=list)
    retry_attempts: Dict[int, int] = field(default_factory=lambda: {i: 0 for i in range(1, 6)})
    
    def add_step(self, step: int) -> None:
        self.steps_completed.append(step)
    
    def add_transition(self, transition: Dict[str, Any]) -> None:
        self.state_transitions.append(transition)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "steps_completed": self.steps_completed,
            "state_transitions": self.state_transitions,
            "retry_attempts": dict(self.retry_attempts)
        }


@dataclass
class FinalOutput:
    """Final output contract with 6 required fields."""
    final_article_markdown: str
    meta_title: str
    meta_description: str
    json_ld_schema: Optional[str]
    quality_scorecard: QualityScorecard
    validation_summary: ValidationSummary
    execution_trace: ExecutionTrace
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "final_article_markdown": self.final_article_markdown,
            "meta_title": self.meta_title,
            "meta_description": self.meta_description,
            "json_ld_schema": self.json_ld_schema,
            "quality_scorecard": self.quality_scorecard.to_dict(),
            "validation_summary": self.validation_summary.to_dict(),
            "execution_trace": self.execution_trace.to_dict()
        }
