"""
Field 033 Automator: Last Updated (last_updated)
Generates or verifies ISO 8601 UTC timestamp for content freshness.
"""

from datetime import datetime, timezone
from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field033Automator(BaseAutomator):
    """Provide content last updated ISO 8601 UTC timestamp."""

    field_id = 33
    name = "Field 033 Automator"

    def __init__(self):
        super().__init__(field_name="field_033", field_config={})

    def automate(self, context: Dict[str, Any]) -> Any:
        if "last_updated" in context and context["last_updated"] not in (None, ""):
            return str(context["last_updated"]).strip()
        return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, str):
            return False, "Expected string"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, str):
            return 0.0
        return 1.0 if len(value) >= 6 else 0.4
