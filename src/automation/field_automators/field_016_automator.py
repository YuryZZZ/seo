"""
Field 016 Automator: Image Optimization Status
Evaluates featured image SEO readiness.
"""

from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field016Automator(BaseAutomator):
    """Generate image optimization status."""

    field_id = 16
    name = "Field 016 Automator"

    def automate(self, context: Dict[str, Any]) -> Any:
        width = int(context.get("featured_image_width", 1200))
        alt_val = context.get("featured_image_alt") or context.get("image_alt_text") or ""
        has_alt = bool(str(alt_val).strip())
        compressed = bool(context.get("image_compressed", True))

        return {
            "is_optimized": width >= 1200 and has_alt and compressed,
            "width": width,
            "has_alt_text": has_alt,
            "compressed": compressed,
        }

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, dict):
            return False, "Image optimization status must be a dictionary"
        for key in ("is_optimized", "width", "has_alt_text", "compressed"):
            if key not in value:
                return False, f"Image optimization status missing key: {key}"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, dict):
            return 0.0
        score = 0.25
        if value.get("width", 0) >= 1200:
            score += 0.25
        if value.get("has_alt_text"):
            score += 0.25
        if value.get("compressed"):
            score += 0.25
        return min(score, 1.0)
