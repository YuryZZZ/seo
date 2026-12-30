"""
Prometheus-style metrics collection for SEO/GEO Framework.
Thread-safe implementation with counters, gauges, and histograms.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
from datetime import datetime, timezone
import threading
import time


def _utc_now() -> datetime:
    """Return a timezone-aware UTC datetime for dataclass defaults."""
    return datetime.now(timezone.utc)


@dataclass
class MetricValue:
    """Represents a single metric observation with timestamp and labels."""
    value: float
    timestamp: datetime = field(default_factory=_utc_now)
    labels: Dict[str, str] = field(default_factory=dict)


class MetricsCollector:
    """
    Thread-safe Prometheus-style metrics collector.
    
    Supports:
    - Counters: Monotonically increasing values
    - Gauges: Values that can go up or down
    - Histograms: Distribution of values with buckets
    """
    
    def __init__(self, namespace: str = "seo_framework"):
        self._namespace = namespace
        self._counters: Dict[str, float] = {}
        self._gauge_values: Dict[str, float] = {}
        self._gauge_labels: Dict[str, Dict[str, str]] = {}
        self._histograms: Dict[str, List[float]] = {}
        self._histogram_buckets: Dict[str, List[float]] = {}
        self._histogram_counts: Dict[str, Dict[str, int]] = {}
        self._histogram_sums: Dict[str, float] = {}
        self._lock = threading.Lock()
        self._start_time: float = time.time()
    
    def _format_labels(self, labels: Optional[Dict[str, str]]) -> str:
        """Format labels for Prometheus output."""
        if not labels:
            return ""
        sorted_labels = sorted(labels.items())
        return "{" + ", ".join(f'{k}="{v}"' for k, v in sorted_labels) + "}"
    
    def _make_key(self, name: str, labels: Optional[Dict[str, str]]) -> str:
        """Create a unique key for a metric with labels."""
        if not labels:
            return name
        sorted_labels = sorted(labels.items())
        label_str = ",".join(f"{k}={v}" for k, v in sorted_labels)
        return f"{name}|{label_str}"
    
    def increment_counter(self, name: str, labels: Optional[Dict[str, str]] = None, value: int = 1) -> None:
        """
        Increment counter metric.
        
        Args:
            name: Metric name
            labels: Optional labels for the metric
            value: Value to increment by (default: 1)
        """
        if value < 0:
            raise ValueError("Counter can only be incremented by positive values")
        
        key = self._make_key(name, labels)
        with self._lock:
            if key not in self._counters:
                self._counters[key] = 0.0
            self._counters[key] += value
    
    def set_gauge(self, name: str, value: float, labels: Optional[Dict[str, str]] = None) -> None:
        """
        Set gauge metric to a specific value.
        
        Args:
            name: Metric name
            value: Value to set
            labels: Optional labels for the metric
        """
        key = self._make_key(name, labels)
        with self._lock:
            self._gauge_values[key] = float(value)
            if labels:
                self._gauge_labels[key] = labels.copy()
    
    def observe_histogram(self, name: str, value: float, labels: Optional[Dict[str, str]] = None) -> None:
        """
        Record histogram observation.
        
        Args:
            name: Metric name
            value: Observed value
            labels: Optional labels for the metric
        """
        # Default Prometheus buckets
        default_buckets = [0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10]
        
        key = self._make_key(name, labels)
        with self._lock:
            if key not in self._histograms:
                self._histograms[key] = []
                self._histogram_buckets[key] = default_buckets
                self._histogram_counts[key] = {f"le={b}": 0 for b in default_buckets}
                self._histogram_counts[key]["le=+Inf"] = 0
                self._histogram_sums[key] = 0.0
            
            self._histograms[key].append(value)
            self._histogram_sums[key] += value
            
            # Update bucket counts
            for bucket in self._histogram_buckets[key]:
                if value <= bucket:
                    self._histogram_counts[key][f"le={bucket}"] += 1
            self._histogram_counts[key]["le=+Inf"] += 1
    
    def get_metrics(self) -> str:
        """
        Return Prometheus format metrics.
        
        Returns:
            String containing all metrics in Prometheus text format
        """
        lines = []
        
        with self._lock:
            # Add process metrics
            lines.append(f"# HELP {self._namespace}_process_uptime_seconds Total time in seconds")
            lines.append(f"# TYPE {self._namespace}_process_uptime_seconds gauge")
            uptime = time.time() - self._start_time
            lines.append(f"{self._namespace}_process_uptime_seconds {uptime:.6f}")
            lines.append("")
            
            # Export counters
            for key, value in self._counters.items():
                name, label_str = self._parse_key(key)
                metric_name = f"{self._namespace}_{name}_total"
                lines.append(f"# HELP {metric_name} Counter for {name}")
                lines.append(f"# TYPE {metric_name} counter")
                lines.append(f"{metric_name}{label_str} {value}")
                lines.append("")
            
            # Export gauges
            for key, value in self._gauge_values.items():
                name, label_str = self._parse_key(key)
                metric_name = f"{self._namespace}_{name}"
                lines.append(f"# HELP {metric_name} Gauge for {name}")
                lines.append(f"# TYPE {metric_name} gauge")
                lines.append(f"{metric_name}{label_str} {value}")
                lines.append("")
            
            # Export histograms
            for key, observations in self._histograms.items():
                name, label_str = self._parse_key(key)
                base_name = f"{self._namespace}_{name}"
                
                lines.append(f"# HELP {base_name} Histogram for {name}")
                lines.append(f"# TYPE {base_name} histogram")
                
                count = len(observations)
                sum_val = self._histogram_sums[key]
                
                for bucket in self._histogram_buckets[key]:
                    bucket_count = self._histogram_counts[key][f"le={bucket}"]
                    bucket_labels = self._add_label(label_str, "le", str(bucket))
                    lines.append(f'{base_name}_bucket{bucket_labels} {bucket_count}')
                
                inf_labels = self._add_label(label_str, "le", "+Inf")
                lines.append(f'{base_name}_bucket{inf_labels} {count}')
                lines.append(f'{base_name}_sum{label_str} {sum_val}')
                lines.append(f'{base_name}_count{label_str} {count}')
                lines.append("")
        
        return "\n".join(lines)
    
    def _parse_key(self, key: str) -> tuple:
        """Parse a metric key into name and label string."""
        if "|" not in key:
            return key, ""
        
        parts = key.split("|", 1)
        name = parts[0]
        label_pairs = parts[1].split(",") if parts[1] else []
        labels = {}
        for pair in label_pairs:
            if "=" in pair:
                k, v = pair.split("=", 1)
                labels[k] = v
        
        label_str = self._format_labels(labels)
        return name, label_str
    
    def _add_label(self, existing_labels: str, key: str, value: str) -> str:
        """Add a label to existing label string."""
        if not existing_labels:
            return f'{{{key}="{value}"}}'
        
        # Insert before closing brace
        inner = existing_labels[1:-1]
        return f'{{{inner}, {key}="{value}"}}'
    
    def get_counter_value(self, name: str, labels: Optional[Dict[str, str]] = None) -> float:
        """Get current counter value."""
        key = self._make_key(name, labels)
        with self._lock:
            return self._counters.get(key, 0.0)
    
    def get_gauge_value(self, name: str, labels: Optional[Dict[str, str]] = None) -> Optional[float]:
        """Get current gauge value."""
        key = self._make_key(name, labels)
        with self._lock:
            return self._gauge_values.get(key)
    
    def reset(self) -> None:
        """Reset all metrics."""
        with self._lock:
            self._counters.clear()
            self._gauge_values.clear()
            self._gauge_labels.clear()
            self._histograms.clear()
            self._histogram_buckets.clear()
            self._histogram_counts.clear()
            self._histogram_sums.clear()
            self._start_time = time.time()
