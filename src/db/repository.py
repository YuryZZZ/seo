import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from typing import List, Optional
from datetime import datetime, timezone

from .models import RowModel, BatchModel, Base


class Repository:
    """SQLite-backed persistence layer for SEO/GEO framework rows and batches."""

    def __init__(self, db_path: str = '.ai/seo_geo.db'):
        # Ensure parent directory exists
        db_dir = os.path.dirname(db_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)

        self.db_path = db_path
        self.engine = create_engine(
            f'sqlite:///{db_path}',
            connect_args={'check_same_thread': False}
        )
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)

    # ------------------------------------------------------------------
    # Row operations
    # ------------------------------------------------------------------

    def save_row(self, post_id: str, payload: dict) -> RowModel:
        """Insert a new row or update payload if post_id already exists."""
        session = self.Session()
        try:
            existing = session.query(RowModel).filter(RowModel.post_id == post_id).first()
            if existing:
                existing.payload = payload
                existing.updated_at = datetime.now(timezone.utc)
                session.commit()
                session.refresh(existing)
                return existing
            row = RowModel(post_id=post_id, payload=payload)
            session.add(row)
            session.commit()
            session.refresh(row)
            return row
        finally:
            session.close()

    def get_row_by_post_id(self, post_id: str) -> Optional[RowModel]:
        session = self.Session()
        try:
            return session.query(RowModel).filter(RowModel.post_id == post_id).first()
        finally:
            session.close()

    def get_row_by_id(self, row_id: int) -> Optional[RowModel]:
        session = self.Session()
        try:
            return session.query(RowModel).filter(RowModel.id == row_id).first()
        finally:
            session.close()

    def get_pending_rows(self, limit: int = 100) -> List[RowModel]:
        """Return rows with status 'pending' or 'failed', up to limit."""
        session = self.Session()
        try:
            rows = (
                session.query(RowModel)
                .filter(RowModel.status.in_(['pending', 'failed']))
                .limit(limit)
                .all()
            )
            # Detach from session so callers can use objects after close
            session.expunge_all()
            return rows
        finally:
            session.close()

    def get_rows_by_status(self, status: str, limit: int = 100) -> List[RowModel]:
        session = self.Session()
        try:
            rows = (
                session.query(RowModel)
                .filter(RowModel.status == status)
                .limit(limit)
                .all()
            )
            session.expunge_all()
            return rows
        finally:
            session.close()

    def update_status(
        self,
        row_id: int,
        status: str,
        result: dict = None,
        error: str = None,
    ) -> bool:
        """Update row status, optional result payload, and optional error message."""
        session = self.Session()
        try:
            row = session.query(RowModel).filter(RowModel.id == row_id).first()
            if not row:
                return False
            row.status = status
            row.updated_at = datetime.now(timezone.utc)
            if result is not None:
                row.result = result
            if error is not None:
                row.error_message = error
            session.commit()
            return True
        finally:
            session.close()

    def count_by_status(self, status: str) -> int:
        session = self.Session()
        try:
            return session.query(RowModel).filter(RowModel.status == status).count()
        finally:
            session.close()

    # ------------------------------------------------------------------
    # Batch operations
    # ------------------------------------------------------------------

    def create_batch(self, name: str, total_rows: int = 0) -> BatchModel:
        session = self.Session()
        try:
            batch = BatchModel(name=name, total_rows=total_rows)
            session.add(batch)
            session.commit()
            session.refresh(batch)
            return batch
        finally:
            session.close()

    def get_batch(self, batch_id: int) -> Optional[BatchModel]:
        session = self.Session()
        try:
            return session.query(BatchModel).filter(BatchModel.id == batch_id).first()
        finally:
            session.close()

    def update_batch(
        self,
        batch_id: int,
        status: str = None,
        processed_rows: int = None,
        failed_rows: int = None,
    ) -> bool:
        session = self.Session()
        try:
            batch = session.query(BatchModel).filter(BatchModel.id == batch_id).first()
            if not batch:
                return False
            if status is not None:
                batch.status = status
            if processed_rows is not None:
                batch.processed_rows = processed_rows
            if failed_rows is not None:
                batch.failed_rows = failed_rows
            batch.updated_at = datetime.now(timezone.utc)
            session.commit()
            return True
        finally:
            session.close()

    def list_batches(self, limit: int = 50) -> List[BatchModel]:
        session = self.Session()
        try:
            batches = (
                session.query(BatchModel)
                .order_by(BatchModel.created_at.desc())
                .limit(limit)
                .all()
            )
            session.expunge_all()
            return batches
        finally:
            session.close()
