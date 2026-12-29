"""
Field 025 Automator: External Links Count (external_links_count)
Counts the number of external links in the content or context.
"""

import re
from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field025Automator(BaseAutomator):
    """Count external links in content."""

    field_id = 25
    name = "Field 025 Automator"

    def automate(self, context: Dict[str, Any]) -> Any:
        if "external_links_count" in context and context["external_links_count"] not in (None, ""):
            try:
                return int(round(float(context["external_links_count"])))
            except (TypeError, ValueError):
                return 0

        links = context.get("external_links")
        if isinstance(links, list):
            return len([x for x in links if str(x).strip()])

        content_html = str(context.get("post_content", context.get("content", "")))
        return len([u for u in re.findall(r'href=[\"\']([^\"\']+)[\"\']', content_html, re.I) if u.startswith("http")])

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, int) or isinstance(value, bool):
            return False, "Expected int"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return 0.0
        return 0.8 if value != 0 else 0.3
