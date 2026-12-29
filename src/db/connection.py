"""
Database connection and session management for SEO/GEO framework.
"""

import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, scoped_session
from sqlalchemy.pool import QueuePool
from .models import Base

# Default database URL - can be overridden by environment variable
DEFAULT_DATABASE_URL = "sqlite:///C:/Users/yuryz/Documents/GitHub/Portals/seo/data/seo_geo.db"
DATABASE_URL = os.getenv("SEO_GEO_DATABASE_URL", DEFAULT_DATABASE_URL)

# Create engine with connection pooling
_engine = None
_session_factory = None
_scoped_session = None

def get_engine():
    """Get or create SQLAlchemy engine with connection pooling."""
    global _engine
    if _engine is None:
        # Configure engine based on database type
        if DATABASE_URL.startswith('sqlite'):
            # SQLite specific configuration
            _engine = create_engine(
                DATABASE_URL,
                connect_args={'check_same_thread': False} if 'sqlite' in DATABASE_URL else {},
                poolclass=QueuePool,
                pool_size=5,
                max_overflow=10,
                pool_pre_ping=True,
                echo=os.getenv('SQLALCHEMY_ECHO', 'False').lower() == 'true'
            )
        else:
            # PostgreSQL/MySQL configuration
            _engine = create_engine(
                DATABASE_URL,
                poolclass=QueuePool,
                pool_size=10,
                max_overflow=20,
                pool_pre_ping=True,
                echo=os.getenv('SQLALCHEMY_ECHO', 'False').lower() == 'true'
            )
    
    return _engine

def get_session():
    """Get a new database session."""
    global _session_factory, _scoped_session
    
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(),
            autocommit=False,
            autoflush=False,
            expire_on_commit=False
        )
    
    if _scoped_session is None:
        _scoped_session = scoped_session(_session_factory)
    
    return _scoped_session()

def init_database():
    """Initialize database by creating all tables."""
    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    print(f"Database initialized at: {DATABASE_URL}")
    
    # Test connection
    with engine.connect() as conn:
        result = conn.execute("SELECT 1")
        print(f"Database connection test: {'PASSED' if result.scalar() == 1 else 'FAILED'}")

def close_session(session):
    """Close a database session."""
    if session:
        session.close()

def close_all_sessions():
    """Close all database sessions (for cleanup)."""
    global _scoped_session
    if _scoped_session:
        _scoped_session.remove()

# Context manager for database sessions
class DatabaseSession:
    """Context manager for database sessions."""
    
    def __init__(self):
        self.session = None
    
    def __enter__(self):
        self.session = get_session()
        return self.session
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            if exc_type is not None:
                self.session.rollback()
            else:
                self.session.commit()
        finally:
            self.session.close()
