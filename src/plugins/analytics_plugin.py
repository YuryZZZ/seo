"""Analytics Plugin Interface for SEO/GEO Framework.
Provides abstract base class for creating custom analytics plugins.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
from datetime import datetime, timezone


def _utc_now() -> datetime:
    """Return a timezone-aware UTC datetime for dataclass defaults."""
    return datetime.now(timezone.utc)


@dataclass
class AnalyticsEvent:
    """Represents an analytics event.
    
    Attributes:
        name: The event name
        properties: Event properties/metadata
        timestamp: When the event occurred
        user_id: Optional user identifier
        session_id: Optional session identifier
    """
    name: str
    properties: Dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=_utc_now)
    user_id: Optional[str] = None
    session_id: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert event to dictionary."""
        return {
            "name": self.name,
            "properties": self.properties,
            "timestamp": self.timestamp.isoformat(),
            "user_id": self.user_id,
            "session_id": self.session_id
        }


class AnalyticsPlugin(ABC):
    """Abstract base class for analytics plugins.
    
    Analytics plugins allow integrating various analytics services
    into the SEO/GEO framework for tracking and reporting.
    """
    
    @abstractmethod
    def track_event(self, event_name: str, properties: Optional[Dict[str, Any]] = None) -> None:
        """Track an analytics event.
        
        Args:
            event_name: Name of the event to track
            properties: Optional event properties
        """
        pass
    
    @abstractmethod
    def get_dashboard_url(self) -> str:
        """Get the URL to the analytics dashboard.
        
        Returns:
            URL string to access the analytics dashboard
        """
        pass
    
    @abstractmethod
    def get_metrics(self, metric_names: List[str]) -> Dict[str, Any]:
        """Retrieve metrics by name.
        
        Args:
            metric_names: List of metric names to retrieve
            
        Returns:
            Dictionary mapping metric names to their values
        """
        pass
    
    def flush(self) -> None:
        """Flush any buffered events.
        
        Override this method if your plugin buffers events
        before sending to the analytics service.
        """
        pass
    
    def track_page_view(self, url: str, title: Optional[str] = None) -> None:
        """Track a page view event.
        
        Args:
            url: The page URL
            title: Optional page title
        """
        properties = {"url": url}
        if title:
            properties["title"] = title
        self.track_event("page_view", properties)
    
    def track_error(self, error_type: str, message: str, stack: Optional[str] = None) -> None:
        """Track an error event.
        
        Args:
            error_type: Type of error
            message: Error message
            stack: Optional stack trace
        """
        properties = {
            "error_type": error_type,
            "message": message
        }
        if stack:
            properties["stack"] = stack
        self.track_event("error", properties)
    
    def set_user_property(self, name: str, value: Any) -> None:
        """Set a user property.
        
        Override this method to support user property tracking.
        
        Args:
            name: Property name
            value: Property value
        """
        pass
    
    def identify(self, user_id: str, traits: Optional[Dict[str, Any]] = None) -> None:
        """Identify a user.
        
        Override this method to support user identification.
        
        Args:
            user_id: Unique user identifier
            traits: Optional user traits/attributes
        """
        pass
    
    def get_name(self) -> str:
        """Get the plugin name.
        
        Returns:
            The name of this analytics plugin
        """
        return self.__class__.__name__
    
    def get_version(self) -> str:
        """Get the plugin version.
        
        Returns:
            Version string
        """
        return "1.0.0"
    
    def initialize(self, config: Optional[Dict[str, Any]] = None) -> None:
        """Initialize the plugin with configuration.
        
        Args:
            config: Optional configuration dictionary
        """
        pass
    
    def cleanup(self) -> None:
        """Clean up plugin resources."""
        self.flush()
