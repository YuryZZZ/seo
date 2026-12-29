"""
Field 017 Automator: Breadcrumb Schema
Generates breadcrumb structured data skeleton.
"""

from typing import Any, Dict, Tuple, List

from .base_automator import BaseAutomator


class Field017Automator(BaseAutomator):
    """Generate breadcrumb list schema."""

    field_id = 17
    name = "Field 017 Automator"

    def automate(self, context: Dict[str, Any]) -> Any:
        url = str(context.get("canonical_url", context.get("page_url", "https://example.com"))).strip()
        title = str(context.get("post_title", context.get("title", "Page"))).strip() or "Page"
        site_name = str(context.get("site_name", "Home")).strip() or "Home"

        home_url = context.get("site_url") or url.split("/", 3)[:3]
        if isinstance(home_url, list):
            home_url = "/".join(home_url)

        items: List[Dict[str, Any]] = [
            {
                "@type": "ListItem",
                "position": 1,
                "name": site_name,
                "item": home_url,
            },
            {
                "@type": "ListItem",
                "position": 2,
                "name": title,
                "item": url,
            },
        ]

        return {
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": items,
        }

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, dict):
            return False, "Breadcrumb schema must be a dictionary"
        if value.get("@type") != "BreadcrumbList":
            return False, "Breadcrumb schema @type must be BreadcrumbList"
        items = value.get("itemListElement")
        if not isinstance(items, list) or len(items) < 2:
            return False, "Breadcrumb schema needs at least two list items"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, dict):
            return 0.0
        score = 0.3
        if value.get("@context") == "https://schema.org":
            score += 0.2
        items = value.get("itemListElement", [])
        if isinstance(items, list) and len(items) >= 2:
            score += 0.3
            if all("position" in item and "item" in item for item in items):
                score += 0.2
        return min(score, 1.0)
