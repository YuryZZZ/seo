"""
SEO/GEO Practitioner OS - Complete Specification Loader

Loads and validates the complete JSON specification from json_file.txt.
This is the single source of truth for all configuration.
"""

import json
import os
from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
from pathlib import Path


@dataclass
class ValidationCheck:
    """A single validation check from the spec."""

    check_id: str
    gate: str
    check_type: str
    target: Optional[str] = None
    target_field: Optional[str] = None  # Renamed from 'field' to avoid shadowing dataclasses.field
    forbidden_terms: List[str] = field(default_factory=list)
    forbidden_patterns: List[str] = field(default_factory=list)
    valid_values: List[str] = field(default_factory=list)
    condition: Optional[str] = None
    validation: Optional[str] = None
    failure_action: str = "REWRITE_WITHIN_STEP"
    error_message: Optional[str] = None
    minimum: Optional[int] = None
    required_keys: List[str] = field(default_factory=list)
    min_occurrences: Optional[int] = None
    max_length: Optional[int] = None
    target_range: Optional[Dict] = None
    checks: List[Dict] = field(default_factory=list)
    fields: List[str] = field(default_factory=list)
    if_condition: Optional[str] = None
    then_condition: Optional[str] = None


@dataclass
class StepSpec:
    """Complete specification for a pipeline step."""

    step_id: str
    objective: str
    dynamic_variables: Dict[str, str]
    system_instructions: List[str]
    state_updates: List[Dict[str, Any]]
    validation_checks: List[ValidationCheck]
    output_contract: Dict[str, Any]
    handoff_conditions: List[str]


@dataclass
class QualityScoreSpec:
    """Specification for a quality score."""

    weight: float
    threshold_type: str
    threshold: float
    criteria: List[str]
    failure_action: str


@dataclass
class ContentTypeSpec:
    """Specification for a content type."""

    applicable_intents: List[str]
    step_dependencies: Dict[str, List[str]]
    structure_requirements: Dict[str, Any]
    word_count_limits: Dict[str, int]
    schema_allowed: List[str]
    rich_result_eligibility: List[str]
    required_elements: List[str]
    optional_elements: List[str]
    eligibility_warning: str = ""
    disclosure_requirements: List[str] = field(default_factory=list)
    review_methodology_required: bool = False


