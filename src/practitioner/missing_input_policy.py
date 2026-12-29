"""
SEO/GEO Practitioner OS - Missing Input Policy

Handles graceful degradation when required input data is missing.
Based on json_file.txt specification.
"""

from dataclasses import dataclass
from typing import Dict, List, Any, Optional
from .models import TruthMode


@dataclass
class MissingInputPolicy:
    """Policy for handling missing input."""
    field_name: str
    condition: str  # e.g., "null or empty"
    action: str
    state_update: Dict[str, Any]
    notification: str


# Default missing input policies
DEFAULT_POLICIES = [
    MissingInputPolicy(
        field_name="experience_source_data",
        condition="null or empty",
        action="fallback_to_explanatory_authority_only",
        state_update={"truth_mode": TruthMode.EXPLANATORY_AUTHORITY_ONLY},
        notification="No first-hand experience data provided. Using authoritative explanatory voice."
    ),
    MissingInputPolicy(
        field_name="external_source_targets",
        condition="null or empty",
        action="allow_draft_with_citation_needed_flags",
        state_update={},
        notification="Factual claims require verification post-draft."
    ),
    MissingInputPolicy(
        field_name="internal_link_targets",
        condition="null or empty",
        action="skip_internal_linking_without_penalty",
        state_update={},
        notification="No internal links provided for this topic."
    ),
    MissingInputPolicy(
        field_name="schema_eligibility_rules",
        condition="null or ambiguous",
        action="default_to_schema_type_none",
        state_update={"schema_type": "none"},
        notification="Schema type defaulting to none."
    ),
    MissingInputPolicy(
        field_name="competitor_weaknesses",
        condition="null or empty",
        action="proceed_with_semantic_coverage_only",
        state_update={},
        notification="Limited competitive intelligence available."
    )
]


class MissingInputPolicyManager:
    """Manages missing input policies."""
    
    def __init__(self, policies: Optional[List[MissingInputPolicy]] = None):
        self.policies = policies or DEFAULT_POLICIES
    
    def check_missing_inputs(
        self,
        input_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Check for missing inputs and apply policies.
        
        Args:
            input_data: Input data to check
            
        Returns:
            Dict with state updates and notifications
        """
        state_updates: Dict[str, Any] = {}
        notifications: List[str] = []
        
        for policy in self.policies:
            field_value = input_data.get(policy.field_name)
            
            # Check condition
            is_missing = self._check_condition(field_value, policy.condition)
            
            if is_missing:
                # Apply policy
                state_updates.update(policy.state_update)
                notifications.append(policy.notification)
        
        return {
            "state_updates": state_updates,
            "notifications": notifications
        }
    
    def _check_condition(self, value: Any, condition: str) -> bool:
        """Check if value meets the missing condition."""
        if value is None:
            return True
        
        if isinstance(value, str) and value.strip() == "":
            return True
        
        if isinstance(value, (list, dict)) and len(value) == 0:
            return True
        
        return False
    
    
    def apply_policy(
        self,
        field_name: str,
        input_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Apply a specific policy by field name."""
        policy = next((p for p in self.policies if p.field_name == field_name), None)
        
        if policy:
            field_value = input_data.get(policy.field_name)
            is_missing = self._check_condition(field_value, policy.condition)
            
            if is_missing:
                return policy.state_update
        
        return {}
    
    def get_notifications(self) -> List[str]:
        """Get all notifications from policy checks."""
        return [
            p.notification for p in self.policies
        ]
