"""
Field 023 Automator: H3 Tags Count (h3_tags_count)
Counts the number of H3 subheadings in the content.
"""

import re
from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field023Automator(BaseAutomator):
    """Count H3 tags in content."""

    field_id = 23
    name = "Field 023 Automator"

    def automate(self, context: Dict[str, Any]) -> Any:
        if "h3_tags_count" in context and context["h3_tags_count"] not in (None, ""):
            try:
                return int(round(float(context["h3_tags_count"])))
            except (TypeError, ValueError):
                return 0

        content_html = str(context.get("post_content", context.get("content", "")))
        matches = re.findall(r"<h3[^>]*>(.*?)</h3>", content_html, re.I | re.S)
        return len(matches)

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, int) or isinstance(value, bool):
            return False, "Expected int"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return 0.0
        return 0.8 if value != 0 else 0.3
