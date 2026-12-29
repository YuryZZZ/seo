"""
Field 032 Automator: Table of Contents (table_of_contents)
Extracts structured table of contents from HTML headings or normalizes lists.
"""

import re
from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field032Automator(BaseAutomator):
    """Generate or extract table of contents."""

    field_id = 32
    name = "Field 032 Automator"

    def __init__(self):
        super().__init__(field_name="field_032", field_config={})

    def automate(self, context: Dict[str, Any]) -> Any:
        if "table_of_contents" in context and context["table_of_contents"] not in (None, ""):
            raw = context["table_of_contents"]
            if isinstance(raw, list):
                return raw
            if isinstance(raw, str):
                return [part.strip() for part in raw.split(",") if part.strip()]
            return [raw]

        content_html = str(context.get("post_content", context.get("content", "")))
        h2_matches = re.findall(r"<h2[^>]*>(.*?)</h2>", content_html, re.I | re.S)
        h3_matches = re.findall(r"<h3[^>]*>(.*?)</h3>", content_html, re.I | re.S)

        toc = []
        for match in h2_matches:
            text = re.sub(r"<[^>]+>", "", match).strip()
            if text:
                toc.append({"level": 2, "text": text})

        for match in h3_matches:
            text = re.sub(r"<[^>]+>", "", match).strip()
            if text:
                toc.append({"level": 3, "text": text})

        return toc

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, list):
            return False, "Expected list"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, list):
            return 0.0
        length = len(value)
        return 1.0 if length >= 3 else 0.6 if length >= 1 else 0.2
