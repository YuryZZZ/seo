"""
Field 022 Automator: H2 Tags Count (h2_tags_count)
Counts the number of H2 subheadings in the content.
"""

import re
from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field022Automator(BaseAutomator):
    """Count H2 tags in content."""

    field_id = 22
    name = "Field 022 Automator"

    def automate(self, context: Dict[str, Any]) -> Any:
        if "h2_tags_count" in context and context["h2_tags_count"] not in (None, ""):
            try:
                return int(round(float(context["h2_tags_count"])))
            except (TypeError, ValueError):
                return 0

        content_html = str(context.get("post_content", context.get("content", "")))
        matches = re.findall(r"<h2[^>]*>(.*?)</h2>", content_html, re.I | re.S)
        return len(matches)

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, int) or isinstance(value, bool):
            return False, "Expected int"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return 0.0
        return 0.8 if value != 0 else 0.3
