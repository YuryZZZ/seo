"""
Field 029 Automator: Readability Score (readability_score)
Calculates reading ease score based on average sentence length.
"""

import re
from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field029Automator(BaseAutomator):
    """Calculate readability ease score."""

    field_id = 29
    name = "Field 029 Automator"

    def __init__(self):
        super().__init__(field_name="field_029", field_config={})

    def automate(self, context: Dict[str, Any]) -> Any:
        if "readability_score" in context and context["readability_score"] not in (None, ""):
            try:
                return float(context["readability_score"])
            except (TypeError, ValueError):
                return 0.0

        content_html = str(context.get("post_content", context.get("content", "")))
        content_text = re.sub(r"<[^>]+>", " ", content_html)
        content_text = re.sub(r"\s+", " ", content_text).strip()

        words = re.findall(r"\b[\w'-]+\b", content_text)
        sentences = max(1, len(re.findall(r"[.!?]+", content_text)))
        avg = len(words) / sentences if words else 40
        return round(max(0.0, min(100.0, 100.0 - avg * 1.6)), 2)

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return False, "Expected float"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return 0.0
        return 0.8 if value != 0 else 0.3
