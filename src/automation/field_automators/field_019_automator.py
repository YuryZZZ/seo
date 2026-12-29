"""
Field 019 Automator: External Links Count
Counts outbound references to external domains.
"""

from typing import Any, Dict, Tuple
import re

from .base_automator import BaseAutomator


class Field019Automator(BaseAutomator):
    """Generate external link count."""

    field_id = 19
    name = "Field 019 Automator"

    def automate(self, context: Dict[str, Any]) -> Any:
        links = context.get("external_links")
        if isinstance(links, list):
            return len([link for link in links if str(link).strip()])

        html = str(context.get("post_content", ""))
        if not html:
            return 0

        outbound = re.findall(
            r'href=["\']https?://[^"\']+["\']',
            html,
            flags=re.IGNORECASE,
        )
        return len(outbound)

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, int):
            return False, "External links count must be an integer"
        if value < 0:
            return False, "External links count cannot be negative"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, int) or value < 0:
            return 0.0
        if 2 <= value <= 10:
            return 1.0
        if value == 1 or 11 <= value <= 15:
            return 0.7
        if value == 0:
            return 0.2
        return 0.5
