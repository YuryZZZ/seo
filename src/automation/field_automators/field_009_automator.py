"""
Field 009 Automator: Robots Meta
Builds robots meta directives from page intent and publish flags.
"""

from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


VALID_DIRECTIVES = {
    "index", "noindex", "follow", "nofollow", "noarchive", "nosnippet", "max-snippet:50"
}


class Field009Automator(BaseAutomator):
    """Generate robots directives string."""

    def automate(self, context: Dict[str, Any]) -> Any:
        existing = context.get("robots_meta", context.get("robots_directives", "")).strip()
        if existing:
            return existing

        is_draft = bool(context.get("is_draft", False))
        is_private = bool(context.get("is_private", False))

        if is_draft or is_private:
            return "noindex, nofollow"
        return "index, follow"

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not value:
            return False, "Robots directives are required"
        directives = [d.strip() for d in str(value).split(",") if d.strip()]
        if not directives:
            return False, "Robots directives are empty"
        if "index" in directives and "noindex" in directives:
            return False, "Conflicting directives: index + noindex"
        if "follow" in directives and "nofollow" in directives:
            return False, "Conflicting directives: follow + nofollow"
        unknown = [d for d in directives if d not in VALID_DIRECTIVES]
        if unknown:
            return False, f"Unknown robots directives: {unknown}"
        return True, ""

    def score(self, value: Any) -> float:
        if not value:
            return 0.0
        directives = [d.strip() for d in str(value).split(",") if d.strip()]
        score = 0.4
        if len(directives) in (2, 3):
            score += 0.2
        if "index" in directives or "noindex" in directives:
            score += 0.2
        if "follow" in directives or "nofollow" in directives:
            score += 0.2
        return min(score, 1.0)
