"""
Persistent and in-memory background job storage abstractions for the SEO/GEO API.

Provides:
- BaseJobStore: Abstract interface with dict-like compatibility.
- InMemoryJobStore: High-performance, thread-safe in-memory store.
- SQLiteJobStore: Durable, zero-dependency SQLite-backed persistent store.
- get_job_store / set_job_store: Factory and singleton management.
"""

from __future__ import annotations

import abc
import json
import logging
import os
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Union
from uuid import UUID

from src.api.schemas import JobResponse, JobEvent

logger = logging.getLogger("seo_api.job_store")


def _coerce_uuid(job_id: Union[UUID, str]) -> UUID:
    """Ensure an identifier is converted to a UUID object."""
    if isinstance(job_id, UUID):
        return job_id
    return UUID(str(job_id))


def _normalize_dt(dt: Optional[datetime]) -> datetime:
    """Normalize datetime to timezone-aware UTC for safe comparisons."""
    if dt is None:
        return datetime.min.replace(tzinfo=timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


class BaseJobStore(abc.ABC):
    """Abstract interface defining job persistence and query methods."""

    @abc.abstractmethod
    def add(self, job: JobResponse) -> JobResponse:
        """Add or insert a new job into the store."""
        pass

    @abc.abstractmethod
    def get(self, job_id: Union[UUID, str]) -> Optional[JobResponse]:
        """Retrieve a job by its unique identifier."""
        pass

    @abc.abstractmethod
    def update(self, job: JobResponse) -> JobResponse:
        """Update an existing job in the store."""
        pass

    @abc.abstractmethod
    def delete(self, job_id: Union[UUID, str]) -> bool:
        """Delete a job by ID. Returns True if deleted, False if not found."""
        pass

    @abc.abstractmethod
    def list(
        self,
        limit: int = 10,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> List[JobResponse]:
        """List jobs ordered by created_at descending with pagination and filtering."""
        pass

    @abc.abstractmethod
    def count(self, status: Optional[str] = None) -> int:
        """Count total jobs, optionally filtered by status."""
        pass

    @abc.abstractmethod
    def clear(self) -> None:
        """Delete all jobs from the store."""
        pass

    def add_event(self, job_id: Union[UUID, str], event: JobEvent) -> None:
        """Record a lifecycle or progress event for the specified job."""
        pass

    def get_events(self, job_id: Union[UUID, str]) -> List[JobEvent]:
        """Retrieve all recorded events for the specified job in chronological order."""
        return []

    # Dict-like compatibility methods for transparent drop-in usage
    def __getitem__(self, job_id: Union[UUID, str]) -> JobResponse:
        job = self.get(job_id)
        if job is None:
            raise KeyError(f"Job {job_id} not found")
        return job

    def __setitem__(self, job_id: Union[UUID, str], job: JobResponse) -> None:
        self.add(job)

    def __delitem__(self, job_id: Union[UUID, str]) -> None:
        if not self.delete(job_id):
            raise KeyError(f"Job {job_id} not found")

    def __contains__(self, job_id: Union[UUID, str]) -> bool:
        return self.get(job_id) is not None

    def __len__(self) -> int:
        return self.count()

    def values(self) -> List[JobResponse]:
        """Return all jobs ordered by created_at descending."""
        return self.list(limit=100000, offset=0)


class InMemoryJobStore(BaseJobStore):
    """Thread-safe, high-performance in-memory job store."""

    def __init__(self) -> None:
        self._jobs: Dict[UUID, JobResponse] = {}
        self._events: Dict[UUID, List[JobEvent]] = {}
        self._lock = threading.RLock()

    def add(self, job: JobResponse) -> JobResponse:
        if job.created_at and job.created_at.tzinfo is None:
            job.created_at = job.created_at.replace(tzinfo=timezone.utc)
        if job.completed_at and job.completed_at.tzinfo is None:
            job.completed_at = job.completed_at.replace(tzinfo=timezone.utc)
        with self._lock:
            self._jobs[job.job_id] = job
            return job

    def get(self, job_id: Union[UUID, str]) -> Optional[JobResponse]:
        uid = _coerce_uuid(job_id)
        with self._lock:
            return self._jobs.get(uid)

    def update(self, job: JobResponse) -> JobResponse:
        return self.add(job)

    def delete(self, job_id: Union[UUID, str]) -> bool:
        uid = _coerce_uuid(job_id)
        with self._lock:
            self._events.pop(uid, None)
            return self._jobs.pop(uid, None) is not None

    def list(
        self,
        limit: int = 10,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> List[JobResponse]:
        with self._lock:
            jobs = list(self._jobs.values())
            if status is not None:
                jobs = [j for j in jobs if j.status == status]
            jobs.sort(key=lambda j: _normalize_dt(j.created_at), reverse=True)
            return jobs[offset : offset + limit]

    def count(self, status: Optional[str] = None) -> int:
        with self._lock:
            if status is None:
                return len(self._jobs)
            return sum(1 for j in self._jobs.values() if j.status == status)

    def clear(self) -> None:
        with self._lock:
            self._jobs.clear()
            self._events.clear()

    def add_event(self, job_id: Union[UUID, str], event: JobEvent) -> None:
        uid = _coerce_uuid(job_id)
        with self._lock:
            if uid not in self._events:
                self._events[uid] = []
            self._events[uid].append(event)

    def get_events(self, job_id: Union[UUID, str]) -> List[JobEvent]:
        uid = _coerce_uuid(job_id)
        with self._lock:
            return list(self._events.get(uid, []))


class SQLiteJobStore(BaseJobStore):
    """
    Durable SQLite-backed job store.
    
    Zero third-party dependencies required. Supports file paths or ':memory:'.
    Uses json serialization of JobResponse to ensure 100% schema fidelity.
    """

    def __init__(self, db_path: str = "jobs.db") -> None:
        self.db_path = db_path
        self._lock = threading.RLock()
        
        # Ensure parent directory exists for file-backed storage
        if db_path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
            
        self._conn: Optional[sqlite3.Connection] = sqlite3.connect(
            self.db_path, check_same_thread=False, timeout=30.0
        )
        self._conn.row_factory = sqlite3.Row
        self._init_db()

    def close(self) -> None:
        """Close database connection."""
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def __enter__(self) -> SQLiteJobStore:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def _ensure_connection(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=30.0)
            self._conn.row_factory = sqlite3.Row
        return self._conn

    def _init_db(self) -> None:
        with self._lock:
            conn = self._ensure_connection()
            conn.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    completed_at TEXT,
                    error_message TEXT,
                    job_json TEXT NOT NULL
                );
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_created_at ON jobs(created_at);")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS job_events (
                    event_id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    message TEXT NOT NULL,
                    data_json TEXT NOT NULL
                );
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_job_events_job_id ON job_events(job_id);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_job_events_timestamp ON job_events(timestamp);")
            conn.commit()

    def add(self, job: JobResponse) -> JobResponse:
        if job.created_at and job.created_at.tzinfo is None:
            job.created_at = job.created_at.replace(tzinfo=timezone.utc)
        if job.completed_at and job.completed_at.tzinfo is None:
            job.completed_at = job.completed_at.replace(tzinfo=timezone.utc)
        uid_str = str(job.job_id)
        created_str = job.created_at.isoformat()
        completed_str = job.completed_at.isoformat() if job.completed_at else None
        job_json = job.model_dump_json()

        with self._lock:
            conn = self._ensure_connection()
            conn.execute(
                """
                INSERT OR REPLACE INTO jobs (job_id, status, created_at, completed_at, error_message, job_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (uid_str, job.status, created_str, completed_str, job.error_message, job_json),
            )
            conn.commit()
        return job

    def get(self, job_id: Union[UUID, str]) -> Optional[JobResponse]:
        uid_str = str(_coerce_uuid(job_id))
        with self._lock:
            conn = self._ensure_connection()
            cursor = conn.execute("SELECT job_json FROM jobs WHERE job_id = ?", (uid_str,))
            row = cursor.fetchone()
            if not row:
                return None
            try:
                return JobResponse.model_validate_json(row["job_json"])
            except Exception as e:
                logger.error(f"Failed to deserialize job {uid_str}: {e}")
                return None

    def update(self, job: JobResponse) -> JobResponse:
        return self.add(job)

    def delete(self, job_id: Union[UUID, str]) -> bool:
        uid_str = str(_coerce_uuid(job_id))
        with self._lock:
            conn = self._ensure_connection()
            conn.execute("DELETE FROM job_events WHERE job_id = ?", (uid_str,))
            cursor = conn.execute("DELETE FROM jobs WHERE job_id = ?", (uid_str,))
            conn.commit()
            return cursor.rowcount > 0

    def list(
        self,
        limit: int = 10,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> List[JobResponse]:
        with self._lock:
            conn = self._ensure_connection()
            if status is not None:
                query = "SELECT job_json FROM jobs WHERE status = ? ORDER BY created_at DESC LIMIT ? OFFSET ?"
                params = (status, limit, offset)
            else:
                query = "SELECT job_json FROM jobs ORDER BY created_at DESC LIMIT ? OFFSET ?"
                params = (limit, offset)
            cursor = conn.execute(query, params)
            rows = cursor.fetchall()
            
            jobs = []
            for row in rows:
                try:
                    jobs.append(JobResponse.model_validate_json(row["job_json"]))
                except Exception as e:
                    logger.error(f"Error deserializing row in list: {e}")
            return jobs

    def count(self, status: Optional[str] = None) -> int:
        with self._lock:
            conn = self._ensure_connection()
            if status is not None:
                cursor = conn.execute("SELECT COUNT(*) AS cnt FROM jobs WHERE status = ?", (status,))
            else:
                cursor = conn.execute("SELECT COUNT(*) AS cnt FROM jobs")
            row = cursor.fetchone()
            return row["cnt"] if row else 0

    def clear(self) -> None:
        with self._lock:
            conn = self._ensure_connection()
            conn.execute("DELETE FROM job_events")
            conn.execute("DELETE FROM jobs")
            conn.commit()

    def add_event(self, job_id: Union[UUID, str], event: JobEvent) -> None:
        uid_str = str(_coerce_uuid(job_id))
        ts_str = event.timestamp.isoformat() if event.timestamp else datetime.now(timezone.utc).isoformat()
        data_str = json.dumps(event.data, default=str)
        with self._lock:
            conn = self._ensure_connection()
            conn.execute(
                """
                INSERT OR REPLACE INTO job_events (event_id, job_id, event_type, timestamp, message, data_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (str(event.event_id), uid_str, event.event_type, ts_str, event.message, data_str),
            )
            conn.commit()

    def get_events(self, job_id: Union[UUID, str]) -> List[JobEvent]:
        uid_str = str(_coerce_uuid(job_id))
        with self._lock:
            conn = self._ensure_connection()
            cursor = conn.execute(
                "SELECT event_id, job_id, event_type, timestamp, message, data_json FROM job_events WHERE job_id = ? ORDER BY timestamp ASC",
                (uid_str,),
            )
            rows = cursor.fetchall()
            events = []
            for row in rows:
                try:
                    raw_data = json.loads(row["data_json"]) if row["data_json"] else {}
                    dt = datetime.fromisoformat(row["timestamp"])
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    events.append(
                        JobEvent(
                            event_id=row["event_id"],
                            job_id=UUID(row["job_id"]),
                            event_type=row["event_type"],
                            timestamp=dt,
                            message=row["message"],
                            data=raw_data,
                        )
                    )
                except Exception as e:
                    logger.error(f"Failed to deserialize job event: {e}")
            return events


# Module-level store instance and factory
_current_store: Optional[BaseJobStore] = None
_store_lock = threading.Lock()


def get_job_store(store_type: Optional[str] = None, db_path: Optional[str] = None) -> BaseJobStore:
    """
    Get or create the global job store instance.
    
    Reads `JOB_STORE_TYPE` environment variable ('memory' or 'sqlite').
    Defaults to InMemoryJobStore for zero-friction testing unless configured.
    """
    global _current_store
    with _store_lock:
        if _current_store is None or store_type is not None:
            resolved_type = (store_type or os.getenv("JOB_STORE_TYPE", "memory")).lower()
            if resolved_type == "sqlite":
                path = db_path or os.getenv("JOB_DB_PATH", "jobs.db")
                _current_store = SQLiteJobStore(db_path=path)
            else:
                _current_store = InMemoryJobStore()
        return _current_store


def set_job_store(store: BaseJobStore) -> None:
    """Explicitly override the global job store (useful for test fixtures)."""
    global _current_store
    with _store_lock:
        _current_store = store
