"""
Field 015 Automator: XML Sitemap Inclusion
Determines whether the URL is listed in sitemap strategy.
"""

from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field015Automator(BaseAutomator):
    """Generate sitemap inclusion decision."""

    def automate(self, context: Dict[str, Any]) -> Any:
        if "xml_sitemap_inclusion" in context:
            return bool(context.get("xml_sitemap_inclusion"))

        noindex = str(context.get("robots_meta", "")).lower().find("noindex") >= 0
        is_draft = bool(context.get("is_draft", False))
        return not (noindex or is_draft)

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, bool):
            return False, "XML sitemap inclusion must be boolean"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, bool):
            return 0.0
        return 1.0 if value else 0.4
