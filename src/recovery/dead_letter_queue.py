"""Dead Letter Queue for SEO/GEO Framework.
Manages failed tasks that cannot be processed.
"""

from dataclasses import dataclass, field
from typing import Any, Optional, List, Dict
from datetime import datetime, timedelta, timezone
import uuid
import logging
import json

logger = logging.getLogger(__name__)


def _ensure_utc(dt: datetime) -> datetime:
    """Normalize naive or offset-aware datetimes to UTC-aware."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass
class DLQEntry:
    """Represents an entry in the dead letter queue."""
    id: str
    task_id: str
    error: str
    payload: Dict[str, Any]
    created_at: datetime
    retry_count: int = 0
    last_retry_at: Optional[datetime] = None
    error_type: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert entry to dictionary for serialization."""
        return {
            "id": self.id,
            "task_id": self.task_id,
            "error": self.error,
            "payload": self.payload,
            "created_at": self.created_at.isoformat(),
            "retry_count": self.retry_count,
            "last_retry_at": self.last_retry_at.isoformat() if self.last_retry_at else None,
            "error_type": self.error_type,
            "metadata": self.metadata
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DLQEntry":
        """Create entry from dictionary."""
        return cls(
            id=data["id"],
            task_id=data["task_id"],
            error=data["error"],
            payload=data["payload"],
            created_at=datetime.fromisoformat(data["created_at"]),
            retry_count=data.get("retry_count", 0),
            last_retry_at=datetime.fromisoformat(data["last_retry_at"]) if data.get("last_retry_at") else None,
            error_type=data.get("error_type", ""),
            metadata=data.get("metadata", {})
        )


class DeadLetterQueue:
    """Manages a dead letter queue for failed tasks.
    
    Provides enqueue, dequeue, peek, reprocess, and purge operations
    for handling tasks that have failed processing.
    """
    
    def __init__(self, max_size: int = 10000) -> None:
        """Initialize the dead letter queue.
        
        Args:
            max_size: Maximum number of entries allowed in the queue.
        """
        self._queue: List[DLQEntry] = []
        self._max_size = max_size
        self._entry_index: Dict[str, DLQEntry] = {}
    
    def enqueue(
        self, 
        task_id: str, 
        error: str, 
        payload: Dict[str, Any],
        error_type: str = "",
        metadata: Optional[Dict[str, Any]] = None
    ) -> str:
        """Add a failed task to the dead letter queue.
        
        Args:
            task_id: Identifier of the failed task.
            error: Error message describing the failure.
            payload: The original task payload.
            error_type: Type/classification of the error.
            metadata: Additional metadata about the failure.
            
        Returns:
            The ID of the created entry.
            
        Raises:
            ValueError: If the queue is at maximum capacity.
        """
        if len(self._queue) >= self._max_size:
            # Remove oldest entry to make room
            oldest = self._queue.pop(0)
            del self._entry_index[oldest.id]
            logger.warning(f"DLQ at max capacity, removed oldest entry: {oldest.id}")
        
        entry_id = str(uuid.uuid4())
        entry = DLQEntry(
            id=entry_id,
            task_id=task_id,
            error=error,
            payload=payload,
            created_at=datetime.now(timezone.utc),
            retry_count=0,
            error_type=error_type,
            metadata=metadata or {}
        )
        
        self._queue.append(entry)
        self._entry_index[entry_id] = entry
        logger.info(f"Enqueued task {task_id} to DLQ with entry ID {entry_id}")
        
        return entry_id
    
    def dequeue(self) -> Optional[DLQEntry]:
        """Remove and return the oldest entry from the queue.
        
        Returns:
            The oldest DLQEntry, or None if queue is empty.
        """
        if not self._queue:
            return None
        
        entry = self._queue.pop(0)
        del self._entry_index[entry.id]
        logger.info(f"Dequeued entry {entry.id} from DLQ")
        return entry
    
    def peek(self, limit: int = 10) -> List[DLQEntry]:
        """View entries without removing them.
        
        Args:
            limit: Maximum number of entries to return.
            
        Returns:
            List of the oldest DLQEntry objects up to limit.
        """
        return self._queue[:limit]
    
    def get_entry(self, entry_id: str) -> Optional[DLQEntry]:
        """Get a specific entry by ID.
        
        Args:
            entry_id: The ID of the entry to retrieve.
            
        Returns:
            The DLQEntry if found, None otherwise.
        """
        return self._entry_index.get(entry_id)
    
    def reprocess(self, entry_id: str) -> bool:
        """Mark an entry for reprocessing.
        
        Updates the retry count and last_retry_at timestamp.
        
        Args:
            entry_id: The ID of the entry to reprocess.
            
        Returns:
            True if entry was found and updated, False otherwise.
        """
        entry = self._entry_index.get(entry_id)
        if not entry:
            logger.warning(f"Entry {entry_id} not found for reprocessing")
            return False
        
        entry.retry_count += 1
        entry.last_retry_at = datetime.now(timezone.utc)
        logger.info(f"Marked entry {entry_id} for reprocessing (attempt {entry.retry_count})")
        return True
    
    def purge(self, older_than_days: Optional[int] = None) -> int:
        """Remove entries from the queue.
        
        Args:
            older_than_days: If provided, only remove entries older than
                           this many days. If None, removes all entries.
                           
        Returns:
            Number of entries removed.
        """
        if older_than_days is None:
            count = len(self._queue)
            self._queue.clear()
            self._entry_index.clear()
            logger.info(f"Purged all {count} entries from DLQ")
            return count
        
        cutoff = datetime.now(timezone.utc) - timedelta(days=older_than_days)
        to_remove = [e for e in self._queue if _ensure_utc(e.created_at) < cutoff]
        
        for entry in to_remove:
            self._queue.remove(entry)
            del self._entry_index[entry.id]
        
        logger.info(f"Purged {len(to_remove)} entries older than {older_than_days} days")
        return len(to_remove)
    
    def get_size(self) -> int:
        """Get the current number of entries in the queue.
        
        Returns:
            Number of entries in the queue.
        """
        return len(self._queue)
    
    def get_stats(self) -> Dict[str, Any]:
        """Get statistics about the dead letter queue.
        
        Returns:
            Dictionary with queue statistics.
        """
        error_types: Dict[str, int] = {}
        for entry in self._queue:
            error_types[entry.error_type] = error_types.get(entry.error_type, 0) + 1
        
        return {
            "total_entries": len(self._queue),
            "max_size": self._max_size,
            "utilization": len(self._queue) / self._max_size if self._max_size > 0 else 0,
            "error_types": error_types,
            "oldest_entry": self._queue[0].created_at.isoformat() if self._queue else None,
            "newest_entry": self._queue[-1].created_at.isoformat() if self._queue else None
        }
    
    def search(
        self, 
        task_id: Optional[str] = None,
        error_type: Optional[str] = None,
        since: Optional[datetime] = None
    ) -> List[DLQEntry]:
        """Search for entries matching criteria.
        
        Args:
            task_id: Filter by task ID.
            error_type: Filter by error type.
            since: Filter entries created after this datetime.
            
        Returns:
            List of matching DLQEntry objects.
        """
        results = self._queue
        
        if task_id:
            results = [e for e in results if e.task_id == task_id]
        if error_type:
            results = [e for e in results if e.error_type == error_type]
        if since:
            since_utc = _ensure_utc(since)
            results = [e for e in results if _ensure_utc(e.created_at) >= since_utc]
        
        return results
    
    def to_json(self) -> str:
        """Serialize the queue to JSON.
        
        Returns:
            JSON string representation of the queue.
        """
        return json.dumps({
            "entries": [e.to_dict() for e in self._queue],
            "max_size": self._max_size
        })
    
    @classmethod
    def from_json(cls, json_str: str) -> "DeadLetterQueue":
        """Deserialize queue from JSON.
        
        Args:
            json_str: JSON string representation.
            
        Returns:
            DeadLetterQueue instance.
        """
        data = json.loads(json_str)
        queue = cls(max_size=data.get("max_size", 10000))
        
        for entry_data in data.get("entries", []):
            entry = DLQEntry.from_dict(entry_data)
            queue._queue.append(entry)
            queue._entry_index[entry.id] = entry
        
        return queue
