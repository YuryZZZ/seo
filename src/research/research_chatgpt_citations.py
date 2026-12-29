from __future__ import annotations
from typing import Any, Dict
from .base import BaseResearcher, ResearchResult

class ChatGPTCitationsResearcher(BaseResearcher):
    topic = "chatgpt_citations"

    def run(self, row: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        # Deterministic, offline-safe placeholder signals for now.
        result = ResearchResult(
            topic=self.topic,
            status="ok",
            signals={
                "has_citable_blocks": bool(row.get("citable_blocks") or row.get("snippet_bait_block")),
                "citation_ready_score": 0.0,
            },
            recommendations=[
                "Add 2-4 citable blocks (definitions, tables, step lists) near top sections.",
                "Ensure each claim has a source URL in notes for later enrichment."
            ],
            sources=[]
        )
        return {f"research_{self.topic}": result.to_dict()}
