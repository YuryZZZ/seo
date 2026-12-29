"""
Field 035 Automator: Paragraph Count (paragraph_count)
Calculates paragraph count from HTML <p> tags or double newline paragraph splits.
"""

import re
from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field035Automator(BaseAutomator):
    """Calculate paragraph count from HTML or plain text."""

    field_id = 35
    name = "Field 035 Automator"

    def __init__(self):
        super().__init__(field_name="field_035", field_config={})

    def automate(self, context: Dict[str, Any]) -> Any:
        if "paragraph_count" in context and context["paragraph_count"] not in (None, ""):
            try:
                return int(round(float(context["paragraph_count"])))
            except (TypeError, ValueError):
                return 0

        raw_content = str(context.get("post_content", context.get("content", "")))
        p_tags = re.findall(r"<p\b[^>]*>.*?</p>", raw_content, re.I | re.S)
        if p_tags:
            return len(p_tags)

        splits = [p.strip() for p in re.split(r"\n\s*\n", raw_content) if p.strip()]
        return len(splits)

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, int) or isinstance(value, bool):
            return False, "Expected int"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return 0.0
        return 0.8 if value != 0 else 0.3
