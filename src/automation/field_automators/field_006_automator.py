"""
Field 006 Automator: H1 Generator
Builds an SEO-safe H1 heading aligned with title and focus keyword.
"""

from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field006Automator(BaseAutomator):
    """Generate a clean H1 heading."""

    def automate(self, context: Dict[str, Any]) -> Any:
        h1 = context.get("h1_tag", "")
        if h1:
            return str(h1).strip()

        title = context.get("post_title", context.get("title", "")).strip()
        keyword = context.get("focus_keyword", context.get("keyword", "")).strip()

        if title:
            return title
        if keyword:
            return keyword.title()
        return "Untitled Page"

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not value:
            return False, "H1 is required"

        h1 = str(value).strip()
        if len(h1) < 8:
            return False, "H1 is too short"
        if len(h1) > 90:
            return False, "H1 is too long"
        if "<" in h1 or ">" in h1:
            return False, "H1 must not include raw HTML"
        return True, ""

    def score(self, value: Any) -> float:
        if not value:
            return 0.0
        h1 = str(value).strip()
        score = 0.3
        if 20 <= len(h1) <= 70:
            score += 0.4
        elif 8 <= len(h1) <= 90:
            score += 0.2
        if h1[0].isupper():
            score += 0.1
        if any(c.isdigit() for c in h1):
            score += 0.1
        if any(sep in h1 for sep in (":", "-", "|")):
            score += 0.1
        return min(score, 1.0)
