"""Structured JSON logging configuration with structlog.

This module provides centralized logging configuration for the SEO/GEO Framework,
using structlog for structured JSON output with context propagation.

Usage:
    from src.logging_config import configure_logging, get_logger
    
    configure_logging()
    logger = get_logger(__name__)
    logger.info("Processing started", extra_field="value")
"""
import logging
import sys
from typing import Optional

try:
    import structlog
    STRUCTLOG_AVAILABLE = True
except ImportError:
    STRUCTLOG_AVAILABLE = False


def configure_logging(
    level: int = logging.INFO,
    json_output: bool = True,
    include_timestamp: bool = True,
    timestamp_format: str = "iso"
) -> None:
    """Configure structured logging with structlog.
    
    Args:
        level: Minimum logging level (default: INFO)
        json_output: If True, output JSON format; otherwise console-friendly
        include_timestamp: Whether to include timestamps in logs
        timestamp_format: Timestamp format ("iso" or "unix")
    """
    if not STRUCTLOG_AVAILABLE:
        # Fallback to basic logging if structlog not installed
        logging.basicConfig(
            level=level,
            format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            stream=sys.stdout
        )
        return
    
    # Build processors list
    processors = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.UnicodeDecoder(),
    ]
    
    if include_timestamp:
        processors.insert(1, structlog.processors.TimeStamper(fmt=timestamp_format))
    
    # Add exception formatting
    processors.append(structlog.processors.format_exc_info)
    
    # Choose renderer based on output format
    if json_output:
        processors.append(structlog.processors.JSONRenderer())
    else:
        processors.append(structlog.dev.ConsoleRenderer(colors=True))
    
    # Configure structlog
    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )
    
    # Also configure standard library logging to use structlog
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter('%(message)s'))
    
    root_logger = logging.getLogger()
    root_logger.handlers = [handler]
    root_logger.setLevel(level)


def get_logger(name: Optional[str] = None) -> 'structlog.stdlib.BoundLogger':
    """Get a structured logger instance.
    
    Args:
        name: Logger name (typically __name__)
        
    Returns:
        Structured logger instance
        
    Example:
        logger = get_logger(__name__)
        logger.info("Operation completed", duration_ms=150, success=True)
    """
    if STRUCTLOG_AVAILABLE:
        return structlog.get_logger(name)
    else:
        # Fallback to standard logging
        return logging.getLogger(name)


class LoggerAdapter:
    """Adapter to bind logging context to logger instances.
    
    This class provides a convenient way to create loggers with
    pre-bound context that will be included in all log messages.
    
    Example:
        adapter = LoggerAdapter(get_logger(__name__))
        adapter.bind(agent_id='schema_engineer', phase=2)
        adapter.info("Processing row")  # Will include agent_id and phase
    """
    
    def __init__(self, logger):
        """Initialize adapter with a logger.
        
        Args:
            logger: Base logger instance
        """
        self._logger = logger
        self._bound_context: dict = {}
    
    def bind(self, **kwargs) -> 'LoggerAdapter':
        """Bind context values to this adapter.
        
        Args:
            **kwargs: Key-value pairs to bind
            
        Returns:
            Self for chaining
        """
        self._bound_context.update(kwargs)
        return self
    
    def unbind(self, *keys) -> 'LoggerAdapter':
        """Remove context values from this adapter.
        
        Args:
            *keys: Keys to remove
            
        Returns:
            Self for chaining
        """
        for key in keys:
            self._bound_context.pop(key, None)
        return self
    
    def _log(self, level: str, message: str, **kwargs) -> None:
        """Internal method to perform logging with context."""
        full_context = {**self._bound_context, **kwargs}
        log_method = getattr(self._logger, level)
        log_method(message, **full_context)
    
    def debug(self, message: str, **kwargs) -> None:
        """Log debug message."""
        self._log('debug', message, **kwargs)
    
    def info(self, message: str, **kwargs) -> None:
        """Log info message."""
        self._log('info', message, **kwargs)
    
    def warning(self, message: str, **kwargs) -> None:
        """Log warning message."""
        self._log('warning', message, **kwargs)
    
    def error(self, message: str, **kwargs) -> None:
        """Log error message."""
        self._log('error', message, **kwargs)
    
    def exception(self, message: str, **kwargs) -> None:
        """Log exception message with traceback."""
        self._log('exception', message, **kwargs)
    
    def critical(self, message: str, **kwargs) -> None:
        """Log critical message."""
        self._log('critical', message, **kwargs)


def get_contextual_logger(name: Optional[str] = None) -> LoggerAdapter:
    """Get a logger adapter that can bind context values.
    
    Args:
        name: Logger name (typically __name__)
        
    Returns:
        LoggerAdapter instance with context binding capability
    """
    return LoggerAdapter(get_logger(name))
