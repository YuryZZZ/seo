"""
Field 008 Automator: Secondary Keywords
Produces supporting keyword variants for topical coverage.
"""

from typing import Any, Dict, Tuple, List

from .base_automator import BaseAutomator


class Field008Automator(BaseAutomator):
    """Generate secondary keywords list."""

    def automate(self, context: Dict[str, Any]) -> Any:
        provided = context.get("secondary_keywords")
        if isinstance(provided, list) and provided:
            clean = [str(k).strip().lower() for k in provided if str(k).strip()]
            if clean:
                return list(dict.fromkeys(clean))

        focus = str(context.get("focus_keyword", context.get("keyword", "seo"))).strip().lower()
        base = focus if focus else "seo"

        variants = [
            f"best {base}",
            f"{base} guide",
            f"{base} tips",
            f"{base} checklist",
            f"{base} strategy",
        ]
        return variants

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, list):
            return False, "Secondary keywords must be a list"
        if not value:
            return False, "Secondary keywords list is empty"
        if len(value) > 12:
            return False, "Secondary keywords list is too large"
        if any(not str(item).strip() for item in value):
            return False, "Secondary keywords contain empty values"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, list) or not value:
            return 0.0
        unique = len(set(str(v).strip().lower() for v in value))
        score = 0.3
        if 4 <= len(value) <= 8:
            score += 0.35
        elif 2 <= len(value) <= 12:
            score += 0.2
        diversity = unique / max(1, len(value))
        score += min(0.35, diversity * 0.35)
        return min(score, 1.0)
