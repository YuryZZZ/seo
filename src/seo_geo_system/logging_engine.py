"""
SEO/GEO Complete System - Logging & Recording Engine

Comprehensive logging for:
- System operations
- Research activities
- Content generation
- Quality metrics
- Improvements tracking
- Development progress
"""

import json
import sqlite3
import os
import logging
from datetime import datetime, timezone
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field, asdict
from enum import Enum
import uuid
import traceback


class LogLevel(str, Enum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class LogCategory(str, Enum):
    SYSTEM = "system"
    RESEARCH = "research"
    CONTENT = "content"
    QUALITY = "quality"
    IMPROVEMENT = "improvement"
    DEVELOPMENT = "development"
    ERROR = "error"
    PERFORMANCE = "performance"


@dataclass
class LogEntry:
    """Single log entry."""
    log_id: str
    timestamp: str
    level: LogLevel
    category: LogCategory
    message: str
    details: Dict[str, Any] = field(default_factory=dict)
    duration_ms: Optional[int] = None
    run_id: Optional[str] = None
    agent: Optional[str] = None
    file_path: Optional[str] = None
    stack_trace: Optional[str] = None


@dataclass
class ImprovementRecord:
    """Record of a system improvement."""
    improvement_id: str
    timestamp: str
    category: str  # performance, quality, feature, bugfix, documentation
    title: str
    description: str
    before_state: Dict[str, Any] = field(default_factory=dict)
    after_state: Dict[str, Any] = field(default_factory=dict)
    impact_score: float = 0.0
    status: str = "proposed"  # proposed, in_progress, completed, verified
    verified_at: Optional[str] = None
    verified_by: Optional[str] = None


@dataclass
class DevelopmentRecord:
    """Record of development progress."""
    dev_id: str
    timestamp: str
    feature_name: str
    description: str
    files_modified: List[str] = field(default_factory=list)
    files_created: List[str] = field(default_factory=list)
    tests_passed: int = 0
    tests_failed: int = 0
    lines_added: int = 0
    lines_removed: int = 0
    status: str = "in_progress"  # started, in_progress, completed, deployed
    version: str = ""


@dataclass
class PerformanceMetric:
    """Performance metric record."""
    metric_id: str
    timestamp: str
    metric_name: str
    value: float
    unit: str
    context: Dict[str, Any] = field(default_factory=dict)
    baseline: Optional[float] = None
    improvement_pct: Optional[float] = None


class LoggingEngine:
    """Comprehensive logging engine."""
    
    def __init__(self, db_path: str = None, log_dir: str = None):
        if db_path is None:
            base = os.path.dirname(__file__)
            db_path = os.path.join(base, "..", "..", "logs", "seo_geo_logs.db")
        
        if log_dir is None:
            log_dir = os.path.join(os.path.dirname(db_path), "files")
        
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        os.makedirs(log_dir, exist_ok=True)
        
        self.db_path = db_path
        self.log_dir = log_dir
        self._create_tables()
        
        # Python logging setup
        self._setup_python_logging()
    
    def _get_conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn
    
    def _create_tables(self):
        conn = self._get_conn()
        conn.executescript("""
            -- Main logs table
            CREATE TABLE IF NOT EXISTS logs (
                log_id TEXT PRIMARY KEY,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                level TEXT NOT NULL,
                category TEXT NOT NULL,
                message TEXT NOT NULL,
                details TEXT,
                duration_ms INTEGER,
                run_id TEXT,
                agent TEXT,
                file_path TEXT,
                stack_trace TEXT
            );
            
            -- Improvements tracking
            CREATE TABLE IF NOT EXISTS improvements (
                improvement_id TEXT PRIMARY KEY,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                category TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT,
                before_state TEXT,
                after_state TEXT,
                impact_score REAL DEFAULT 0,
                status TEXT DEFAULT 'proposed',
                verified_at TIMESTAMP,
                verified_by TEXT
            );
            
            -- Development progress
            CREATE TABLE IF NOT EXISTS developments (
                dev_id TEXT PRIMARY KEY,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                feature_name TEXT NOT NULL,
                description TEXT,
                files_modified TEXT,
                files_created TEXT,
                tests_passed INTEGER DEFAULT 0,
                tests_failed INTEGER DEFAULT 0,
                lines_added INTEGER DEFAULT 0,
                lines_removed INTEGER DEFAULT 0,
                status TEXT DEFAULT 'in_progress',
                version TEXT
            );
            
            -- Performance metrics
            CREATE TABLE IF NOT EXISTS metrics (
                metric_id TEXT PRIMARY KEY,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                metric_name TEXT NOT NULL,
                value REAL NOT NULL,
                unit TEXT,
                context TEXT,
                baseline REAL,
                improvement_pct REAL
            );
            
            -- Run tracking
            CREATE TABLE IF NOT EXISTS runs (
                run_id TEXT PRIMARY KEY,
                started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                completed_at TIMESTAMP,
                status TEXT DEFAULT 'running',
                total_operations INTEGER DEFAULT 0,
                successful_operations INTEGER DEFAULT 0,
                failed_operations INTEGER DEFAULT 0,
                summary TEXT
            );
            
            -- Error tracking
            CREATE TABLE IF NOT EXISTS errors (
                error_id TEXT PRIMARY KEY,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                error_type TEXT,
                error_message TEXT,
                stack_trace TEXT,
                context TEXT,
                resolved INTEGER DEFAULT 0,
                resolved_at TIMESTAMP,
                resolution TEXT
            );
            
            -- Indexes
            CREATE INDEX IF NOT EXISTS idx_logs_timestamp ON logs(timestamp);
            CREATE INDEX IF NOT EXISTS idx_logs_level ON logs(level);
            CREATE INDEX IF NOT EXISTS idx_logs_category ON logs(category);
            CREATE INDEX IF NOT EXISTS idx_logs_run ON logs(run_id);
            CREATE INDEX IF NOT EXISTS idx_improvements_status ON improvements(status);
            CREATE INDEX IF NOT EXISTS idx_metrics_name ON metrics(metric_name);
            CREATE INDEX IF NOT EXISTS idx_errors_resolved ON errors(resolved);
        """)
        conn.commit()
        conn.close()
    
    def _setup_python_logging(self):
        """Setup Python logging to also write to files."""
        log_file = os.path.join(self.log_dir, f"system_{datetime.now(timezone.utc).strftime('%Y%m%d')}.log")
        
        self.logger = logging.getLogger('seo_geo_system')
        self.logger.setLevel(logging.DEBUG)
        
        # File handler
        fh = logging.FileHandler(log_file)
        fh.setLevel(logging.DEBUG)
        
        # Console handler
        ch = logging.StreamHandler()
        ch.setLevel(logging.INFO)
        
        # Formatter
        formatter = logging.Formatter(
            '%(asctime)s - %(levelname)s - %(category)s - %(message)s'
        )
        fh.setFormatter(formatter)
        ch.setFormatter(formatter)
        
        self.logger.addHandler(fh)
        self.logger.addHandler(ch)
    
    # =========================================================================
    # LOGGING METHODS
    # =========================================================================
    
    def log(self, level: LogLevel, category: LogCategory, message: str,
            details: Dict = None, duration_ms: int = None, run_id: str = None,
            agent: str = None, file_path: str = None) -> str:
        """Log an entry."""
        log_id = f"log_{uuid.uuid4().hex[:12]}"
        timestamp = datetime.now(timezone.utc).isoformat()
        
        conn = self._get_conn()
        try:
            conn.execute("""
                INSERT INTO logs (log_id, timestamp, level, category, message, 
                                  details, duration_ms, run_id, agent, file_path)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (log_id, timestamp, level.value, category.value, message,
                  json.dumps(details or {}), duration_ms, run_id, agent, file_path))
            conn.commit()
        finally:
            conn.close()
        
        # Also log to Python logger
        self.logger.log(
            getattr(logging, level.value),
            message,
            extra={'category': category.value}
        )
        
        return log_id
    
    def debug(self, category: LogCategory, message: str, **kwargs):
        return self.log(LogLevel.DEBUG, category, message, **kwargs)
    
    def info(self, category: LogCategory, message: str, **kwargs):
        return self.log(LogLevel.INFO, category, message, **kwargs)
    
    def warning(self, category: LogCategory, message: str, **kwargs):
        return self.log(LogLevel.WARNING, category, message, **kwargs)
    
    def error(self, category: LogCategory, message: str, **kwargs):
        return self.log(LogLevel.ERROR, category, message, **kwargs)
    
    def critical(self, category: LogCategory, message: str, **kwargs):
        return self.log(LogLevel.CRITICAL, category, message, **kwargs)
    
    def log_exception(self, category: LogCategory, message: str, 
                      exception: Exception, **kwargs):
        """Log an exception with stack trace."""
        kwargs['details'] = {
            'exception_type': type(exception).__name__,
            'exception_message': str(exception),
            **kwargs.get('details', {})
        }
        kwargs['stack_trace'] = traceback.format_exc()
        return self.log(LogLevel.ERROR, category, message, **kwargs)
    
    # =========================================================================
    # RUN TRACKING
    # =========================================================================
    
    def start_run(self, run_id: str = None) -> str:
        """Start tracking a run."""
        run_id = run_id or f"run_{uuid.uuid4().hex[:8]}"
        
        conn = self._get_conn()
        try:
            conn.execute("""
                INSERT INTO runs (run_id, status)
                VALUES (?, 'running')
            """, (run_id,))
            conn.commit()
        finally:
            conn.close()
        
        self.info(LogCategory.SYSTEM, f"Run started: {run_id}", run_id=run_id)
        return run_id
    
    def complete_run(self, run_id: str, summary: Dict = None, 
                     success: bool = True) -> None:
        """Complete a run."""
        status = "completed" if success else "failed"
        
        conn = self._get_conn()
        try:
            conn.execute("""
                UPDATE runs 
                SET completed_at = ?, status = ?, summary = ?
                WHERE run_id = ?
            """, (datetime.now(timezone.utc).isoformat(), status, 
                  json.dumps(summary or {}), run_id))
            conn.commit()
        finally:
            conn.close()
        
        self.info(LogCategory.SYSTEM, f"Run completed: {run_id} ({status})", 
                  run_id=run_id, details=summary)
    
    def track_operation(self, run_id: str, success: bool):
        """Track an operation within a run."""
        conn = self._get_conn()
        try:
            if success:
                conn.execute("""
                    UPDATE runs 
                    SET total_operations = total_operations + 1,
                        successful_operations = successful_operations + 1
                    WHERE run_id = ?
                """, (run_id,))
            else:
                conn.execute("""
                    UPDATE runs 
                    SET total_operations = total_operations + 1,
                        failed_operations = failed_operations + 1
                    WHERE run_id = ?
                """, (run_id,))
            conn.commit()
        finally:
            conn.close()
    
    # =========================================================================
    # IMPROVEMENT TRACKING
    # =========================================================================
    
    def propose_improvement(self, category: str, title: str, description: str,
                           before_state: Dict = None) -> str:
        """Propose a system improvement."""
        improvement_id = f"imp_{uuid.uuid4().hex[:8]}"
        
        conn = self._get_conn()
        try:
            conn.execute("""
                INSERT INTO improvements 
                (improvement_id, category, title, description, before_state, status)
                VALUES (?, ?, ?, ?, ?, 'proposed')
            """, (improvement_id, category, title, description,
                  json.dumps(before_state or {})))
            conn.commit()
        finally:
            conn.close()
        
        self.info(LogCategory.IMPROVEMENT, f"Improvement proposed: {title}",
                  details={"improvement_id": improvement_id, "category": category})
        return improvement_id
    
    def start_improvement(self, improvement_id: str) -> None:
        """Mark improvement as in progress."""
        conn = self._get_conn()
        try:
            conn.execute("""
                UPDATE improvements SET status = 'in_progress'
                WHERE improvement_id = ?
            """, (improvement_id,))
            conn.commit()
        finally:
            conn.close()
        
        self.info(LogCategory.IMPROVEMENT, f"Improvement started: {improvement_id}")
    
    def complete_improvement(self, improvement_id: str, after_state: Dict,
                            impact_score: float = 0.0) -> None:
        """Mark improvement as completed."""
        conn = self._get_conn()
        try:
            conn.execute("""
                UPDATE improvements 
                SET status = 'completed', after_state = ?, impact_score = ?
                WHERE improvement_id = ?
            """, (json.dumps(after_state), impact_score, improvement_id))
            conn.commit()
        finally:
            conn.close()
        
        self.info(LogCategory.IMPROVEMENT, 
                  f"Improvement completed: {improvement_id} (impact: {impact_score})")
    
    def verify_improvement(self, improvement_id: str, verified_by: str) -> None:
        """Verify an improvement."""
        conn = self._get_conn()
        try:
            conn.execute("""
                UPDATE improvements 
                SET status = 'verified', verified_at = ?, verified_by = ?
                WHERE improvement_id = ?
            """, (datetime.now(timezone.utc).isoformat(), verified_by, improvement_id))
            conn.commit()
        finally:
            conn.close()
        
        self.info(LogCategory.IMPROVEMENT, 
                  f"Improvement verified: {improvement_id} by {verified_by}")
    
    # =========================================================================
    # DEVELOPMENT TRACKING
    # =========================================================================
    
    def start_development(self, feature_name: str, description: str,
                         version: str = "") -> str:
        """Start tracking development."""
        dev_id = f"dev_{uuid.uuid4().hex[:8]}"
        
        conn = self._get_conn()
        try:
            conn.execute("""
                INSERT INTO developments 
                (dev_id, feature_name, description, status, version)
                VALUES (?, ?, ?, 'started', ?)
            """, (dev_id, feature_name, description, version))
            conn.commit()
        finally:
            conn.close()
        
        self.info(LogCategory.DEVELOPMENT, 
                  f"Development started: {feature_name}",
                  details={"dev_id": dev_id, "version": version})
        return dev_id
    
    def update_development(self, dev_id: str, files_modified: List = None,
                          files_created: List = None, tests_passed: int = 0,
                          tests_failed: int = 0, lines_added: int = 0,
                          lines_removed: int = 0) -> None:
        """Update development progress."""
        conn = self._get_conn()
        try:
            conn.execute("""
                UPDATE developments SET
                    files_modified = ?,
                    files_created = ?,
                    tests_passed = tests_passed + ?,
                    tests_failed = tests_failed + ?,
                    lines_added = lines_added + ?,
                    lines_removed = lines_removed + ?,
                    status = 'in_progress'
                WHERE dev_id = ?
            """, (json.dumps(files_modified or []), json.dumps(files_created or []),
                  tests_passed, tests_failed, lines_added, lines_removed, dev_id))
            conn.commit()
        finally:
            conn.close()
    
    def complete_development(self, dev_id: str, status: str = "completed") -> None:
        """Complete development."""
        conn = self._get_conn()
        try:
            conn.execute("""
                UPDATE developments SET status = ?
                WHERE dev_id = ?
            """, (status, dev_id))
            conn.commit()
        finally:
            conn.close()
        
        self.info(LogCategory.DEVELOPMENT, f"Development completed: {dev_id} ({status})")
    
    # =========================================================================
    # PERFORMANCE METRICS
    # =========================================================================
    
    def record_metric(self, metric_name: str, value: float, unit: str = "",
                     context: Dict = None, baseline: float = None) -> str:
        """Record a performance metric."""
        metric_id = f"metric_{uuid.uuid4().hex[:8]}"
        
        improvement_pct = None
        if baseline is not None and baseline != 0:
            improvement_pct = ((value - baseline) / baseline) * 100
        
        conn = self._get_conn()
        try:
            conn.execute("""
                INSERT INTO metrics 
                (metric_id, metric_name, value, unit, context, baseline, improvement_pct)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (metric_id, metric_name, value, unit, json.dumps(context or {}),
                  baseline, improvement_pct))
            conn.commit()
        finally:
            conn.close()
        
        return metric_id
    
    # =========================================================================
    # ERROR TRACKING
    # =========================================================================
    
    def record_error(self, error_type: str, error_message: str,
                    stack_trace: str = None, context: Dict = None) -> str:
        """Record an error for tracking."""
        error_id = f"err_{uuid.uuid4().hex[:8]}"
        
        conn = self._get_conn()
        try:
            conn.execute("""
                INSERT INTO errors 
                (error_id, error_type, error_message, stack_trace, context)
                VALUES (?, ?, ?, ?, ?)
            """, (error_id, error_type, error_message, stack_trace,
                  json.dumps(context or {})))
            conn.commit()
        finally:
            conn.close()
        
        self.error(LogCategory.ERROR, f"Error recorded: {error_type}: {error_message}",
                   details={"error_id": error_id})
        return error_id
    
    def resolve_error(self, error_id: str, resolution: str) -> None:
        """Mark an error as resolved."""
        conn = self._get_conn()
        try:
            conn.execute("""
                UPDATE errors 
                SET resolved = 1, resolved_at = ?, resolution = ?
                WHERE error_id = ?
            """, (datetime.now(timezone.utc).isoformat(), resolution, error_id))
            conn.commit()
        finally:
            conn.close()
        
        self.info(LogCategory.SYSTEM, f"Error resolved: {error_id}")
    
    # =========================================================================
    # QUERIES
    # =========================================================================
    
    def get_logs(self, level: str = None, category: str = None,
                run_id: str = None, limit: int = 100) -> List[Dict]:
        """Get logs with filters."""
        conn = self._get_conn()
        try:
            query = "SELECT * FROM logs WHERE 1=1"
            params = []
            
            if level:
                query += " AND level = ?"; params.append(level)
            if category:
                query += " AND category = ?"; params.append(category)
            if run_id:
                query += " AND run_id = ?"; params.append(run_id)
            
            query += f" ORDER BY timestamp DESC LIMIT {limit}"
            
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()
    
    def get_improvements(self, status: str = None) -> List[Dict]:
        """Get improvements."""
        conn = self._get_conn()
        try:
            if status:
                rows = conn.execute(
                    "SELECT * FROM improvements WHERE status = ? ORDER BY timestamp DESC",
                    (status,)).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM improvements ORDER BY timestamp DESC").fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()
    
    def get_developments(self, status: str = None) -> List[Dict]:
        """Get developments."""
        conn = self._get_conn()
        try:
            if status:
                rows = conn.execute(
                    "SELECT * FROM developments WHERE status = ? ORDER BY timestamp DESC",
                    (status,)).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM developments ORDER BY timestamp DESC").fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()
    
    def get_metrics_summary(self, metric_name: str = None) -> Dict:
        """Get metrics summary."""
        conn = self._get_conn()
        try:
            if metric_name:
                rows = conn.execute(
                    "SELECT * FROM metrics WHERE metric_name = ? ORDER BY timestamp DESC LIMIT 100",
                    (metric_name,)).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM metrics ORDER BY timestamp DESC LIMIT 100").fetchall()
            
            metrics = [dict(r) for r in rows]
            
            # Group by metric name
            summary = {}
            for m in metrics:
                name = m['metric_name']
                if name not in summary:
                    summary[name] = {
                        'count': 0,
                        'latest': None,
                        'avg': 0,
                        'min': float('inf'),
                        'max': float('-inf')
                    }
                summary[name]['count'] += 1
                summary[name]['latest'] = m['value']
                summary[name]['avg'] = (
                    summary[name]['avg'] * (summary[name]['count'] - 1) + m['value']
                ) / summary[name]['count']
                summary[name]['min'] = min(summary[name]['min'], m['value'])
                summary[name]['max'] = max(summary[name]['max'], m['value'])
            
            return summary
        finally:
            conn.close()
    
    def get_run_summary(self, run_id: str) -> Dict:
        """Get summary of a run."""
        conn = self._get_conn()
        try:
            row = conn.execute(
                "SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            if row:
                return dict(row)
            return None
        finally:
            conn.close()
    
    def get_error_summary(self) -> Dict:
        """Get error summary."""
        conn = self._get_conn()
        try:
            total = conn.execute("SELECT COUNT(*) FROM errors").fetchone()[0]
            resolved = conn.execute(
                "SELECT COUNT(*) FROM errors WHERE resolved = 1").fetchone()[0]
            unresolved = total - resolved
            
            by_type = {}
            for row in conn.execute(
                "SELECT error_type, COUNT(*) as cnt FROM errors GROUP BY error_type"):
                by_type[row['error_type']] = row['cnt']
            
            return {
                'total': total,
                'resolved': resolved,
                'unresolved': unresolved,
                'by_type': by_type
            }
        finally:
            conn.close()
    
    # =========================================================================
    # EXPORT
    # =========================================================================
    
    def export_logs(self, filepath: str, run_id: str = None) -> bool:
        """Export logs to JSON."""
        data = {
            'export_date': datetime.now(timezone.utc).isoformat(),
            'logs': self.get_logs(run_id=run_id, limit=10000),
            'improvements': self.get_improvements(),
            'developments': self.get_developments(),
            'metrics': self.get_metrics_summary(),
            'errors': self.get_error_summary()
        }
        
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False, default=str)
            return True
        except Exception as e:
            self.error(LogCategory.ERROR, f"Export failed: {e}")
            return False


# Global logging engine instance
_logging_engine: Optional[LoggingEngine] = None


def get_logger() -> LoggingEngine:
    """Get the global logging engine."""
    global _logging_engine
    if _logging_engine is None:
        _logging_engine = LoggingEngine()
    return _logging_engine
