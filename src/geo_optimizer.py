"""Compatibility GEO optimizer module for older tests."""

from __future__ import annotations

from typing import Dict


class GEOOptimizer:
    def optimize_for_geo(self, content: str, location: str) -> Dict[str, object]:
        return {
            "optimized_content": f"{content} Targeted for {location}.",
            "location": location,
            "geo_signals": [location],
        }
