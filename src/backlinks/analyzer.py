"""Backlink Analyzer for SEO/GEO Framework.

Provides backlink data structures and analysis capabilities.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Optional
from enum import Enum
from urllib.parse import urlparse
from collections import Counter


def _utc_now() -> datetime:
    """Return a timezone-aware UTC datetime for dataclass defaults."""
    return datetime.now(timezone.utc)


class LinkType(Enum):
    """Types of backlinks based on rel attribute."""
    DOFOLLOW = "dofollow"
    NOFOLLOW = "nofollow"
    SPONSORED = "sponsored"
    UGC = "ugc"


@dataclass
class Backlink:
    """Represents a single backlink with metadata."""
    source_url: str
    target_url: str
    anchor_text: str
    link_type: LinkType = LinkType.DOFOLLOW
    domain_authority: Optional[float] = None
    page_authority: Optional[float] = None
    first_seen: datetime = field(default_factory=_utc_now)
    last_checked: datetime = field(default_factory=_utc_now)
    is_active: bool = True


class BacklinkAnalyzer:
    """Analyzes backlink profiles and provides insights."""
    
    def __init__(self):
        self._backlinks: List[Backlink] = []
    
    def add_backlink(self, backlink: Backlink) -> None:
        """Add a backlink to the analyzer."""
        self._backlinks.append(backlink)
    
    def get_backlinks(self, target_url: str = None) -> List[Backlink]:
        """Get all backlinks or filter by target URL."""
        if target_url:
            return [b for b in self._backlinks if b.target_url == target_url]
        return self._backlinks.copy()
    
    def analyze_anchor_text(self, backlinks: List[Backlink]) -> Dict[str, int]:
        """Analyze frequency distribution of anchor text."""
        anchors = [b.anchor_text.lower() for b in backlinks if b.anchor_text]
        return dict(Counter(anchors))
    
    @staticmethod
    def _safe_netloc(value: object) -> str:
        """Extract netloc safely, rejecting non-strings, control chars, malformed IPv6, and invalid ports."""
        if not isinstance(value, str):
            return ""
        cleaned = value.strip()
        if not cleaned or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
            return ""
        try:
            parsed = urlparse(cleaned)
            _ = parsed.port
            return parsed.netloc
        except ValueError:
            return ""

    def get_linking_domains(self) -> Dict[str, int]:
        """Get count of backlinks per domain."""
        domains = [d for b in self._backlinks if (d := self._safe_netloc(b.source_url))]
        return dict(Counter(domains))
    
    def get_dofollow_ratio(self) -> float:
        """Calculate the ratio of dofollow links."""
        if not self._backlinks:
            return 0.0
        dofollow = len([b for b in self._backlinks if b.link_type == LinkType.DOFOLLOW])
        return dofollow / len(self._backlinks)
    
    def get_link_velocity(self, days: int = 30) -> Dict[str, int]:
        """Calculate link acquisition velocity over time."""
        from collections import defaultdict
        velocity = defaultdict(int)
        
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        
        for backlink in self._backlinks:
            seen_at = (
                backlink.first_seen.astimezone(timezone.utc)
                if backlink.first_seen.tzinfo is not None
                else backlink.first_seen.replace(tzinfo=timezone.utc)
            )
            if seen_at >= cutoff:
                date_key = seen_at.strftime("%Y-%m-%d")
                velocity[date_key] += 1
        
        return dict(velocity)
