"""
Field 038 Automator: Domain Authority (domain_authority)
Extracts and normalizes domain authority metrics from context or default baseline.
"""

from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field038Automator(BaseAutomator):
    """Calculate or extract domain authority."""

    field_id = 38
    name = "Field 038 Automator"

    def __init__(self):
        super().__init__(field_name="field_038", field_config={})

    def automate(self, context: Dict[str, Any]) -> Any:
        val = context.get(
            "domain_authority",
            context.get("da", context.get("domain_rating", context.get("domain_rank"))),
        )
        if val not in (None, ""):
            try:
                return float(val)
            except (TypeError, ValueError):
                return 45.0
        return 45.0

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return False, "Expected float"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return 0.0
        return 0.8 if value != 0 else 0.3
