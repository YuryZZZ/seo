"""Metrics Collector for SEO/GEO Framework.
Thread-safe metrics collection with history and aggregation.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Any, Optional
from collections import deque
import threading


def _utc_now() -> datetime:
    """Return a timezone-aware UTC datetime for dataclass defaults."""
    return datetime.now(timezone.utc)


@dataclass
class Metric:
    """Represents a single metric data point."""
    name: str
    value: float
    timestamp: datetime = field(default_factory=_utc_now)
    tags: Dict[str, str] = field(default_factory=dict)


class MetricsCollector:
    """Thread-safe metrics collector with history and aggregation support."""
    
    def __init__(self, max_history: int = 1000):
        """Initialize the metrics collector.
        
        Args:
            max_history: Maximum number of metric points to keep per metric name.
        """
        self._metrics: Dict[str, deque] = {}
        self._lock = threading.Lock()
        self._max_history = max_history
    
    def record(self, name: str, value: float, tags: Dict[str, str] = None) -> None:
        """Record a new metric value.
        
        Args:
            name: Metric name.
            value: Metric value.
            tags: Optional tags for the metric.
        """
        metric = Metric(name=name, value=value, tags=tags or {})
        with self._lock:
            if name not in self._metrics:
                self._metrics[name] = deque(maxlen=self._max_history)
            self._metrics[name].append(metric)
    
    def get_metrics(self, name: str = None) -> List[Metric]:
        """Get metrics by name or all metrics.
        
        Args:
            name: Optional metric name to filter by.
            
        Returns:
            List of Metric objects.
        """
        with self._lock:
            if name:
                return list(self._metrics.get(name, []))
            return [m for dq in self._metrics.values() for m in dq]
    
    def get_latest(self, name: str) -> Optional[Metric]:
        """Get the latest metric value for a given name.
        
        Args:
            name: Metric name.
            
        Returns:
            Latest Metric or None if not found.
        """
        with self._lock:
            if name in self._metrics and self._metrics[name]:
                return self._metrics[name][-1]
            return None
    
    def get_aggregate(self, name: str) -> Dict[str, float]:
        """Get aggregate statistics for a metric.
        
        Args:
            name: Metric name.
            
        Returns:
            Dictionary with count, min, max, avg, latest values.
        """
        with self._lock:
            metrics = list(self._metrics.get(name, []))
            if not metrics:
                return {}
            values = [m.value for m in metrics]
            return {
                'count': len(values),
                'min': min(values),
                'max': max(values),
                'avg': sum(values) / len(values),
                'latest': values[-1]
            }
    
    def clear(self, name: str = None) -> None:
        """Clear metrics by name or all metrics.
        
        Args:
            name: Optional metric name to clear. If None, clears all.
        """
        with self._lock:
            if name:
                self._metrics.pop(name, None)
            else:
                self._metrics.clear()
    
    def get_metric_names(self) -> List[str]:
        """Get all metric names.
        
        Returns:
            List of metric names.
        """
        with self._lock:
            return list(self._metrics.keys())
