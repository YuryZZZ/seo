"""Real-time Monitor for SEO/GEO Framework.
Provides event-driven monitoring with alerts and subscriber support.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Callable, Any, Optional
import asyncio
import threading
import uuid

from .metrics_collector import MetricsCollector


def _utc_now() -> datetime:
    """Return a timezone-aware UTC datetime for dataclass defaults."""
    return datetime.now(timezone.utc)


@dataclass
class Alert:
    """Represents a monitoring alert."""
    alert_id: str
    alert_type: str
    severity: str  # info, warning, critical
    message: str
    timestamp: datetime = field(default_factory=_utc_now)
    metadata: Dict[str, Any] = field(default_factory=dict)


class RealTimeMonitor:
    """Real-time monitoring with event emission and alert management."""
    
    def __init__(self, metrics_collector: MetricsCollector = None):
        """Initialize the real-time monitor.
        
        Args:
            metrics_collector: Optional MetricsCollector instance.
        """
        self.metrics = metrics_collector or MetricsCollector()
        self._subscribers: List[Callable] = []
        self._alerts: List[Alert] = []
        self._running = False
        self._thread: threading.Thread = None
        self._lock = threading.Lock()
    
    def subscribe(self, callback: Callable) -> None:
        """Subscribe to monitor events.
        
        Args:
            callback: Function to call on events.
        """
        with self._lock:
            self._subscribers.append(callback)
    
    def unsubscribe(self, callback: Callable) -> None:
        """Unsubscribe from monitor events.
        
        Args:
            callback: Function to unsubscribe.
        """
        with self._lock:
            if callback in self._subscribers:
                self._subscribers.remove(callback)
    
    def emit(self, event_type: str, data: Dict) -> None:
        """Emit an event to all subscribers.
        
        Args:
            event_type: Type of event.
            data: Event data dictionary.
        """
        event = {
            'type': event_type,
            'data': data,
            'timestamp': datetime.now(timezone.utc).isoformat()
        }
        with self._lock:
            subscribers = list(self._subscribers)
        for callback in subscribers:
            try:
                callback(event)
            except Exception:
                pass
    
    def create_alert(self, alert_type: str, severity: str, message: str, metadata: Dict = None) -> Alert:
        """Create and emit a new alert.
        
        Args:
            alert_type: Type of alert.
            severity: Alert severity (info, warning, critical).
            message: Alert message.
            metadata: Optional metadata dictionary.
            
        Returns:
            The created Alert object.
        """
        alert = Alert(
            alert_id=f"{alert_type}_{uuid.uuid4().hex[:8]}",
            alert_type=alert_type,
            severity=severity,
            message=message,
            metadata=metadata or {}
        )
        with self._lock:
            self._alerts.append(alert)
        self.emit('alert', vars(alert))
        return alert
    
    def get_alerts(self, severity: str = None, limit: int = 100) -> List[Alert]:
        """Get alerts, optionally filtered by severity.
        
        Args:
            severity: Optional severity filter.
            limit: Maximum number of alerts to return.
            
        Returns:
            List of Alert objects.
        """
        with self._lock:
            alerts = list(self._alerts)
        if severity:
            alerts = [a for a in alerts if a.severity == severity]
        return alerts[-limit:]
    
    def clear_alerts(self, severity: str = None) -> int:
        """Clear alerts, optionally filtered by severity.
        
        Args:
            severity: Optional severity filter.
            
        Returns:
            Number of alerts cleared.
        """
        with self._lock:
            if severity:
                count = len([a for a in self._alerts if a.severity == severity])
                self._alerts = [a for a in self._alerts if a.severity != severity]
            else:
                count = len(self._alerts)
                self._alerts.clear()
        return count
    
    def record_metric(self, name: str, value: float, tags: Dict[str, str] = None) -> None:
        """Record a metric and emit an event.
        
        Args:
            name: Metric name.
            value: Metric value.
            tags: Optional tags.
        """
        self.metrics.record(name, value, tags)
        self.emit('metric', {'name': name, 'value': value, 'tags': tags or {}})
    
    def start(self) -> None:
        """Start the monitor."""
        self._running = True
        self.emit('status', {'status': 'started'})
    
    def stop(self) -> None:
        """Stop the monitor."""
        self._running = False
        self.emit('status', {'status': 'stopped'})
    
    def is_running(self) -> bool:
        """Check if monitor is running.
        
        Returns:
            True if running, False otherwise.
        """
        return self._running
