"""
SEO/GEO Complete System

A comprehensive SEO/GEO research and content generation system.
Handles unlimited keywords, topics, subtopics, services, subservices.
"""

from .database import (
    SEOGEDatabase,
    Keyword,
    Topic,
    Service,
    ContentPiece
)

from .orchestrator import (
    SEOGEOOrchestrator,
    SystemConfig,
    create_system,
    quick_seed
)

from .logging_engine import (
    LoggingEngine,
    LogLevel,
    LogCategory,
    get_logger
)

__all__ = [
    "SEOGEDatabase", "Keyword", "Topic", "Service", "ContentPiece",
    "SEOGEOOrchestrator", "SystemConfig", "create_system", "quick_seed",
    "LoggingEngine", "LogLevel", "LogCategory", "get_logger"
]

__version__ = "1.0.0"
