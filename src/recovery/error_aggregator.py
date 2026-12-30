"""
Error Aggregator for SEO/GEO Framework.
Aggregates, analyzes, and tracks error patterns over time.
"""
import json
import logging
from datetime import datetime, timedelta, timezone
from collections import defaultdict, Counter
from typing import List, Dict, Optional
from pathlib import Path

logger = logging.getLogger(__name__)


def _parse_utc(ts: str) -> datetime:
    """Parse an ISO-8601 timestamp string and normalize it to UTC-aware."""
    dt = datetime.fromisoformat(ts.replace('Z', '+00:00'))
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class ErrorAggregator:
    """Aggregates and analyzes errors for pattern detection."""
    
    def __init__(self, time_window_minutes: int = 60):
        self.time_window_minutes = time_window_minutes
        self._errors: List[Dict] = []
        self._error_counts: Dict[str, int] = defaultdict(int)
        self._source_counts: Dict[str, int] = defaultdict(int)
        self._last_cleanup = datetime.now(timezone.utc)
        self._storage_path = Path("./error_aggregator")
        self._storage_path.mkdir(parents=True, exist_ok=True)
        self._load_history()
    
    def _load_history(self) -> None:
        """Load error history from disk."""
        history_file = self._storage_path / "error_history.json"
        if history_file.exists():
            try:
                with open(history_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self._errors = data.get("errors", [])
                    self._cleanup_old_entries()
            except (json.JSONDecodeError, IOError) as e:
                logger.warning(f"Failed to load error history: {e}")
                self._errors = []
    
    def _save_history(self) -> None:
        """Save error history to disk."""
        history_file = self._storage_path / "error_history.json"
        try:
            with open(history_file, 'w', encoding='utf-8') as f:
                json.dump({"errors": self._errors, "last_updated": datetime.now(timezone.utc).isoformat()}, 
                         f, indent=2, default=str)
        except IOError as e:
            logger.error(f"Failed to save error history: {e}")
    
    def _cleanup_old_entries(self) -> None:
        """Remove entries older than 7 days to prevent memory bloat."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=7)
        self._errors = [
            e for e in self._errors 
            if _parse_utc(e["timestamp"]) > cutoff
        ]
        self._last_cleanup = datetime.now(timezone.utc)
    
    def record_error(self, error: Exception, source: str = "unknown") -> None:
        """
        Record an error occurrence.
        
        Args:
            error: The exception that occurred
            source: Identifier for the error source (module/service)
        """
        now = datetime.now(timezone.utc)
        
        error_entry = {
            "timestamp": now.isoformat(),
            "error_type": type(error).__name__,
            "error_message": str(error)[:500],
            "source": source,
            "error_code": getattr(error, 'code', None) or type(error).__name__
        }
        
        self._errors.append(error_entry)
        self._error_counts[error_entry["error_code"]] += 1
        self._source_counts[source] += 1
        
        if (now - self._last_cleanup).total_seconds() > 3600:
            self._cleanup_old_entries()
            self._save_history()
        
        logger.debug(f"Recorded error from {source}: {error_entry['error_type']}")
    
    def get_error_stats(self, time_window_minutes: int = None) -> dict:
        """
        Get aggregated error statistics.
        
        Args:
            time_window_minutes: Time window for aggregation (default: instance default)
            
        Returns:
            dict: Error statistics including counts by type and source
        """
        window = time_window_minutes or self.time_window_minutes
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=window)
        
        recent_errors = [
            e for e in self._errors
            if _parse_utc(e["timestamp"]) > cutoff
        ]
        
        type_counts = Counter(e["error_type"] for e in recent_errors)
        source_counts = Counter(e["source"] for e in recent_errors)
        code_counts = Counter(e["error_code"] for e in recent_errors)
        
        hourly_distribution = defaultdict(int)
        for e in recent_errors:
            hour_key = _parse_utc(e["timestamp"]).strftime("%Y-%m-%d %H:00")
            hourly_distribution[hour_key] += 1
        
        return {
            "total_errors": len(recent_errors),
            "unique_error_types": len(type_counts),
            "unique_sources": len(source_counts),
            "time_window_minutes": window,
            "by_type": dict(type_counts),
            "by_source": dict(source_counts),
            "by_error_code": dict(code_counts),
            "hourly_distribution": dict(sorted(hourly_distribution.items())),
            "peak_hour_count": max(hourly_distribution.values()) if hourly_distribution else 0,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
    
    def get_top_errors(self, limit: int = 10) -> List[Dict]:
        """
        Get the most frequent errors.
        
        Args:
            limit: Maximum number of error types to return
            
        Returns:
            List[Dict]: Top errors with count and percentage
        """
        window_cutoff = datetime.now(timezone.utc) - timedelta(minutes=self.time_window_minutes)
        
        recent_errors = [
            e for e in self._errors
            if _parse_utc(e["timestamp"]) > window_cutoff
        ]
        
        if not recent_errors:
            return []
        
        code_counts = Counter(e["error_code"] for e in recent_errors)
        total = len(recent_errors)
        
        top_errors = []
        for code, count in code_counts.most_common(limit):
            examples = [
                {"message": e["error_message"], "source": e["source"], "timestamp": e["timestamp"]}
                for e in recent_errors if e["error_code"] == code
            ][:3]
            
            top_errors.append({
                "error_code": code,
                "count": count,
                "percentage": round((count / total) * 100, 2),
                "trend": "increasing" if self._is_trending_up(code) else "stable",
                "examples": examples
            })
        
        return top_errors
    
    def _is_trending_up(self, error_code: str, hours: int = 6) -> bool:
        """Check if error frequency is trending upward."""
        now = datetime.now(timezone.utc)
        recent = now - timedelta(hours=hours//2)
        older = now - timedelta(hours=hours)
        
        recent_count = sum(
            1 for e in self._errors 
            if e["error_code"] == error_code and 
            _parse_utc(e["timestamp"]) > recent
        )
        
        older_count = sum(
            1 for e in self._errors 
            if e["error_code"] == error_code and 
            older < _parse_utc(e["timestamp"]) <= recent
        )
        
        return recent_count > older_count * 1.5 if older_count > 0 else recent_count > 5
    
    def get_error_trend(self, error_code: str, hours: int = 24) -> List[Dict]:
        """
        Get hourly trend for a specific error code.
        
        Args:
            error_code: The error code to track
            hours: Number of hours to analyze
            
        Returns:
            List[Dict]: Hourly error counts
        """
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        
        hourly_counts = defaultdict(int)
        for e in self._errors:
            if e["error_code"] == error_code:
                e_time = _parse_utc(e["timestamp"])
                if e_time > cutoff:
                    hour_key = e_time.strftime("%Y-%m-%d %H:00")
                    hourly_counts[hour_key] += 1
        
        sorted_hours = sorted(hourly_counts.items())
        return [{"hour": hour, "count": count} for hour, count in sorted_hours]
