"""
SERP Snapshot Automator (C1)
Captures search engine results page data including positions, featured snippets, and PAA.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
from datetime import datetime
import re

from ..base_automator import BaseAutomator


@dataclass
class SERPResult:
    """Represents a single SERP result."""
    position: int
    url: str
    title: str
    snippet: str
    domain: str = ""
    is_featured_snippet: bool = False
    
    def __post_init__(self):
        if not self.domain and self.url:
            try:
                from urllib.parse import urlparse
                self.domain = urlparse(self.url).netloc
            except:
                self.domain = ""


@dataclass
class SERPSnapshot:
    """Complete snapshot of SERP for a keyword."""
    keyword: str
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())
    results: List[SERPResult] = field(default_factory=list)
    featured_snippet: Optional[Dict[str, Any]] = None
    people_also_ask: List[Dict[str, str]] = field(default_factory=list)
    related_searches: List[str] = field(default_factory=list)
    total_results: Optional[str] = None
    search_time: Optional[float] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "keyword": self.keyword,
            "timestamp": self.timestamp,
            "results": [
                {
                    "position": r.position,
                    "url": r.url,
                    "title": r.title,
                    "snippet": r.snippet,
                    "domain": r.domain,
                    "is_featured_snippet": r.is_featured_snippet
                }
                for r in self.results
            ],
            "featured_snippet": self.featured_snippet,
            "people_also_ask": self.people_also_ask,
            "related_searches": self.related_searches,
            "total_results": self.total_results,
            "search_time": self.search_time
        }


class SERPSnapshotAutomator(BaseAutomator):
    """
    Automator C1: Captures SERP snapshot data.
    
    Maps to field: serp_snapshot_raw
    """
    
    def run(self, keyword: str, serp_data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Process SERP data and return structured snapshot.
        
        Args:
            keyword: The search keyword
            serp_data: Raw SERP data (optional, can be fetched internally)
            
        Returns:
            Dictionary with positions, featured_snippet, paa data
        """
        self.log_start("C1", f"SERP Snapshot for: {keyword}")
        
        try:
            if serp_data is None:
                serp_data = self._fetch_serp_data(keyword)
            
            snapshot = self._parse_serp_data(keyword, serp_data)
            
            result = {
                "positions": [r.to_dict() for r in snapshot.results],
                "featured_snippet": snapshot.featured_snippet,
                "paa": snapshot.people_also_ask,
                "related_searches": snapshot.related_searches,
                "total_results": snapshot.total_results,
                "snapshot_json": snapshot.to_dict(),
                "success": True,
                "timestamp": snapshot.timestamp
            }
            
            self.log_complete("C1", f"Captured {len(snapshot.results)} results")
            return result
            
        except Exception as e:
            self.logger.error(f"C1 SERP Snapshot failed: {e}")
            return {
                "positions": [],
                "featured_snippet": None,
                "paa": [],
                "related_searches": [],
                "total_results": None,
                "snapshot_json": {},
                "success": False,
                "error": str(e)
            }
    
    def _fetch_serp_data(self, keyword: str) -> Dict[str, Any]:
        """Fetch SERP data - placeholder for actual implementation."""
        # In production, this would call SERP API
        return {}
    
    def _parse_serp_data(self, keyword: str, data: Dict[str, Any]) -> SERPSnapshot:
        """Parse raw SERP data into structured snapshot."""
        snapshot = SERPSnapshot(keyword=keyword)
        
        # Parse organic results
        if "organic_results" in data:
            for i, result in enumerate(data["organic_results"], 1):
                serp_result = SERPResult(
                    position=i,
                    url=result.get("url", result.get("link", "")),
                    title=result.get("title", ""),
                    snippet=result.get("snippet", result.get("description", "")),
                    is_featured_snippet=result.get("is_featured_snippet", False)
                )
                snapshot.results.append(serp_result)
        
        # Parse featured snippet
        if "featured_snippet" in data:
            snapshot.featured_snippet = {
                "type": data["featured_snippet"].get("type", "paragraph"),
                "title": data["featured_snippet"].get("title", ""),
                "snippet": data["featured_snippet"].get("snippet", ""),
                "url": data["featured_snippet"].get("url", "")
            }
        
        # Parse PAA
        if "people_also_ask" in data:
            for item in data["people_also_ask"]:
                snapshot.people_also_ask.append({
                    "question": item.get("question", ""),
                    "answer": item.get("answer", item.get("snippet", "")),
                    "url": item.get("url", "")
                })
        
        # Parse related searches
        if "related_searches" in data:
            snapshot.related_searches = [
                item.get("query", item) if isinstance(item, dict) else item
                for item in data["related_searches"]
            ]
        
        snapshot.total_results = data.get("total_results")
        snapshot.search_time = data.get("search_time")
        
        return snapshot
