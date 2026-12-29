"""
Field 007 Automator: Focus Keyword Extractor
Extracts or normalizes the primary target keyword phrase.
"""

from typing import Any, Dict, Tuple
import re

from .base_automator import BaseAutomator


STOP_WORDS = {
    "a", "an", "the", "and", "or", "for", "with", "to", "of", "in", "on", "by",
    "is", "are", "be", "your", "our", "this", "that", "how", "what", "why"
}


class Field007Automator(BaseAutomator):
    """Generate primary focus keyword."""

    def automate(self, context: Dict[str, Any]) -> Any:
        existing = context.get("focus_keyword", context.get("keyword", "")).strip()
        if existing:
            return existing.lower()

        source = context.get("post_title", context.get("title", "")).lower()
        source = re.sub(r"[^a-z0-9\s-]", " ", source)
        words = [w for w in source.split() if w and w not in STOP_WORDS]
        if not words:
            return "seo optimization"
        return " ".join(words[:3])

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not value:
            return False, "Focus keyword is required"
        keyword = str(value).strip()
        if len(keyword) < 3:
            return False, "Focus keyword is too short"
        if len(keyword.split()) > 4:
            return False, "Focus keyword should be <= 4 words"
        if re.search(r"[^a-zA-Z0-9\s-]", keyword):
            return False, "Focus keyword contains invalid characters"
        return True, ""

    def score(self, value: Any) -> float:
        if not value:
            return 0.0
        keyword = str(value).strip()
        words = keyword.split()
        score = 0.35
        if 2 <= len(words) <= 3:
            score += 0.4
        elif len(words) == 1 or len(words) == 4:
            score += 0.2
        if all(w.islower() for w in words):
            score += 0.1
        if all(len(w) >= 3 for w in words):
            score += 0.15
        return min(score, 1.0)
