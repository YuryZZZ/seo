"""
Field 030 Automator: Image Alt Tags (image_alt_tags)
Extracts or normalizes image alt attributes from HTML content.
"""

import re
from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field030Automator(BaseAutomator):
    """Extract image alt tags from HTML content."""

    field_id = 30
    name = "Field 030 Automator"

    def __init__(self):
        super().__init__(field_name="field_030", field_config={})

    def automate(self, context: Dict[str, Any]) -> Any:
        if "image_alt_tags" in context and context["image_alt_tags"] not in (None, ""):
            raw = context["image_alt_tags"]
            if isinstance(raw, list):
                return [str(x).strip() for x in raw if str(x).strip()]
            if isinstance(raw, str):
                return [part.strip() for part in raw.split(",") if part.strip()]
            return [str(raw)]

        content_html = str(context.get("post_content", context.get("content", "")))
        matches = re.findall(r'alt=[\"\']([^\"\']*)[\"\']', content_html, re.I)
        return [alt.strip() for alt in matches if alt.strip()]

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, list):
            return False, "Expected list"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, list):
            return 0.0
        length = len(value)
        return 1.0 if length >= 3 else 0.6 if length >= 1 else 0.2
