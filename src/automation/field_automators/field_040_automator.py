"""
Field 040 Automator: Spam Score (spam_score)
Extracts and normalizes backlink spam score metrics from context or default baseline.
"""

from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field040Automator(BaseAutomator):
    """Calculate or extract spam score."""

    field_id = 40
    name = "Field 040 Automator"

    def __init__(self):
        super().__init__(field_name="field_040", field_config={})

    def automate(self, context: Dict[str, Any]) -> Any:
        val = context.get(
            "spam_score",
            context.get(
                "spam_rate",
                context.get("spam_rating", context.get("spam_risk")),
            ),
        )
        if val not in (None, ""):
            try:
                return float(val)
            except (TypeError, ValueError):
                return 8.5
        return 8.5

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return False, "Expected float"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return 0.0
        return 0.8 if value != 0 else 0.3
