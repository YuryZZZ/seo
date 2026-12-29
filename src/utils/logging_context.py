"""Context management for structured logging with correlation IDs."""
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Optional, Dict, Any, Generator
import uuid
import threading

# Thread-local storage for context
_context_local = threading.local()


@dataclass
class LoggingContext:
    """Logging context with correlation IDs and metadata propagation.
    
    Attributes:
        request_id: Unique identifier for request tracking (8-char UUID)
        agent_id: Identifier of the agent performing the operation
        phase: Current orchestration phase (0-9)
        _context: Additional context key-value pairs
    """
    request_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    agent_id: Optional[str] = None
    phase: Optional[int] = None
    _context: Dict[str, Any] = field(default_factory=dict)
    
    def set_context(self, **kwargs) -> None:
        """Set context values.
        
        Args:
            **kwargs: Key-value pairs to add to context
        """
        self._context.update(kwargs)
    
    def get_context(self) -> dict:
        """Get current context as a dictionary.
        
        Returns:
            Dict containing all context fields and custom values
        """
        result = {
            'request_id': self.request_id,
        }
        if self.agent_id is not None:
            result['agent_id'] = self.agent_id
        if self.phase is not None:
            result['phase'] = self.phase
        result.update(self._context)
        return result
    
    @contextmanager
    def bind_context(self, **kwargs) -> Generator[None, None, None]:
        """Temporarily bind context values within a scope.
        
        Args:
            **kwargs: Key-value pairs to temporarily add
            
        Yields:
            None
            
        Example:
            with context.bind_context(operation='fetch', url='http://example.com'):
                logger.info("Fetching URL")
        """
        old_values = {}
        for key, value in kwargs.items():
            old_values[key] = self._context.get(key)
            self._context[key] = value
        try:
            yield
        finally:
            for key, old_value in old_values.items():
                if old_value is None:
                    self._context.pop(key, None)
                else:
                    self._context[key] = old_value
    
    def set_agent(self, agent_id: str) -> None:
        """Set the agent identifier."""
        self.agent_id = agent_id
    
    def set_phase(self, phase: int) -> None:
        """Set the current phase (0-9)."""
        self.phase = phase
    
    def clear(self) -> None:
        """Reset context to initial state."""
        self.request_id = str(uuid.uuid4())[:8]
        self.agent_id = None
        self.phase = None
        self._context.clear()
    
    def to_structlog_dict(self) -> Dict[str, Any]:
        """Export context for structlog binding.
        
        Returns:
            Dict suitable for structlog context binding
        """
        return self.get_context()


def get_context() -> LoggingContext:
    """Get or create the thread-local logging context.
    
    Returns:
        LoggingContext instance for current thread
    """
    if not hasattr(_context_local, 'context'):
        _context_local.context = LoggingContext()
    return _context_local.context


def bind_context(**kwargs) -> Generator[None, None, None]:
    """Convenience function to bind context values using thread-local context.
    
    Args:
        **kwargs: Key-value pairs to temporarily bind
        
    Yields:
        None
    """
    ctx = get_context()
    with ctx.bind_context(**kwargs):
        yield


def set_request_id(request_id: str) -> None:
    """Set the request ID in thread-local context."""
    get_context().request_id = request_id


def set_agent_id(agent_id: str) -> None:
    """Set the agent ID in thread-local context."""
    get_context().set_agent(agent_id)


def set_phase(phase: int) -> None:
    """Set the phase in thread-local context."""
    get_context().set_phase(phase)
