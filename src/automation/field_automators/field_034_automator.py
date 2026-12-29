"""
Field 034 Automator: Word Count (word_count)
Calculates total word count from content body.
"""

import re
from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field034Automator(BaseAutomator):
    """Calculate word count of content body."""

    field_id = 34
    name = "Field 034 Automator"

    def __init__(self):
        super().__init__(field_name="field_034", field_config={})

    def automate(self, context: Dict[str, Any]) -> Any:
        if "word_count" in context and context["word_count"] not in (None, ""):
            try:
                return int(round(float(context["word_count"])))
            except (TypeError, ValueError):
                return 0

        content_html = str(context.get("post_content", context.get("content", "")))
        content_text = re.sub(r"<[^>]+>", " ", content_html)
        words = re.findall(r"\b[\w'-]+\b", content_text)
        return len(words)

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, int) or isinstance(value, bool):
            return False, "Expected int"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return 0.0
        return 0.8 if value != 0 else 0.3