class SpecificationLoader:
    """Loads and validates the complete JSON specification."""

    def __init__(self, spec_path: str = None):
        if spec_path is None:
            base_dir = Path(__file__).parent.parent.parent
            spec_path = base_dir / "json_file.txt"

        self.spec_path = Path(spec_path)
        self._raw_spec: Dict[str, Any] = {}
        self._loaded = False

        # Parsed components
        self.global_directives: Dict[str, Any] = {}
        self.execution_state_template: Dict[str, Any] = {}
        self.missing_input_policies: Dict[str, Any] = {}
        self.final_output_contract: Dict[str, Any] = {}
        self.failure_action_types: Dict[str, str] = {}
        self.retry_config: Dict[str, Any] = {}
        self.steps: Dict[str, StepSpec] = {}
        self.content_types: Dict[str, ContentTypeSpec] = {}
        self.language_controls: Dict[str, Any] = {}
        self.quality_scoring: Dict[str, QualityScoreSpec] = {}
        self.master_prompt: Dict[str, str] = {}

    def load(self) -> bool:
        """Load the specification from file."""
        try:
            with open(self.spec_path, "r", encoding="utf-8") as f:
                self._raw_spec = json.load(f)

            self._parse_global_directives()
            self._parse_steps()
            self._parse_content_types()
            self._parse_language_controls()
            self._parse_quality_scoring()
            self._parse_master_prompt()

            self._loaded = True
            return True
        except Exception as e:
            print(f"Error loading specification: {e}")
            return False

    def _parse_global_directives(self):
        """Parse global directives from spec."""
        gd = self._raw_spec.get("global_directives", {})

        self.execution_state_template = gd.get("execution_state", {})
        self.missing_input_policies = gd.get("missing_input_policy", {})
        self.final_output_contract = gd.get("final_output_contract", {})
        self.failure_action_types = gd.get("failure_action_types", {})
        self.retry_config = gd.get("retry_configuration", {})

        self.global_directives = {
            "execution_mode": gd.get("execution_mode"),
            "absolute_constraints": gd.get("absolute_constraints", []),
        }

    def _parse_steps(self):
        """Parse all 5 pipeline steps."""
        pipeline = self._raw_spec.get("unified_execution_pipeline", {})

        step_mapping = {
            "step_1_identity_and_truth_setup": "step_1",
            "step_2_research_and_gap_synthesis": "step_2",
            "step_3_strategic_planning": "step_3",
            "step_4_content_execution": "step_4",
            "step_5_schema_validation_and_finalization": "step_5",
        }

        for spec_key, step_id in step_mapping.items():
            if spec_key in pipeline:
                step_data = pipeline[spec_key]

                # Parse validation checks
                validation_checks = []
                for check in step_data.get("validation_checks", []):
                    validation_checks.append(
                        ValidationCheck(
                            check_id=check.get("check_id", ""),
                            gate=check.get("gate", ""),
                            check_type=check.get("type", ""),
                            target=check.get("target"),
                            target_field=check.get(
                                "field"
                            ),  # Map JSON 'field' to dataclass 'target_field'
                            forbidden_terms=check.get("forbidden_terms", []),
                            forbidden_patterns=check.get("forbidden_patterns", []),
                            valid_values=check.get("valid_values", []),
                            condition=check.get("condition"),
                            validation=check.get("validation"),
                            failure_action=check.get("failure_action", "REWRITE_WITHIN_STEP"),
                            error_message=check.get("error_message"),
                            minimum=check.get("minimum"),
                            required_keys=check.get("required_keys", []),
                            min_occurrences=check.get("min_occurrences"),
                            max_length=check.get("max_length"),
                            target_range=check.get("target_range"),
                            checks=check.get("checks", []),
                            fields=check.get("fields", []),
                            if_condition=check.get("if"),
                            then_condition=check.get("then"),
                        )
                    )

                self.steps[step_id] = StepSpec(
                    step_id=step_data.get("step_id", step_id),
                    objective=step_data.get("objective", ""),
                    dynamic_variables=step_data.get("dynamic_variables", {}),
                    system_instructions=step_data.get("system_instructions", []),
                    state_updates=step_data.get("state_updates", []),
                    validation_checks=validation_checks,
                    output_contract=step_data.get("output_contract", {}),
                    handoff_conditions=step_data.get("handoff_conditions", []),
                )

    def _parse_content_types(self):
        """Parse content type templates."""
        types = self._raw_spec.get("content_type_templates", {})

        for type_name, type_data in types.items():
            self.content_types[type_name] = ContentTypeSpec(
                applicable_intents=type_data.get("applicable_intents", []),
                step_dependencies=type_data.get("step_dependencies", {}),
                structure_requirements=type_data.get("structure_requirements", {}),
                word_count_limits=type_data.get("word_count_limits", {}),
                schema_allowed=type_data.get("schema_allowed", []),
                rich_result_eligibility=type_data.get("rich_result_eligibility", []),
                required_elements=type_data.get("required_elements", []),
                optional_elements=type_data.get("optional_elements", []),
                eligibility_warning=type_data.get("eligibility_warning", ""),
                disclosure_requirements=type_data.get("disclosure_requirements", []),
                review_methodology_required=type_data.get("review_methodology_required", False),
            )

    def _parse_language_controls(self):
        """Parse language controls."""
        self.language_controls = self._raw_spec.get("non_generic_language_controls", {})

    def _parse_quality_scoring(self):
        """Parse quality scoring specifications."""
        scoring = self._raw_spec.get("quality_scoring", {})

        for score_name, score_data in scoring.items():
            self.quality_scoring[score_name] = QualityScoreSpec(
                weight=score_data.get("weight", 0.0),
                threshold_type=score_data.get("threshold_type", "preferred_threshold"),
                threshold=score_data.get("threshold", 0.0),
                criteria=score_data.get("criteria", []),
                failure_action=score_data.get("failure_action", "WARNING"),
            )

    def _parse_master_prompt(self):
        """Parse master agent prompt wrapper."""
        self.master_prompt = self._raw_spec.get("master_agent_prompt_wrapper", {})

    def get_step(self, step_number: int) -> Optional[StepSpec]:
        """Get specification for a specific step."""
        return self.steps.get(f"step_{step_number}")

    def get_content_type(self, content_type: str) -> Optional[ContentTypeSpec]:
        """Get specification for a content type."""
        return self.content_types.get(content_type)

    def get_quality_thresholds(self) -> Dict[str, float]:
        """Get all quality score thresholds."""
        return {name: spec.threshold for name, spec in self.quality_scoring.items()}

    def get_hard_failure_thresholds(self) -> Dict[str, float]:
        """Get only hard failure thresholds."""
        return {
            name: spec.threshold
            for name, spec in self.quality_scoring.items()
            if spec.threshold_type == "hard_fail_threshold"
        }

    def get_banned_terms(self) -> Dict[str, List[str]]:
        """Get all banned terms from language controls."""
        return {
            "banned_transitions": self.language_controls.get("banned_transitions", []),
            "banned_phrases": self.language_controls.get("banned_phrases", []),
            "banned_metaphors": self.language_controls.get("banned_metaphors", []),
        }

    def get_master_system_prompt(self) -> str:
        """Get the master system prompt."""
        return self.master_prompt.get("system_command", "")

    def get_execution_directive(self) -> str:
        """Get the execution directive."""
        return self.master_prompt.get("execution_directive", "")

    def create_initial_execution_state(self) -> Dict[str, Any]:
        """Create initial execution state from template."""
        import copy

        return copy.deepcopy(self.execution_state_template)


# Global loader instance
_loader: Optional[SpecificationLoader] = None


def get_spec_loader() -> SpecificationLoader:
    """Get the global specification loader."""
    global _loader
    if _loader is None or not _loader._loaded:
        _loader = SpecificationLoader()
        _loader.load()
    return _loader


def reload_spec() -> bool:
    """Reload the specification from file."""
    global _loader
    _loader = SpecificationLoader()
    return _loader.load()
