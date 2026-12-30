"""
Core Column 01: post_id
Primary unique identifier for SEO/GEO Framework content.

This module provides:
- PostId value object (immutable)
- Multiple ID generation strategies (UUID, Incremental, Snowflake)
- Comprehensive validation
- Database integration helpers
"""

import uuid
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from typing import Optional, Tuple, List, Callable
from datetime import datetime, timezone


@dataclass(frozen=True)
class PostId:
    """
    Immutable value object for post_id.
    
    Usage:
        post_id = PostId.generate_uuid()
        post_id = PostId.from_string("post_000001")
        
        # Validation
        is_valid = PostId.is_valid(some_id)
    """
    value: str
    format_type: str = "uuid"
    created_at: str = ""
    
    # Class constants
    UUID_PATTERN = re.compile(
        r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$',
        re.IGNORECASE
    )
    INCREMENTAL_PATTERN = re.compile(r'^[a-z_][a-z0-9_]*_\d{4,}$')
    
    def __post_init__(self):
        """Validate after creation."""
        is_valid, errors = self.validate()
        if not is_valid:
            raise ValueError(f"Invalid post_id: {'; '.join(errors)}")
    
    @classmethod
    def generate_uuid(cls) -> "PostId":
        """Generate new UUID-based post_id."""
        return cls(
            value=str(uuid.uuid4()),
            format_type="uuid",
            created_at=datetime.now(timezone.utc).isoformat()
        )
    
    @classmethod
    def from_string(cls, value: str) -> "PostId":
        """Create PostId from existing string."""
        format_type = "uuid" if cls.UUID_PATTERN.match(value) else "incremental"
        return cls(value=value, format_type=format_type)
    
    def validate(self) -> Tuple[bool, List[str]]:
        """Validate this post_id."""
        return PostIdValidator.validate(self.value)
    
    @classmethod
    def is_valid(cls, value: str) -> bool:
        """Check if value is valid post_id format."""
        is_valid, _ = PostIdValidator.validate(value)
        return is_valid
    
    def __str__(self) -> str:
        return self.value
    
    def __eq__(self, other) -> bool:
        if isinstance(other, PostId):
            return self.value.lower() == other.value.lower()
        if isinstance(other, str):
            return self.value.lower() == other.lower()
        return False
    
    def __hash__(self) -> int:
        return hash(self.value.lower())


class PostIdValidator:
    """Validation logic for post_id values."""
    
    UUID_PATTERN = re.compile(
        r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$',
        re.IGNORECASE
    )
    INCREMENTAL_PATTERN = re.compile(r'^[a-z_][a-z0-9_]*_\d{4,}$')
    DANGEROUS_PATTERNS = [';', '--', '/*', '*/', 'xp_', 'sp_']
    
    @classmethod
    def validate(cls, post_id: str) -> Tuple[bool, List[str]]:
        """Validate post_id against all rules."""
        errors = []
        
        if not post_id:
            errors.append("post_id cannot be empty")
            return False, errors
        
        if not isinstance(post_id, str):
            errors.append(f"post_id must be string, got {type(post_id).__name__}")
            return False, errors
        
        if len(post_id) < 8:
            errors.append(f"post_id too short (min 8, got {len(post_id)})")
        if len(post_id) > 64:
            errors.append(f"post_id too long (max 64, got {len(post_id)})")
        
        is_uuid = cls.UUID_PATTERN.match(post_id)
        is_incremental = cls.INCREMENTAL_PATTERN.match(post_id)
        
        if not (is_uuid or is_incremental):
            errors.append("Invalid format: must be UUID v4 or incremental")
        
        for pattern in cls.DANGEROUS_PATTERNS:
            if pattern in post_id.lower():
                errors.append(f"Contains dangerous pattern: {pattern}")
                break
        
        if any(sep in post_id for sep in ['..', '/', '\\']):
            errors.append("Cannot contain path separators")
        
        return len(errors) == 0, errors


class PostIdFactory:
    """Factory for creating different types of post_id generators."""
    
    @staticmethod
    def create_uuid_generator() -> Callable[[], PostId]:
        """Create UUID-based generator."""
        return lambda: PostId.generate_uuid()
    
    @staticmethod
    def create_incremental_generator(db_path: str, prefix: str = "post_") -> Callable[[], PostId]:
        """Create incremental generator with database persistence."""
        # Initialize counter table
        with sqlite3.connect(db_path) as conn:
            conn.execute('''
                CREATE TABLE IF NOT EXISTS id_counter (
                    prefix TEXT PRIMARY KEY,
                    last_id INTEGER DEFAULT 0
                )
            ''')
            conn.commit()
        
        def generate() -> PostId:
            with sqlite3.connect(db_path) as conn:
                cursor = conn.execute(
                    'SELECT last_id FROM id_counter WHERE prefix = ?',
                    (prefix,)
                )
                row = cursor.fetchone()
                
                if row is None:
                    current = 0
                    conn.execute(
                        'INSERT INTO id_counter VALUES (?, 1)',
                        (prefix,)
                    )
                else:
                    current = row[0]
                    conn.execute(
                        'UPDATE id_counter SET last_id = ? WHERE prefix = ?',
                        (current + 1, prefix)
                    )
                
                conn.commit()
                return PostId.from_string(f"{prefix}{current + 1:06d}")
        
        return generate


class SnowflakeIdGenerator:
    """
    Twitter-style Snowflake ID generator for high-throughput systems.
    
    64-bit unique IDs composed of:
    - 41 bits: timestamp (milliseconds since epoch)
    - 10 bits: machine ID (0-1023)
    - 12 bits: sequence number (0-4095)
    """
    
    EPOCH = 1609459200000  # Jan 1, 2021 00:00:00 UTC
    
    def __init__(self, machine_id: int = 0):
        if not (0 <= machine_id < 1024):
            raise ValueError("Machine ID must be between 0 and 1023")
        
        self.machine_id = machine_id
        self.sequence = 0
        self.last_timestamp = -1
        self.lock = threading.Lock()
    
    def _current_timestamp(self) -> int:
        return int(time.time() * 1000)
    
    def _wait_next_millis(self, last_timestamp: int) -> int:
        timestamp = self._current_timestamp()
        while timestamp <= last_timestamp:
            timestamp = self._current_timestamp()
        return timestamp
    
    def generate(self) -> str:
        """Generate Snowflake ID."""
        with self.lock:
            timestamp = self._current_timestamp()
            
            if timestamp < self.last_timestamp:
                raise Exception("Clock moved backwards!")
            
            if timestamp == self.last_timestamp:
                self.sequence = (self.sequence + 1) & 4095
                if self.sequence == 0:
                    timestamp = self._wait_next_millis(self.last_timestamp)
            else:
                self.sequence = 0
            
            self.last_timestamp = timestamp
            
            # Compose ID
            id_value = ((timestamp - self.EPOCH) << 22) | (self.machine_id << 12) | self.sequence
            
            return str(id_value)


# Exports
__all__ = [
    'PostId',
    'PostIdValidator',
    'PostIdFactory',
    'SnowflakeIdGenerator',
]
