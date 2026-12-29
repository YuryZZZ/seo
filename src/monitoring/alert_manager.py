"""
SEO/GEO Framework - Alert Manager

Manages alerts and notifications based on monitoring thresholds and health checks.
"""

import logging
import threading
import time
from typing import Dict, List, Any, Optional, Callable
from dataclasses import dataclass, field
from enum import Enum
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

logger = logging.getLogger(__name__)


class AlertSeverity(Enum):
    """Alert severity levels."""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class AlertState(Enum):
    """Alert state."""

    ACTIVE = "active"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"
    SUPPRESSED = "suppressed"


@dataclass
class Alert:
    """Alert data structure."""

    id: str
    title: str
    message: str
    severity: AlertSeverity
    source: str
    timestamp: float
    state: AlertState = AlertState.ACTIVE
    acknowledged_by: Optional[str] = None
    acknowledged_at: Optional[float] = None
    resolved_at: Optional[float] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert alert to dictionary."""
        return {
            "id": self.id,
            "title": self.title,
            "message": self.message,
            "severity": self.severity.value,
            "source": self.source,
            "timestamp": self.timestamp,
            "state": self.state.value,
            "acknowledged_by": self.acknowledged_by,
            "acknowledged_at": self.acknowledged_at,
            "resolved_at": self.resolved_at,
            "metadata": self.metadata,
        }


class AlertRule:
    """Rule for triggering alerts based on conditions."""

    def __init__(
        self,
        name: str,
        condition: Callable[[Dict[str, Any]], bool],
        severity: AlertSeverity = AlertSeverity.WARNING,
        cooldown_seconds: int = 300,
    ):
        self.name = name
        self.condition = condition
        self.severity = severity
        self.cooldown_seconds = cooldown_seconds
        self.last_triggered: Optional[float] = None

    def should_trigger(self, data: Dict[str, Any]) -> bool:
        """
        Check if alert should trigger based on condition and cooldown.

        Args:
            data: Data to evaluate condition against

        Returns:
            True if alert should trigger
        """
        if not self.condition(data):
            return False

        # Check cooldown
        if self.last_triggered is not None:
            time_since_last = time.time() - self.last_triggered
            if time_since_last < self.cooldown_seconds:
                return False

        self.last_triggered = time.time()
        return True


class NotificationChannel:
    """Base class for notification channels."""

    def __init__(self, name: str):
        self.name = name

    def send(self, alert: Alert) -> bool:
        """
        Send alert notification.

        Args:
            alert: Alert to send

        Returns:
            True if notification was sent successfully
        """
        raise NotImplementedError("Subclasses must implement send()")


class LogNotificationChannel(NotificationChannel):
    """Notification channel that logs alerts."""

    def __init__(self, name: str = "log"):
        super().__init__(name)
        self.logger = logging.getLogger(__name__)

    def send(self, alert: Alert) -> bool:
        """Log alert to console/file."""
        try:
            log_message = (
                f"[{alert.severity.value.upper()}] {alert.title}: {alert.message}"
            )

            if alert.severity == AlertSeverity.CRITICAL:
                self.logger.critical(log_message)
            elif alert.severity == AlertSeverity.ERROR:
                self.logger.error(log_message)
            elif alert.severity == AlertSeverity.WARNING:
                self.logger.warning(log_message)
            else:
                self.logger.info(log_message)

            return True
        except Exception as e:
            self.logger.error(f"Failed to log alert: {e}")
            return False


class EmailNotificationChannel(NotificationChannel):
    """Notification channel that sends emails."""

    def __init__(
        self,
        name: str = "email",
        smtp_server: str = "localhost",
        smtp_port: int = 587,
        username: Optional[str] = None,
        password: Optional[str] = None,
        from_address: str = "alerts@seogeo.com",
        to_addresses: List[str] = None,
    ):
        super().__init__(name)
        self.smtp_server = smtp_server
        self.smtp_port = smtp_port
        self.username = username
        self.password = password
        self.from_address = from_address
        self.to_addresses = to_addresses or []

    def send(self, alert: Alert) -> bool:
        """Send alert via email."""
        if not self.to_addresses:
            logger.warning("No email recipients configured")
            return False

        try:
            # Create message
            msg = MIMEMultipart()
            msg["From"] = self.from_address
            msg["To"] = ", ".join(self.to_addresses)
            msg["Subject"] = f"[{alert.severity.value.upper()}] {alert.title}"

            # Create HTML body
            html = f"""
            <html>
            <body>
                <h2>SEO/GEO Framework Alert</h2>
                <p><strong>Severity:</strong> {alert.severity.value.upper()}</p>
                <p><strong>Title:</strong> {alert.title}</p>
                <p><strong>Message:</strong> {alert.message}</p>
                <p><strong>Source:</strong> {alert.source}</p>
                <p><strong>Time:</strong> {time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(alert.timestamp))}</p>
                <hr>
                <p><small>This is an automated alert from the SEO/GEO Framework monitoring system.</small></p>
            </body>
            </html>
            """

            msg.attach(MIMEText(html, "html"))

            # Send email
            with smtplib.SMTP(self.smtp_server, self.smtp_port) as server:
                server.starttls()
                if self.username and self.password:
                    server.login(self.username, self.password)
                server.send_message(msg)

            logger.info(f"Alert email sent to {len(self.to_addresses)} recipients")
            return True

        except Exception as e:
            logger.error(f"Failed to send alert email: {e}")
            return False


class AlertManager:
    """Manages alerts, rules, and notifications."""

    def __init__(self):
        self._alerts: Dict[str, Alert] = {}
        self._rules: Dict[str, AlertRule] = {}
        self._channels: Dict[str, NotificationChannel] = {}
        self._lock = threading.RLock()
        self._alert_counter = 0

        # Register default log channel
        self.register_channel(LogNotificationChannel())

    def generate_alert_id(self) -> str:
        """Generate unique alert ID."""
        with self._lock:
            self._alert_counter += 1
            return f"alert_{self._alert_counter}_{int(time.time())}"

    def create_alert(
        self,
        title: str,
        message: str,
        severity: AlertSeverity,
        source: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Alert:
        """
        Create and store a new alert.

        Args:
            title: Alert title
            message: Alert message
            severity: Alert severity
            source: Source of the alert
            metadata: Additional metadata

        Returns:
            Created alert
        """
        alert = Alert(
            id=self.generate_alert_id(),
            title=title,
            message=message,
            severity=severity,
            source=source,
            timestamp=time.time(),
            metadata=metadata or {},
        )

        with self._lock:
            self._alerts[alert.id] = alert

        # Send notifications
        self._notify_channels(alert)

        logger.info(f"Alert created: {alert.title} ({alert.severity.value})")
        return alert

    def _notify_channels(self, alert: Alert):
        """Notify all registered channels about an alert."""
        with self._lock:
            channels = list(self._channels.values())

        for channel in channels:
            try:
                success = channel.send(alert)
                if not success:
                    logger.warning(
                        f"Channel {channel.name} failed to send alert {alert.id}"
                    )
            except Exception as e:
                logger.error(f"Error sending alert via channel {channel.name}: {e}")

    def register_rule(self, rule: AlertRule):
        """Register an alert rule."""
        with self._lock:
            self._rules[rule.name] = rule

    def evaluate_rules(self, data: Dict[str, Any]) -> List[Alert]:
        """
        Evaluate all registered rules against data.

        Args:
            data: Data to evaluate rules against

        Returns:
            List of alerts triggered
        """
        triggered_alerts = []

        with self._lock:
            rules = list(self._rules.values())

        for rule in rules:
            try:
                if rule.should_trigger(data):
                    alert = self.create_alert(
                        title=f"Rule triggered: {rule.name}",
                        message=f"Alert rule '{rule.name}' condition met",
                        severity=rule.severity,
                        source="alert_manager",
                        metadata={"rule_name": rule.name, "data": data},
                    )
                    triggered_alerts.append(alert)
            except Exception as e:
                logger.error(f"Error evaluating rule {rule.name}: {e}")

        return triggered_alerts

    def register_channel(self, channel: NotificationChannel):
        """Register a notification channel."""
        with self._lock:
            self._channels[channel.name] = channel

        logger.info(f"Notification channel registered: {channel.name}")

    def unregister_channel(self, name: str):
        """Unregister a notification channel."""
        with self._lock:
            if name in self._channels:
                del self._channels[name]
                logger.info(f"Notification channel unregistered: {name}")

    def get_active_alerts(
        self, severity: Optional[AlertSeverity] = None
    ) -> List[Alert]:
        """Get all active alerts, optionally filtered by severity."""
        with self._lock:
            alerts = list(self._alerts.values())

        active_alerts = [a for a in alerts if a.state == AlertState.ACTIVE]

        if severity:
            active_alerts = [a for a in active_alerts if a.severity == severity]

        return sorted(active_alerts, key=lambda a: a.timestamp, reverse=True)

    def acknowledge_alert(self, alert_id: str, acknowledged_by: str) -> bool:
        """Acknowledge an alert."""
        with self._lock:
            if alert_id not in self._alerts:
                return False

            alert = self._alerts[alert_id]
            alert.state = AlertState.ACKNOWLEDGED
            alert.acknowledged_by = acknowledged_by
            alert.acknowledged_at = time.time()

            logger.info(f"Alert {alert_id} acknowledged by {acknowledged_by}")
            return True

    def resolve_alert(self, alert_id: str) -> bool:
        """Resolve an alert."""
        with self._lock:
            if alert_id not in self._alerts:
                return False

            alert = self._alerts[alert_id]
            alert.state = AlertState.RESOLVED
            alert.resolved_at = time.time()

            logger.info(f"Alert {alert_id} resolved")
            return True

    def get_alert_stats(self) -> Dict[str, Any]:
        """Get alert statistics."""
        with self._lock:
            alerts = list(self._alerts.values())

        stats = {
            "total_alerts": len(alerts),
            "active_alerts": len([a for a in alerts if a.state == AlertState.ACTIVE]),
            "acknowledged_alerts": len(
                [a for a in alerts if a.state == AlertState.ACKNOWLEDGED]
            ),
            "resolved_alerts": len(
                [a for a in alerts if a.state == AlertState.RESOLVED]
            ),
            "by_severity": {},
            "by_source": {},
        }

        # Count by severity
        for severity in AlertSeverity:
            count = len([a for a in alerts if a.severity == severity])
            stats["by_severity"][severity.value] = count

        # Count by source
        sources = set(a.source for a in alerts)
        for source in sources:
            count = len([a for a in alerts if a.source == source])
            stats["by_source"][source] = count

        return stats

    def cleanup_old_alerts(self, days: int = 30):
        """Remove alerts older than specified days."""
        cutoff_time = time.time() - (days * 24 * 3600)

        with self._lock:
            to_remove = []
            for alert_id, alert in self._alerts.items():
                if alert.timestamp < cutoff_time and alert.state == AlertState.RESOLVED:
                    to_remove.append(alert_id)

            for alert_id in to_remove:
                del self._alerts[alert_id]

            if to_remove:
                logger.info(f"Cleaned up {len(to_remove)} old alerts")


# Global alert manager instance
alert_manager = AlertManager()
