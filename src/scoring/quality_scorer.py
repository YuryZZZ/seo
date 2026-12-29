from __future__ import annotations
from typing import Any, Dict

class QualityScorer:
    @staticmethod
    def score(row: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        content = (row.get("post_content") or "").strip()
        title = (row.get("seo_title") or row.get("post_title") or "").strip()
        word_count = len(content.split()) if content else 0

        score = 0.0
        score += 0.3 if title else 0.0
        score += 0.4 if word_count >= 600 else (0.2 if word_count >= 300 else 0.0)
        score += 0.3 if row.get("meta_description") else 0.0

        return {
            "quality_score": {
                "score": round(score, 3),
                "signals": {
                    "has_title": bool(title),
                    "word_count": word_count,
                    "has_meta_description": bool(row.get("meta_description")),
                },
            }
        }
