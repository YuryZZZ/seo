"""
SEO/GEO Practitioner OS - Database Manager

Manages SQLite database for execution runs, quality scores, and traces.
"""

import sqlite3
import json
import os
from datetime import datetime
from typing import Dict, List, Any, Optional
from dataclasses import dataclass
import uuid


@dataclass
class RunRecord:
    """Record of a practitioner run."""
    run_id: str
    status: str
    input_data: Dict[str, Any]
    output_data: Optional[Dict[str, Any]] = None
    execution_state: Optional[Dict[str, Any]] = None
    quality_scorecard: Optional[Dict[str, Any]] = None
    validation_summary: Optional[Dict[str, Any]] = None
    errors: List[str] = None
    
    def __post_init__(self):
        if self.errors is None:
            self.errors = []


class PractitionerDatabase:
    """Database manager for Practitioner OS."""
    
    def __init__(self, db_path: str = None):
        if db_path is None:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            db_dir = os.path.join(base_dir, "database")
            os.makedirs(db_dir, exist_ok=True)
            db_path = os.path.join(db_dir, "practitioner.db")
        
        self.db_path = db_path
        self._create_tables()
    
    def _get_connection(self) -> sqlite3.Connection:
        """Get database connection."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn
    
    def _create_tables(self):
        """Create all tables."""
        conn = self._get_connection()
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS practitioner_runs (
                run_id TEXT PRIMARY KEY,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                status TEXT DEFAULT 'pending',
                input_data TEXT,
                output_data TEXT,
                execution_state TEXT,
                quality_scorecard TEXT,
                validation_summary TEXT,
                errors TEXT
            );
            
            CREATE TABLE IF NOT EXISTS practitioner_steps (
                step_id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                step_number INTEGER NOT NULL,
                status TEXT DEFAULT 'pending',
                started_at TIMESTAMP,
                completed_at TIMESTAMP,
                output_data TEXT,
                gate_result TEXT,
                retry_count INTEGER DEFAULT 0,
                error_message TEXT,
                FOREIGN KEY (run_id) REFERENCES practitioner_runs(run_id)
            );
            
            CREATE TABLE IF NOT EXISTS practitioner_gates (
                gate_id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                step_number INTEGER NOT NULL,
                gate_name TEXT NOT NULL,
                passed INTEGER DEFAULT 0,
                errors TEXT,
                warnings TEXT,
                validated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (run_id) REFERENCES practitioner_runs(run_id)
            );
            
            CREATE TABLE IF NOT EXISTS practitioner_quality_scores (
                score_id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                practitioner_authenticity_score REAL,
                information_gain_score REAL,
                eeat_score REAL,
                natural_language_score REAL,
                seo_geo_score REAL,
                visual_consistency_score REAL,
                overall_score REAL,
                threshold_failures TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (run_id) REFERENCES practitioner_runs(run_id)
            );
            
            CREATE INDEX IF NOT EXISTS idx_runs_status ON practitioner_runs(status);
            CREATE INDEX IF NOT EXISTS idx_steps_run ON practitioner_steps(run_id);
            CREATE INDEX IF NOT EXISTS idx_gates_run ON practitioner_gates(run_id);
            CREATE INDEX IF NOT EXISTS idx_quality_run ON practitioner_quality_scores(run_id);
        """)
        conn.commit()
        conn.close()
    
    def create_run(self, input_data: Dict[str, Any]) -> str:
        """Create a new run and return run_id."""
        run_id = f"run_{uuid.uuid4().hex[:8]}"
        conn = self._get_connection()
        conn.execute(
            """INSERT INTO practitioner_runs 
               (run_id, status, input_data, errors)
               VALUES (?, 'pending', ?, '[]')""",
            (run_id, json.dumps(input_data))
        )
        conn.commit()
        conn.close()
        return run_id
    
    def update_run_status(self, run_id: str, status: str) -> bool:
        """Update run status."""
        conn = self._get_connection()
        conn.execute(
            "UPDATE practitioner_runs SET status = ? WHERE run_id = ?",
            (status, run_id)
        )
        conn.commit()
        conn.close()
        return True
    
    def complete_run(self, run_id: str, output_data: Dict[str, Any],
                     execution_state: Dict[str, Any],
                     quality_scorecard: Dict[str, Any],
                     validation_summary: Dict[str, Any]) -> bool:
        """Mark run as completed with all outputs."""
        conn = self._get_connection()
        conn.execute(
            """UPDATE practitioner_runs 
               SET status = 'completed',
                   output_data = ?,
                   execution_state = ?,
                   quality_scorecard = ?,
                   validation_summary = ?
               WHERE run_id = ?""",
            (
                json.dumps(output_data),
                json.dumps(execution_state),
                json.dumps(quality_scorecard),
                json.dumps(validation_summary),
                run_id
            )
        )
        conn.commit()
        conn.close()
        return True
    
    def fail_run(self, run_id: str, errors: List[str]) -> bool:
        """Mark run as failed with errors."""
        conn = self._get_connection()
        conn.execute(
            """UPDATE practitioner_runs 
               SET status = 'failed', errors = ?
               WHERE run_id = ?""",
            (json.dumps(errors), run_id)
        )
        conn.commit()
        conn.close()
        return True
    
    def get_run(self, run_id: str) -> Optional[RunRecord]:
        """Get run by ID."""
        conn = self._get_connection()
        row = conn.execute(
            "SELECT * FROM practitioner_runs WHERE run_id = ?",
            (run_id,)
        ).fetchone()
        conn.close()
        
        if row:
            return RunRecord(
                run_id=row['run_id'],
                status=row['status'],
                input_data=json.loads(row['input_data']) if row['input_data'] else {},
                output_data=json.loads(row['output_data']) if row['output_data'] else None,
                execution_state=json.loads(row['execution_state']) if row['execution_state'] else None,
                quality_scorecard=json.loads(row['quality_scorecard']) if row['quality_scorecard'] else None,
                validation_summary=json.loads(row['validation_summary']) if row['validation_summary'] else None,
                errors=json.loads(row['errors']) if row['errors'] else []
            )
        return None
    
    def log_step(self, run_id: str, step_number: int, status: str,
                 output_data: Dict[str, Any] = None,
                 gate_result: Dict[str, Any] = None,
                 error_message: str = None) -> int:
        """Log a step execution."""
        conn = self._get_connection()
        cursor = conn.execute(
            """INSERT INTO practitioner_steps 
               (run_id, step_number, status, started_at, completed_at, 
                output_data, gate_result, error_message)
               VALUES (?, ?, ?, datetime('now'), datetime('now'), ?, ?, ?)""",
            (
                run_id, step_number, status,
                json.dumps(output_data) if output_data else None,
                json.dumps(gate_result) if gate_result else None,
                error_message
            )
        )
        step_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return step_id
    
    def log_gate(self, run_id: str, step_number: int, gate_name: str,
                 passed: bool, errors: List[str] = None, 
                 warnings: List[str] = None) -> int:
        """Log a gate validation."""
        conn = self._get_connection()
        cursor = conn.execute(
            """INSERT INTO practitioner_gates 
               (run_id, step_number, gate_name, passed, errors, warnings)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                run_id, step_number, gate_name, 
                1 if passed else 0,
                json.dumps(errors or []),
                json.dumps(warnings or [])
            )
        )
        gate_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return gate_id
    
    def log_quality_scores(self, run_id: str, scorecard: Dict[str, float]) -> int:
        """Log quality scores."""
        overall = sum(scorecard.values()) / len(scorecard) if scorecard else 0
        
        conn = self._get_connection()
        cursor = conn.execute(
            """INSERT INTO practitioner_quality_scores 
               (run_id, practitioner_authenticity_score, information_gain_score,
                eeat_score, natural_language_score, seo_geo_score,
                visual_consistency_score, overall_score)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                run_id,
                scorecard.get('practitioner_authenticity_score', 0),
                scorecard.get('information_gain_score', 0),
                scorecard.get('eeat_score', 0),
                scorecard.get('natural_language_score', 0),
                scorecard.get('seo_geo_score', 0),
                scorecard.get('visual_consistency_score', 0),
                overall
            )
        )
        score_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return score_id
    
    def list_runs(self, status: str = None, limit: int = 50) -> List[RunRecord]:
        """List runs, optionally filtered by status."""
        conn = self._get_connection()
        
        if status:
            rows = conn.execute(
                """SELECT * FROM practitioner_runs 
                   WHERE status = ? ORDER BY created_at DESC LIMIT ?""",
                (status, limit)
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT * FROM practitioner_runs 
                   ORDER BY created_at DESC LIMIT ?""",
                (limit,)
            ).fetchall()
        
        conn.close()
        
        runs = []
        for row in rows:
            runs.append(RunRecord(
                run_id=row['run_id'],
                status=row['status'],
                input_data=json.loads(row['input_data']) if row['input_data'] else {},
                output_data=json.loads(row['output_data']) if row['output_data'] else None,
                execution_state=json.loads(row['execution_state']) if row['execution_state'] else None,
                quality_scorecard=json.loads(row['quality_scorecard']) if row['quality_scorecard'] else None,
                validation_summary=json.loads(row['validation_summary']) if row['validation_summary'] else None,
                errors=json.loads(row['errors']) if row['errors'] else []
            ))
        return runs
    
    def get_stats(self) -> Dict[str, Any]:
        """Get aggregate statistics."""
        conn = self._get_connection()
        
        total = conn.execute("SELECT COUNT(*) FROM practitioner_runs").fetchone()[0]
        completed = conn.execute(
            "SELECT COUNT(*) FROM practitioner_runs WHERE status = 'completed'"
        ).fetchone()[0]
        failed = conn.execute(
            "SELECT COUNT(*) FROM practitioner_runs WHERE status = 'failed'"
        ).fetchone()[0]
        
        avg_row = conn.execute(
            """SELECT 
                AVG(practitioner_authenticity_score) as auth,
                AVG(information_gain_score) as info,
                AVG(eeat_score) as eeat,
                AVG(overall_score) as overall
               FROM practitioner_quality_scores"""
        ).fetchone()
        
        conn.close()
        
        return {
            "total_runs": total,
            "completed_runs": completed,
            "failed_runs": failed,
            "success_rate": completed / total if total > 0 else 0,
            "average_scores": {
                "practitioner_authenticity": avg_row['auth'] or 0,
                "information_gain": avg_row['info'] or 0,
                "eeat": avg_row['eeat'] or 0,
                "overall": avg_row['overall'] or 0
            }
        }
