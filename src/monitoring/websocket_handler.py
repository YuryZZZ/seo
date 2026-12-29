"""WebSocket Handler for SEO/GEO Framework.
Provides WebSocket message handling and broadcasting support.
"""
from dataclasses import dataclass
from typing import Dict, List, Callable, Any, Optional
import json
import threading

from .real_time_monitor import RealTimeMonitor


@dataclass
class WebSocketMessage:
    """Represents a WebSocket message."""
    type: str
    payload: Dict[str, Any]


class WebSocketHandler:
    """Handles WebSocket connections and message broadcasting."""
    
    def __init__(self, monitor: RealTimeMonitor):
        """Initialize the WebSocket handler.
        
        Args:
            monitor: RealTimeMonitor instance to connect to.
        """
        self.monitor = monitor
        self._clients: List[Callable] = []
        self._lock = threading.Lock()
        self._message_handlers: Dict[str, Callable] = {}
        
        # Subscribe to monitor events
        self.monitor.subscribe(self._on_monitor_event)
    
    def _on_monitor_event(self, event: Dict) -> None:
        """Handle monitor events and broadcast to clients.
        
        Args:
            event: Event dictionary from monitor.
        """
        message = WebSocketMessage(
            type=event.get('type', 'unknown'),
            payload=event.get('data', {})
        )
        self.broadcast(message)
    
    def broadcast(self, message: WebSocketMessage) -> int:
        """Broadcast a message to all connected clients.
        
        Args:
            message: WebSocketMessage to broadcast.
            
        Returns:
            Number of clients that received the message.
        """
        data = json.dumps({
            'type': message.type,
            'payload': message.payload
        })
        delivered = 0
        with self._lock:
            clients = list(self._clients)
        for client in clients:
            try:
                client(data)
                delivered += 1
            except Exception:
                pass
        return delivered
    
    def handle_message(self, message_str: str) -> WebSocketMessage:
        """Parse and handle an incoming message string.
        
        Args:
            message_str: JSON message string.
            
        Returns:
            Parsed WebSocketMessage.
        """
        try:
            data = json.loads(message_str)
            message = WebSocketMessage(
                type=data.get('type', 'unknown'),
                payload=data.get('payload', {})
            )
            
            # Call registered handler if exists
            handler = self._message_handlers.get(message.type)
            if handler:
                handler(message)
            
            return message
        except json.JSONDecodeError:
            return WebSocketMessage(type='error', payload={'error': 'Invalid JSON'})
    
    def subscribe_client(self, send_callback: Callable) -> int:
        """Subscribe a client to receive broadcasts.
        
        Args:
            send_callback: Function to call with message data.
            
        Returns:
            Client index.
        """
        with self._lock:
            self._clients.append(send_callback)
            return len(self._clients) - 1
    
    def unsubscribe_client(self, send_callback: Callable) -> bool:
        """Unsubscribe a client from broadcasts.
        
        Args:
            send_callback: The callback to remove.
            
        Returns:
            True if client was found and removed.
        """
        with self._lock:
            if send_callback in self._clients:
                self._clients.remove(send_callback)
                return True
            return False
    
    def register_handler(self, message_type: str, handler: Callable) -> None:
        """Register a handler for a specific message type.
        
        Args:
            message_type: Type of message to handle.
            handler: Function to call with WebSocketMessage.
        """
        self._message_handlers[message_type] = handler
    
    def unregister_handler(self, message_type: str) -> bool:
        """Unregister a handler for a message type.
        
        Args:
            message_type: Type of message.
            
        Returns:
            True if handler was removed.
        """
        if message_type in self._message_handlers:
            del self._message_handlers[message_type]
            return True
        return False
    
    def get_client_count(self) -> int:
        """Get the number of connected clients.
        
        Returns:
            Number of clients.
        """
        with self._lock:
            return len(self._clients)
    
    def create_status_message(self) -> WebSocketMessage:
        """Create a status message with current monitor state.
        
        Returns:
            WebSocketMessage with status payload.
        """
        return WebSocketMessage(
            type='status',
            payload={
                'running': self.monitor.is_running(),
                'metrics_count': len(self.monitor.metrics.get_metric_names()),
                'alerts_count': len(self.monitor.get_alerts()),
                'clients_count': self.get_client_count()
            }
        )
