import json
import logging
from datetime import datetime, date, timezone
from typing import Dict, Any, List, Optional
from sqlalchemy import (
    create_engine, Column, Integer, String, Text, DateTime, Date, 
    Float, ForeignKey, JSON
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker, Session
from sqlalchemy.exc import SQLAlchemyError

# Configure logger
logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    """Return a timezone-aware UTC datetime for SQLAlchemy column defaults."""
    return datetime.now(timezone.utc)


# Base declarative class
Base = declarative_base()

# ---------------------------------------------------------------------------
# SQLAlchemy Models
# ---------------------------------------------------------------------------

class ContentModel(Base):
    """Stores the core SEO/GEO Framework content, including the RowPayloadTemplate."""
    __tablename__ = 'content'

    id = Column(Integer, primary_key=True, index=True)
    post_id = Column(String(255), unique=True, index=True, nullable=False)
    post_title = Column(String(512))
    focus_keyword = Column(String(255), index=True)
    
    # Store the complete 80-column RowPayloadTemplate as a JSON object
    raw_payload = Column(JSON, nullable=False, default=dict)
    
    # Workflow status (e.g., pending, generated, published, failed)
    status = Column(String(50), default="pending", index=True)
    
    created_at = Column(DateTime, default=_utc_now)
    updated_at = Column(DateTime, default=_utc_now, onupdate=_utc_now)

    # Relationships
    research = relationship("ResearchModel", back_populates="content", uselist=False, cascade="all, delete-orphan")
    entities = relationship("EntityModel", back_populates="content", cascade="all, delete-orphan")
    syndication = relationship("SyndicationModel", back_populates="content", cascade="all, delete-orphan")
    analytics = relationship("AnalyticsModel", back_populates="content", cascade="all, delete-orphan")


class ResearchModel(Base):
    """Stores SERP snapshots, PAA, and competitor analysis."""
    __tablename__ = 'research'

    id = Column(Integer, primary_key=True, index=True)
    content_id = Column(Integer, ForeignKey('content.id'), nullable=False, unique=True)
    
    serp_snapshot_raw = Column(JSON, default=list)
    paa_extraction = Column(JSON, default=list)
    competitor_missing_gaps = Column(JSON, default=list)
    
    created_at = Column(DateTime, default=_utc_now)

    # Relationship back to content
    content = relationship("ContentModel", back_populates="research")


class EntityModel(Base):
    """Stores Knowledge Graph (KG) entities, MIDs, and schema relations."""
    __tablename__ = 'entities'

    id = Column(Integer, primary_key=True, index=True)
    content_id = Column(Integer, ForeignKey('content.id'), nullable=False)
    
    primary_entity_mid = Column(String(255), index=True)
    about_schema_urls = Column(JSON, default=list)
    mentions_schema_urls = Column(JSON, default=list)
    
    created_at = Column(DateTime, default=_utc_now)

    # Relationship back to content
    content = relationship("ContentModel", back_populates="entities")


class SyndicationModel(Base):
    """Stores API payloads, platform targets, and syndication status."""
    __tablename__ = 'syndication'

    id = Column(Integer, primary_key=True, index=True)
    content_id = Column(Integer, ForeignKey('content.id'), nullable=False)
    
    target_platform = Column(String(100), index=True, nullable=False)  # e.g., 'wordpress', 'medium', 'linkedin'
    payload = Column(JSON, default=dict)
    status = Column(String(50), default="pending", index=True)  # pending, success, failed
    response = Column(JSON, default=dict)
    published_url = Column(String(1024))
    
    created_at = Column(DateTime, default=_utc_now)
    updated_at = Column(DateTime, default=_utc_now, onupdate=_utc_now)

    # Relationship back to content
    content = relationship("ContentModel", back_populates="syndication")


class AnalyticsModel(Base):
    """Stores Google Search Console (GSC) data, rankings, and positions."""
    __tablename__ = 'analytics'

    id = Column(Integer, primary_key=True, index=True)
    content_id = Column(Integer, ForeignKey('content.id'), nullable=False)
    
    record_date = Column(Date, nullable=False, index=True)
    impressions = Column(Integer, default=0)
    clicks = Column(Integer, default=0)
    ctr = Column(Float, default=0.0)
    position = Column(Float, default=0.0)
    
    created_at = Column(DateTime, default=_utc_now)

    # Relationship back to content
    content = relationship("ContentModel", back_populates="analytics")


# ---------------------------------------------------------------------------
# Database Configuration & Session Management
# ---------------------------------------------------------------------------

class DatabaseManager:
    """Handles Database Connections, Session Management, and CRUD Operations."""
    
    def __init__(self, db_url: str = "sqlite:///seo_geo_framework.db"):
        """Initialize the database engine and session maker."""
        # Note: For SQLite, connect_args={'check_same_thread': False} is needed if sharing across threads
        connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
        self.engine = create_engine(db_url, connect_args=connect_args, echo=False)
        self.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

    def init_db(self):
        """
        Creates all tables. 
        For production, use Alembic for migrations instead of this.
        `alembic init alembic`
        `alembic revision --autogenerate -m "Init"`
        `alembic upgrade head`
        """
        Base.metadata.create_all(bind=self.engine)
        logger.info("Database tables initialized successfully.")

    def get_session(self) -> Session:
        """Provide a transactional scope around a series of operations."""
        return self.SessionLocal()

    # -----------------------------------------------------------------------
    # CRUD Operations - Content
    # -----------------------------------------------------------------------
    
    def create_content(self, post_id: str, post_title: str, focus_keyword: str, payload: Dict[str, Any]) -> Optional[ContentModel]:
        with self.get_session() as session:
            try:
                content = ContentModel(
                    post_id=post_id,
                    post_title=post_title,
                    focus_keyword=focus_keyword,
                    raw_payload=payload
                )
                session.add(content)
                session.commit()
                session.refresh(content)
                return content
            except SQLAlchemyError as e:
                session.rollback()
                logger.error(f"Failed to create content: {e}")
                return None

    def get_content(self, post_id: str) -> Optional[ContentModel]:
        with self.get_session() as session:
            return session.query(ContentModel).filter(ContentModel.post_id == post_id).first()

    def update_content_payload(self, post_id: str, new_payload: Dict[str, Any], status: str = None) -> bool:
        with self.get_session() as session:
            try:
                content = session.query(ContentModel).filter(ContentModel.post_id == post_id).first()
                if not content:
                    return False
                
                content.raw_payload = new_payload
                if status:
                    content.status = status
                    
                session.commit()
                return True
            except SQLAlchemyError as e:
                session.rollback()
                logger.error(f"Failed to update content: {e}")
                return False

    # -----------------------------------------------------------------------
    # CRUD Operations - Research
    # -----------------------------------------------------------------------
    
    def upsert_research(self, content_id: int, serp_snapshot: List[Any], paa: List[Any], gaps: List[Any]) -> bool:
        with self.get_session() as session:
            try:
                research = session.query(ResearchModel).filter(ResearchModel.content_id == content_id).first()
                if not research:
                    research = ResearchModel(content_id=content_id)
                    session.add(research)
                
                research.serp_snapshot_raw = serp_snapshot
                research.paa_extraction = paa
                research.competitor_missing_gaps = gaps
                
                session.commit()
                return True
            except SQLAlchemyError as e:
                session.rollback()
                logger.error(f"Failed to upsert research: {e}")
                return False

    # -----------------------------------------------------------------------
    # CRUD Operations - Entities
    # -----------------------------------------------------------------------
    
    def add_entity(self, content_id: int, primary_mid: str, about_urls: List[str], mentions_urls: List[str]) -> bool:
        with self.get_session() as session:
            try:
                entity = EntityModel(
                    content_id=content_id,
                    primary_entity_mid=primary_mid,
                    about_schema_urls=about_urls,
                    mentions_schema_urls=mentions_urls
                )
                session.add(entity)
                session.commit()
                return True
            except SQLAlchemyError as e:
                session.rollback()
                logger.error(f"Failed to add entity: {e}")
                return False

    # -----------------------------------------------------------------------
    # CRUD Operations - Syndication
    # -----------------------------------------------------------------------
    
    def add_syndication_record(self, content_id: int, platform: str, payload: Dict[str, Any]) -> Optional[int]:
        with self.get_session() as session:
            try:
                synd = SyndicationModel(
                    content_id=content_id,
                    target_platform=platform,
                    payload=payload
                )
                session.add(synd)
                session.commit()
                session.refresh(synd)
                return synd.id
            except SQLAlchemyError as e:
                session.rollback()
                logger.error(f"Failed to add syndication: {e}")
                return None

    def update_syndication_status(self, synd_id: int, status: str, response: Dict[str, Any], url: str = None) -> bool:
        with self.get_session() as session:
            try:
                synd = session.query(SyndicationModel).filter(SyndicationModel.id == synd_id).first()
                if not synd:
                    return False
                
                synd.status = status
                synd.response = response
                if url:
                    synd.published_url = url
                    
                session.commit()
                return True
            except SQLAlchemyError as e:
                session.rollback()
                logger.error(f"Failed to update syndication status: {e}")
                return False

    # -----------------------------------------------------------------------
    # CRUD Operations - Analytics
    # -----------------------------------------------------------------------
    
    def add_analytics_record(self, content_id: int, record_date: date, impressions: int, clicks: int, ctr: float, position: float) -> bool:
        with self.get_session() as session:
            try:
                analytics = AnalyticsModel(
                    content_id=content_id,
                    record_date=record_date,
                    impressions=impressions,
                    clicks=clicks,
                    ctr=ctr,
                    position=position
                )
                session.add(analytics)
                session.commit()
                return True
            except SQLAlchemyError as e:
                session.rollback()
                logger.error(f"Failed to add analytics: {e}")
                return False

# Create default global instance
db_manager = DatabaseManager()
