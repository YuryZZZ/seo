#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / ".ai" / "taskbus.db"


def main() -> None:
    parser = argparse.ArgumentParser(description="Release staged TaskBus tasks in priority order.")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--limit", type=int, default=25)
    parser.add_argument("--target-status", default="QUEUED")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    conn = sqlite3.connect(DB_PATH)
    try:
        rows = conn.execute(
            """
            SELECT task_id, status, priority
            FROM tasks
            WHERE run_id = ? AND status = 'STAGED'
            ORDER BY priority DESC, created_at ASC
            LIMIT ?
            """,
            (args.run_id, args.limit),
        ).fetchall()

        if not args.dry_run and rows:
            task_ids = [row[0] for row in rows]
            placeholders = ",".join(["?"] * len(task_ids))
            conn.execute(
                f"UPDATE tasks SET status = ?, updated_at = datetime('now') WHERE task_id IN ({placeholders})",
                [args.target_status, *task_ids],
            )
            conn.commit()

        print(json.dumps({
            "run_id": args.run_id,
            "selected": len(rows),
            "target_status": args.target_status,
            "dry_run": args.dry_run,
            "task_ids": [row[0] for row in rows],
        }, indent=2))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
