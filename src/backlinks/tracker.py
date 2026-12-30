"""Backlink Tracker for SEO/GEO Framework.

Tracks changes, detects lost backlinks, and maintains history.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Optional, Callable
from .analyzer import Backlink, LinkType


class BacklinkTracker:
    """Tracks backlink changes and maintains historical data."""
    
    def __init__(self):
        self._history: Dict[str, List[dict]] = {}
        self._backlinks: List[Backlink] = []
    
    def track_change(self, backlink: Backlink, change_type: str) -> None:
        """Record a change to a backlink."""
        key = f"{backlink.source_url}|{backlink.target_url}"
        if key not in self._history:
            self._history[key] = []
        self._history[key].append({
            'type': change_type,
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'backlink': backlink
        })
    
    def get_history(self, source_url: str = None) -> List[dict]:
        """Get change history for a source URL or all changes."""
        if source_url:
            return [h for k, history in self._history.items() if source_url in k for h in history]
        return [h for history in self._history.values() for h in history]
    
    def detect_lost_backlinks(self, check_func: Callable[[str], bool]) -> List[Backlink]:
        """Detect and mark backlinks that are no longer active."""
        lost = []
        for backlink in self._backlinks:
            if not check_func(backlink.source_url):
                backlink.is_active = False
                self.track_change(backlink, "lost")
                lost.append(backlink)
        return lost
    
    def detect_new_backlinks(self, current_backlinks: List[Backlink]) -> List[Backlink]:
        """Identify new backlinks by comparing with tracked list."""
        existing_keys = {
            f"{b.source_url}|{b.target_url}" for b in self._backlinks
        }
        new_backlinks = []
        
        for backlink in current_backlinks:
            key = f"{backlink.source_url}|{backlink.target_url}"
            if key not in existing_keys:
                self._backlinks.append(backlink)
                self.track_change(backlink, "new")
                new_backlinks.append(backlink)
        
        return new_backlinks
    
    def get_lost_backlinks(self, since_days: int = 30) -> List[Backlink]:
        """Get backlinks lost within the specified time period."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=since_days)
        
        lost = []
        for key, history in self._history.items():
            for event in history:
                if event['type'] == 'lost':
                    event_time = datetime.fromisoformat(event['timestamp'].replace('Z', '+00:00'))
                    if event_time.tzinfo is None:
                        event_time = event_time.replace(tzinfo=timezone.utc)
                    else:
                        event_time = event_time.astimezone(timezone.utc)
                    if event_time >= cutoff:
                        lost.append(event['backlink'])
        
        return lost
    
    def get_active_backlinks(self) -> List[Backlink]:
        """Get all currently active backlinks."""
        return [b for b in self._backlinks if b.is_active]
