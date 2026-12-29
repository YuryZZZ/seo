"""
Field 021 Automator: H1 Tag (h1_tag)
Extracts or synthesizes the H1 heading for the page.
"""

from html import unescape
import re
from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field021Automator(BaseAutomator):
    """Generate H1 heading tag."""

    field_id = 21
    name = "Field 021 Automator"

    def automate(self, context: Dict[str, Any]) -> Any:
        if "h1_tag" in context and context["h1_tag"] not in (None, ""):
            return str(context["h1_tag"]).strip()

        content_html = str(context.get("post_content", context.get("content", "")))
        h1_matches = re.findall(r"<h1[^>]*>(.*?)</h1>", content_html, re.I | re.S)
        if h1_matches:
            cleaned = re.sub(r"<[^>]+>", "", h1_matches[0])
            cleaned = unescape(cleaned).strip()
            if cleaned:
                return cleaned

        focus = str(context.get("focus_keyword", context.get("keyword", "seo"))).strip()
        val = context.get("post_title") or context.get("title") or focus or "Untitled Page"
        return str(val).strip()

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, str):
            return False, "Expected string"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, str):
            return 0.0
        return 1.0 if len(str(value).strip()) >= 6 else 0.4
