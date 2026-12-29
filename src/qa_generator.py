"""Compatibility QA generator module for older tests."""

from __future__ import annotations

from typing import List, Dict


class QAGenerator:
    def generate_qa_pairs(self, content: str, count: int = 5) -> List[Dict[str, str]]:
        base = (content or "").strip() or "SEO content"
        return [
            {"question": f"What is the key point {idx + 1}?", "answer": f"{base[:80]} answer {idx + 1}."}
            for idx in range(max(0, count))
        ]
