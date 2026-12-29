"""
Field 027 Automator: LSI Keywords (lsi_keywords)
Generates or extracts semantically relevant LSI keyword variations.
"""

from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field027Automator(BaseAutomator):
    """Generate LSI keyword variations."""

    field_id = 27
    name = "Field 027 Automator"

    def __init__(self):
        super().__init__(field_name="field_027", field_config={})

    def automate(self, context: Dict[str, Any]) -> Any:
        if "lsi_keywords" in context and context["lsi_keywords"] not in (None, ""):
            raw = context["lsi_keywords"]
            if isinstance(raw, list):
                return raw
            if isinstance(raw, str):
                return [part.strip() for part in raw.split(",") if part.strip()]
            return [raw]

        focus = str(context.get("focus_keyword", context.get("keyword", "seo"))).strip().lower()
        if not focus:
            focus = "seo"

        return [
            f"{focus} strategy",
            f"{focus} tips",
            f"{focus} checklist",
            f"{focus} examples",
            f"best {focus}",
        ]

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, list):
            return False, "Expected list"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, list):
            return 0.0
        length = len(value)
        return 1.0 if length >= 3 else 0.6 if length >= 1 else 0.2
