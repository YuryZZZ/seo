"""
Field 028 Automator: Content Length (content_length)
Calculates plain text character length of the content body.
"""

import re
from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field028Automator(BaseAutomator):
    """Calculate character count of plain text content."""

    field_id = 28
    name = "Field 028 Automator"

    def __init__(self):
        super().__init__(field_name="field_028", field_config={})

    def automate(self, context: Dict[str, Any]) -> Any:
        if "content_length" in context and context["content_length"] not in (None, ""):
            try:
                return int(round(float(context["content_length"])))
            except (TypeError, ValueError):
                return 0

        content_html = str(context.get("post_content", context.get("content", "")))
        content_text = re.sub(r"<[^>]+>", " ", content_html)
        content_text = re.sub(r"\s+", " ", content_text).strip()
        return len(content_text)

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, int) or isinstance(value, bool):
            return False, "Expected int"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return 0.0
        return 0.8 if value != 0 else 0.3
