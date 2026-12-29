"""
Field 036 Automator: Backlink Count (backlink_count)
Calculates or normalizes backlink counts from context or default metrics.
"""

from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field036Automator(BaseAutomator):
    """Calculate or extract backlink count."""

    field_id = 36
    name = "Field 036 Automator"

    def __init__(self):
        super().__init__(field_name="field_036", field_config={})

    def automate(self, context: Dict[str, Any]) -> Any:
        val = context.get(
            "backlink_count",
            context.get("backlinks", context.get("inbound_links", context.get("total_backlinks"))),
        )
        if isinstance(val, list):
            return len(val)
        if val not in (None, ""):
            try:
                return int(round(float(val)))
            except (TypeError, ValueError):
                return 120
        return 120

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, int) or isinstance(value, bool):
            return False, "Expected int"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, int) or isinstance(value, bool):
            return 0.0
        return 0.8 if value != 0 else 0.3
