"""
Field 012 Automator: Page Speed Score
Derives a normalized page-speed score from available timing metrics.
"""

from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field012Automator(BaseAutomator):
    """Generate page speed score (0-100)."""

    def automate(self, context: Dict[str, Any]) -> Any:
        if "page_speed_score" in context:
            try:
                return int(round(float(context["page_speed_score"])))
            except (TypeError, ValueError):
                pass

        lcp_ms = float(context.get("lcp_ms", context.get("largest_contentful_paint_ms", 2600)))
        ttfb_ms = float(context.get("ttfb_ms", context.get("server_response_time_ms", 500)))
        cls = float(context.get("cls", 0.12))

        score = 100
        score -= min(45, max(0, int((lcp_ms - 1500) / 100)))
        score -= min(30, max(0, int((ttfb_ms - 200) / 30)))
        score -= min(25, max(0, int(cls * 100)))
        return max(0, min(100, score))

    def validate(self, value: Any) -> Tuple[bool, str]:
        try:
            score = float(value)
        except (TypeError, ValueError):
            return False, "Page speed score must be numeric"
        if score < 0 or score > 100:
            return False, "Page speed score must be between 0 and 100"
        return True, ""

    def score(self, value: Any) -> float:
        try:
            score = float(value)
        except (TypeError, ValueError):
            return 0.0
        return max(0.0, min(1.0, score / 100.0))
