"""
Field 013 Automator: Mobile Friendly Status
Determines whether a page is mobile friendly and why.
"""

from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field013Automator(BaseAutomator):
    """Generate mobile-friendly verdict."""

    def automate(self, context: Dict[str, Any]) -> Any:
        provided = context.get("mobile_friendly")
        if isinstance(provided, bool):
            return {"mobile_friendly": provided, "reason": "provided"}

        viewport = bool(context.get("has_viewport_tag", True))
        responsive = bool(context.get("is_responsive", True))
        font_ok = bool(context.get("font_size_mobile_ok", True))

        is_mobile_friendly = viewport and responsive and font_ok
        reasons = []
        if not viewport:
            reasons.append("missing viewport tag")
        if not responsive:
            reasons.append("layout not responsive")
        if not font_ok:
            reasons.append("mobile font sizing issues")

        return {
            "mobile_friendly": is_mobile_friendly,
            "reason": ", ".join(reasons) if reasons else "checks passed",
        }

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, dict):
            return False, "Mobile friendly result must be a dictionary"
        if "mobile_friendly" not in value:
            return False, "mobile_friendly key is required"
        if not isinstance(value["mobile_friendly"], bool):
            return False, "mobile_friendly must be boolean"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, dict):
            return 0.0
        return 1.0 if value.get("mobile_friendly") else 0.2
