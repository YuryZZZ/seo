"""
Field 020 Automator: Technical SEO Summary
Builds a concise technical readiness summary for downstream QA.
"""

from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field020Automator(BaseAutomator):
    """Generate technical SEO summary string."""

    field_id = 20
    name = "Field 020 Automator"

    def automate(self, context: Dict[str, Any]) -> Any:
        checklist = {
            "https": str(context.get("canonical_url", context.get("page_url", ""))).startswith("https://"),
            "has_robots": bool(context.get("robots_meta") or context.get("robots_directives")),
            "in_sitemap": bool(context.get("xml_sitemap_inclusion", True)),
            "mobile": bool(context.get("mobile_friendly", True)),
            "schema": bool(context.get("schema_markup")),
        }

        passed = [k for k, v in checklist.items() if v]
        failed = [k for k, v in checklist.items() if not v]

        if not failed:
            return "Technical SEO ready: all core checks passed"
        return f"Technical SEO partial: passed={','.join(passed)}; failed={','.join(failed)}"

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not value:
            return False, "Technical SEO summary is required"
        text = str(value)
        if len(text) < 20:
            return False, "Technical SEO summary is too short"
        if len(text) > 260:
            return False, "Technical SEO summary is too long"
        return True, ""

    def score(self, value: Any) -> float:
        if not value:
            return 0.0
        text = str(value).lower()
        score = 0.3
        if "ready" in text:
            score += 0.3
        if "passed=" in text:
            score += 0.2
        if "failed=" in text:
            score += 0.2
        return min(score, 1.0)
