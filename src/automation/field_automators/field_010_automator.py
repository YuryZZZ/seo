"""
Field 010 Automator: Hreflang Tags
Generates hreflang mapping for localization-ready pages.
"""

from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field010Automator(BaseAutomator):
    """Generate hreflang tags dictionary."""

    def automate(self, context: Dict[str, Any]) -> Any:
        provided = context.get("hreflang_tags")
        if isinstance(provided, dict) and provided:
            return provided

        canonical = str(
            context.get("canonical_url", context.get("page_url", context.get("target_url", "")))
        ).strip()
        lang = str(context.get("language", "en")).strip().lower()
        country = str(context.get("country", "gb")).strip().lower()
        if not canonical:
            canonical = "https://example.com"

        locale = f"{lang}-{country}"
        return {locale: canonical, "x-default": canonical}

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, dict):
            return False, "hreflang tags must be a dictionary"
        if not value:
            return False, "hreflang tags cannot be empty"
        if "x-default" not in value:
            return False, "hreflang tags must include x-default"
        for locale, url in value.items():
            if locale != "x-default" and "-" not in locale:
                return False, f"Invalid locale format: {locale}"
            if not str(url).startswith(("http://", "https://")):
                return False, f"Invalid hreflang URL for {locale}"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, dict) or not value:
            return 0.0
        score = 0.35
        if "x-default" in value:
            score += 0.25
        if len(value) >= 2:
            score += 0.2
        if all(str(url).startswith("https://") for url in value.values()):
            score += 0.2
        return min(score, 1.0)
