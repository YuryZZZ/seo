"""
SQLAlchemy models for SEO/GEO framework database.
"""

from sqlalchemy import Column, Integer, String, DateTime, JSON, Text, ForeignKey, Index
from sqlalchemy.orm import declarative_base, relationship
from datetime import datetime, timezone
import uuid


def _utc_now() -> datetime:
    """Return a timezone-aware UTC datetime for SQLAlchemy column defaults."""
    return datetime.now(timezone.utc)


Base = declarative_base()

class BatchJob(Base):
    """Tracks batch processing jobs."""
    __tablename__ = 'batch_jobs'
    
    id = Column(Integer, primary_key=True)
    job_id = Column(String(36), unique=True, nullable=False, default=lambda: str(uuid.uuid4()))
    status = Column(String(20), default='pending')  # pending, running, completed, failed
    created_at = Column(DateTime, default=_utc_now)
    updated_at = Column(DateTime, default=_utc_now, onupdate=_utc_now)
    completed_at = Column(DateTime, nullable=True)
    config = Column(JSON, nullable=True)  # Job configuration parameters
    total_rows = Column(Integer, default=0)
    processed_rows = Column(Integer, default=0)
    failed_rows = Column(Integer, default=0)
    
    # Relationships
    results = relationship("JobResult", back_populates="batch_job", cascade="all, delete-orphan")
    queue_items = relationship("QueueItem", back_populates="batch_job", cascade="all, delete-orphan")
    
    def __repr__(self):
        return f"<BatchJob(job_id='{self.job_id}', status='{self.status}')>"

class JobResult(Base):
    """Stores results for individual rows in a batch job."""
    __tablename__ = 'job_results'
    
    id = Column(Integer, primary_key=True)
    job_id = Column(String(36), ForeignKey('batch_jobs.job_id'), nullable=False)
    row_id = Column(Integer, nullable=False)  # Index within the batch
    row_payload = Column(JSON, nullable=True)  # Input data for this row
    result_payload = Column(JSON, nullable=True)  # Output/result data
    status = Column(String(20), default='pending')  # pending, processing, completed, failed
    error = Column(Text, nullable=True)
    processing_time = Column(Integer, nullable=True)  # Milliseconds
    created_at = Column(DateTime, default=_utc_now)
    updated_at = Column(DateTime, default=_utc_now, onupdate=_utc_now)
    
    # Relationships
    batch_job = relationship("BatchJob", back_populates="results")
    
    # Index for faster lookups
    __table_args__ = (
        Index('ix_job_results_job_id_row_id', 'job_id', 'row_id', unique=True),
        Index('ix_job_results_status', 'status'),
    )
    
    def __repr__(self):
        return f"<JobResult(job_id='{self.job_id}', row_id={self.row_id}, status='{self.status}')>"

class QueueItem(Base):
    """Represents items in the processing queue."""
    __tablename__ = 'queue_items'
    
    id = Column(Integer, primary_key=True)
    job_id = Column(String(36), ForeignKey('batch_jobs.job_id'), nullable=False)
    item_id = Column(String(36), nullable=False, default=lambda: str(uuid.uuid4()))
    priority = Column(Integer, default=0)  # Higher number = higher priority
    status = Column(String(20), default='queued')  # queued, processing, completed, failed
    payload = Column(JSON, nullable=True)  # Data to process
    result = Column(JSON, nullable=True)  # Processing result
    error = Column(Text, nullable=True)
    retry_count = Column(Integer, default=0)
    max_retries = Column(Integer, default=3)
    scheduled_at = Column(DateTime, default=_utc_now)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    
    # Relationships
    batch_job = relationship("BatchJob", back_populates="queue_items")
    
    # Index for queue management
    __table_args__ = (
        Index('ix_queue_items_status_priority', 'status', 'priority'),
        Index('ix_queue_items_job_id', 'job_id'),
    )
    
    def __repr__(self):
        return f"<QueueItem(item_id='{self.item_id}', status='{self.status}', priority={self.priority})>"

class AuditLog(Base):
    """Audit trail for system events."""
    __tablename__ = 'audit_logs'
    
    id = Column(Integer, primary_key=True)
    event_type = Column(String(50), nullable=False)  # job_created, job_completed, error, etc.
    event_source = Column(String(100), nullable=False)  # module/component name
    user_id = Column(String(100), nullable=True)  # User/system that triggered event
    job_id = Column(String(36), nullable=True)  # Associated job if any
    details = Column(JSON, nullable=True)  # Event-specific data
    message = Column(Text, nullable=True)
    severity = Column(String(20), default='info')  # info, warning, error, critical
    ip_address = Column(String(45), nullable=True)  # IPv4 or IPv6
    user_agent = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=_utc_now)
    
    # Index for querying
    __table_args__ = (
        Index('ix_audit_logs_event_type', 'event_type'),
        Index('ix_audit_logs_created_at', 'created_at'),
        Index('ix_audit_logs_job_id', 'job_id'),
    )
    
    def __repr__(self):
        return f"<AuditLog(event_type='{self.event_type}', created_at='{self.created_at}')>"
