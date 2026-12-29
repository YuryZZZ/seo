"""
Field 026 Automator: Keyword Density (keyword_density)
Calculates percentage frequency of focus_keyword within the text content.
"""

import re
from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field026Automator(BaseAutomator):
    """Calculate keyword density percentage."""

    field_id = 26
    name = "Field 026 Automator"

    def __init__(self):
        super().__init__(field_name="field_026", field_config={})

    def automate(self, context: Dict[str, Any]) -> Any:
        if "keyword_density" in context and context["keyword_density"] not in (None, ""):
            try:
                return float(context["keyword_density"])
            except (TypeError, ValueError):
                return 0.0

        content_html = str(context.get("post_content", context.get("content", "")))
        content_text = re.sub(r"<[^>]+>", " ", content_html)
        content_text = re.sub(r"\s+", " ", content_text).strip()

        words = re.findall(r"\b[\w'-]+\b", content_text)
        focus = str(context.get("focus_keyword", context.get("keyword", "seo"))).strip().lower()

        if not words or not focus:
            return 0.0

        matches = len(re.findall(r"\b" + re.escape(focus) + r"\b", content_text.lower()))
        return round((matches / len(words)) * 100.0, 3)

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return False, "Expected float"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return 0.0
        return 0.8 if value != 0 else 0.3
