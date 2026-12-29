from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Dict

@dataclass
class ResearchResult:
    topic: str
    status: str
    signals: Dict[str, Any]
    recommendations: list[str]
    sources: list[dict]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "topic": self.topic,
            "status": self.status,
            "signals": self.signals,
            "recommendations": self.recommendations,
            "sources": self.sources,
        }

class BaseResearcher:
    topic: str = "unknown"

    def run(self, row: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError
