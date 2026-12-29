"""
Field 037 Automator: Referring Domains (referring_domains)
Calculates or normalizes referring domain counts from context or default metrics.
"""

from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field037Automator(BaseAutomator):
    """Calculate or extract referring domains count."""

    field_id = 37
    name = "Field 037 Automator"

    def __init__(self):
        super().__init__(field_name="field_037", field_config={})

    def automate(self, context: Dict[str, Any]) -> Any:
        val = context.get(
            "referring_domains",
            context.get(
                "ref_domains",
                context.get(
                    "domains_count",
                    context.get(
                        "referring_domain_count",
                        context.get("referring_domains_count"),
                    ),
                ),
            ),
        )
        if isinstance(val, list):
            return len(val)
        if val not in (None, ""):
            try:
                return int(round(float(val)))
            except (TypeError, ValueError):
                return 35
        return 35

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, int) or isinstance(value, bool):
            return False, "Expected int"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, int) or isinstance(value, bool):
            return 0.0
        return 0.8 if value != 0 else 0.3
