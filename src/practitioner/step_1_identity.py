"""
SEO/GEO Practitioner OS - Step 1: Identity and Truth Setup

FULLY IMPLEMENTS json_file.txt specification for Step 1.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
import re
from .models import TruthMode, GateResult
from .spec_loader import get_spec_loader, StepSpec, ValidationCheck


@dataclass
class PersonaConfig:
    """Configuration for the practitioner persona."""
    persona_name: str
    persona_profession: str
    persona_industry: str
    persona_years_experience: Optional[int] = None
    persona_background: Optional[str] = None
    experience_source_data: Optional[Dict[str, Any]] = None
    brand_formality_level: str = "professional"
    personality_traits: List[str] = field(default_factory=list)


@dataclass
class IdentityConfiguration:
    """Output from Step 1: Identity configuration (matches spec output_contract)."""
    persona_voice_locked: str
    truth_mode: TruthMode
    formality_level: str
    authorized_phrases: List[str]
    prohibited_references: List[str]


# Forbidden terms from spec
FORBIDDEN_IDENTITY_TERMS = [
    "content strategist",
    "SEO writer",
    "copywriter",
    "AI assistant",
    "as a language model",
    "I am an AI",
    "as an AI",
    "large language model",
    "machine learning model",
    "writer",
    "strategist",
    "marketer",
    "bot",
    "assistant"
]

# First-person patterns that require experience data (from spec)
FIRST_PERSON_PATTERNS = [
    r"^I (learned|saw|experienced|found|did|performed)",
    r"^In my experience",
    r"^I always recommend",
    r"^Back in my early days",
    r"^I have spent years",
    r"^In my practice",
    r"^I've worked with",
    r"^my clients",
    r"^Our team discovered"
]


class PractitionerIdentity:
    """Manages practitioner identity configuration."""
    
    def __init__(self, config: PersonaConfig):
        self.config = config
    
    def lock_persona(self) -> str:
        """Lock and return the professional identity summary."""
        years_str = f"with {self.config.persona_years_experience} years of experience" if self.config.persona_years_experience else ""
        background_str = f" {self.config.persona_background}" if self.config.persona_background else ""
        
        return f"Practicing {self.config.persona_profession} in {self.config.persona_industry}{years_str}.{background_str}"
    
    def get_authorized_phrases(self) -> List[str]:
        """Get phrases characteristic of this persona."""
        base_phrases = [
            f"In {self.config.persona_industry},",
            f"From a {self.config.persona_profession} perspective,",
            "The reality is, ",
            "Here's what actually works",
            f"The {self.config.persona_industry} standard approach is",
        ]
        
        if self.config.personality_traits:
            base_phrases.extend(self.config.personality_traits)
        
        return base_phrases
    
    def get_prohibited_references(self) -> List[str]:
        """Get self-references that are banned."""
        return FORBIDDEN_IDENTITY_TERMS


class TruthModeManager:
    """Manages truth mode based on experience data availability."""
    
    def __init__(self, experience_source_data: Optional[Dict[str, Any]] = None):
        self.experience_data = experience_source_data
    
    def determine_truth_mode(self) -> TruthMode:
        """Determine truth mode based on experience data presence."""
        if self.experience_data and self._validate_experience_data():
            return TruthMode.FIRST_PERSON_PERMITTED
        return TruthMode.EXPLANATORY_AUTHORITY_ONLY
    
    def _validate_experience_data(self) -> bool:
        """Check if experience data has valid content."""
        if not self.experience_data:
            return False
        
        # Check for at least one meaningful experience indicator
        required_fields = ["case_studies", "client_results", "first_hand_examples"]
        
        for field in required_fields:
            value = self.experience_data.get(field)
            if value:
                if isinstance(value, list) and len(value) > 0:
                    return True
                if isinstance(value, dict) and len(value) > 0:
                    return True
                if isinstance(value, str) and len(value) > 10:
                    return True
        
        return False
    
    def get_notification(self) -> str:
        """Get notification about truth mode selection."""
        if self.experience_data and self._validate_experience_data():
            return "First-hand experience data provided. First-person voice permitted where relevant."
        return "No first-hand experience data provided. Using authoritative explanatory voice."


class IdentityValidator:
    """Validates identity integrity (Gate 1) - FULLY IMPLEMENTS SPEC."""
    
    def validate_identity_integrity(
        self,
        voice_sample: str,
        truth_mode: TruthMode,
        experience_data: Optional[Dict[str, Any]] = None
    ) -> GateResult:
        """Run all Gate 1 validation checks from spec."""
        errors = []
        warnings = []
        
        # Check 1: identity_integrity - forbidden_terms_absent
        forbidden_found = self._check_forbidden_terms(voice_sample)
        if forbidden_found:
            errors.append(f"Identity leak detected: Generic writer terminology found: {', '.join(forbidden_found)}")
        
        # Check 2: truth_mode_assignment - field_exists_and_valid
        if not truth_mode:
            errors.append("Truth mode not assigned")
        elif truth_mode.value not in ["first_person_permitted", "explanatory_authority_only"]:
            errors.append(f"Invalid truth mode: {truth_mode.value}")
        
        # Check 3: no_unauthorized_biography - conditional_forbidden
        if truth_mode == TruthMode.EXPLANATORY_AUTHORITY_ONLY or not experience_data:
            unauthorized_bio = self._check_unauthorized_biography(voice_sample)
            if unauthorized_bio:
                errors.append(f"Fabricated biography detected without supporting data: {unauthorized_bio}")
        
        return GateResult(
            gate_id="gate_1_identity_integrity",
            passed=len(errors) == 0,
            errors=errors,
            warnings=warnings
        )
    
    def _check_forbidden_terms(self, text: str) -> List[str]:
        """Check for forbidden identity terms in text."""
        found = []
        text_lower = text.lower()
        for term in FORBIDDEN_IDENTITY_TERMS:
            if term.lower() in text_lower:
                found.append(term)
        return found
    
    def _check_unauthorized_biography(self, text: str) -> Optional[str]:
        """Check for first-person patterns without experience data."""
        if not text:
            return None
        
        for pattern in FIRST_PERSON_PATTERNS:
            if re.search(pattern, text, re.IGNORECASE | re.MULTILINE):
                return pattern.replace(r"^", "").replace(r"(", "").replace(r")", "").replace(r"|", " OR ")
        return None


def execute_step_1(input_data: Dict[str, Any]) -> Dict[str, Any]:
    """Execute Step 1: Identity and Truth Setup.
    
    FULLY IMPLEMENTS json_file.txt specification.
    
    Returns:
        Dict with:
        - identity_configuration: IdentityConfiguration
        - gate_result: GateResult
        - state_updates: Dict
        - handoff_met: bool
    """
    # Load spec
    spec_loader = get_spec_loader()
    step_spec = spec_loader.get_step(1)
    
    # Create persona config from dynamic variables
    config = PersonaConfig(
        persona_name=input_data.get("persona_name", "SEO Practitioner"),
        persona_profession=input_data.get("persona_profession", "SEO Specialist"),
        persona_industry=input_data.get("persona_industry", "Digital Marketing"),
        persona_years_experience=input_data.get("persona_years_experience"),
        persona_background=input_data.get("persona_background"),
        experience_source_data=input_data.get("experience_source_data"),
        brand_formality_level=input_data.get("brand_formality_level", "professional"),
        personality_traits=input_data.get("personality_traits", [])
    )
    
    # Execute step logic
    identity = PractitionerIdentity(config)
    truth_manager = TruthModeManager(config.experience_source_data)
    
    identity_config = IdentityConfiguration(
        persona_voice_locked=identity.lock_persona(),
        truth_mode=truth_manager.determine_truth_mode(),
        formality_level=config.brand_formality_level,
        authorized_phrases=identity.get_authorized_phrases(),
        prohibited_references=identity.get_prohibited_references()
    )
    
    # Run Gate 1 validation
    validator = IdentityValidator()
    gate_result = validator.validate_identity_integrity(
        voice_sample=identity_config.persona_voice_locked,
        truth_mode=identity_config.truth_mode,
        experience_data=config.experience_source_data
    )
    
    # State updates from spec
    state_updates = {
        "current_phase": "step_1",
        "step_status.step_1": "completed" if gate_result.passed else "failed",
        "truth_mode": identity_config.truth_mode.value,
        "phase_outputs.step_1": identity_config.__dict__
    }
    
    # Check handoff conditions
    handoff_met = (
        gate_result.passed and
        identity_config.truth_mode is not None and
        len(gate_result.errors) == 0
    )
    
    return {
        "identity_configuration": identity_config,
        "gate_result": gate_result,
        "state_updates": state_updates,
        "handoff_met": handoff_met,
        "notification": truth_manager.get_notification()
    }
