"""
Field 018 Automator: Internal Links Count
Counts internal links from link lists or HTML content.
"""

from typing import Any, Dict, Tuple
import re

from .base_automator import BaseAutomator


class Field018Automator(BaseAutomator):
    """Generate internal link count."""

    field_id = 18
    name = "Field 018 Automator"

    def automate(self, context: Dict[str, Any]) -> Any:
        links = context.get("internal_links")
        if isinstance(links, list):
            return len([link for link in links if str(link).strip()])

        html = str(context.get("post_content", ""))
        if not html:
            return 0

        # Relative links and same-domain absolute links are treated as internal.
        rel_links = re.findall(r'href=["\']/(?!/)[^"\']+["\']', html, flags=re.IGNORECASE)
        same_domain_links = re.findall(
            r'href=["\']https?://[^/"\']+/[^"\']*["\']',
            html,
            flags=re.IGNORECASE,
        )
        return len(rel_links) + len(same_domain_links)

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, int):
            return False, "Internal links count must be an integer"
        if value < 0:
            return False, "Internal links count cannot be negative"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, int) or value < 0:
            return 0.0
        if value >= 8:
            return 1.0
        if value >= 4:
            return 0.8
        if value >= 2:
            return 0.6
        if value >= 1:
            return 0.4
        return 0.1
