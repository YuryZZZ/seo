import os
import tempfile
import pytest
from datetime import datetime, timezone
from uuid import uuid4, UUID

from src.api.schemas import JobResponse, RowPayloadResponse
from src.api.job_store import (
    BaseJobStore,
    InMemoryJobStore,
    SQLiteJobStore,
    get_job_store,
    set_job_store,
    _coerce_uuid,
)


def _make_dummy_job(status: str = "pending", with_result: bool = False) -> JobResponse:
    job_id = uuid4()
    result = None
    if with_result:
        result = RowPayloadResponse(
            post_id=1,
            post_title="Test Title",
            post_content="Test Content",
            seo_title="SEO Title",
            meta_description="Meta Description",
            focus_keyword="keyword",
            canonical_url="https://example.com/test",
            url_slug="test",
            schema_type="Article",
            field_automations={"phase_0": {"status": "ok"}},
        )
    return JobResponse(
        job_id=job_id,
        status=status,
        created_at=datetime.now(timezone.utc),
        completed_at=datetime.now(timezone.utc) if with_result else None,
        result=result,
        error_message=None if status != "failed" else "Error executing job",
    )


class TestCoerceUUID:
    def test_coerce_uuid_from_uuid_and_str(self):
        uid = uuid4()
        assert _coerce_uuid(uid) == uid
        assert _coerce_uuid(str(uid)) == uid


class TestInMemoryJobStore:
    @pytest.fixture
    def store(self):
        s = InMemoryJobStore()
        s.clear()
        return s

    def test_add_and_get(self, store):
        job = _make_dummy_job(status="pending")
        store.add(job)

        fetched = store.get(job.job_id)
        assert fetched is not None
        assert fetched.job_id == job.job_id
        assert fetched.status == "pending"

        # Lookup by string representation of UUID
        fetched_by_str = store.get(str(job.job_id))
        assert fetched_by_str is not None
        assert fetched_by_str.job_id == job.job_id

    def test_get_nonexistent(self, store):
        assert store.get(uuid4()) is None

    def test_update_job(self, store):
        job = _make_dummy_job(status="pending")
        store.add(job)

        job.status = "completed"
        job.completed_at = datetime.now(timezone.utc)
        store.update(job)

        fetched = store.get(job.job_id)
        assert fetched.status == "completed"
        assert fetched.completed_at is not None

    def test_delete_job(self, store):
        job = _make_dummy_job()
        store.add(job)

        assert store.delete(job.job_id) is True
        assert store.get(job.job_id) is None
        # Second delete should return False
        assert store.delete(job.job_id) is False

    def test_count_and_list_with_filtering_and_pagination(self, store):
        j1 = _make_dummy_job(status="pending")
        j2 = _make_dummy_job(status="running")
        j3 = _make_dummy_job(status="completed")
        j4 = _make_dummy_job(status="completed")

        for j in [j1, j2, j3, j4]:
            store.add(j)

        assert store.count() == 4
        assert store.count(status="completed") == 2
        assert store.count(status="pending") == 1
        assert store.count(status="failed") == 0

        # Test pagination
        jobs_page = store.list(limit=2, offset=0)
        assert len(jobs_page) == 2

        # Test status filter in list
        completed_jobs = store.list(limit=10, offset=0, status="completed")
        assert len(completed_jobs) == 2
        for cj in completed_jobs:
            assert cj.status == "completed"

    def test_clear(self, store):
        store.add(_make_dummy_job())
        store.add(_make_dummy_job())
        assert store.count() == 2
        store.clear()
        assert store.count() == 0

    def test_dict_like_compatibility(self, store):
        job = _make_dummy_job()
        store[job.job_id] = job
        assert job.job_id in store
        assert store[job.job_id].job_id == job.job_id
        assert len(store) == 1
        assert len(store.values()) == 1

        del store[job.job_id]
        assert job.job_id not in store
        assert len(store) == 0

        with pytest.raises(KeyError):
            _ = store[job.job_id]

        with pytest.raises(KeyError):
            del store[job.job_id]


class TestSQLiteJobStore:
    @pytest.fixture
    def mem_store(self):
        s = SQLiteJobStore(db_path=":memory:")
        return s

    def test_sqlite_crud_and_deserialization(self, mem_store):
        job = _make_dummy_job(status="completed", with_result=True)
        mem_store.add(job)

        fetched = mem_store.get(job.job_id)
        assert fetched is not None
        assert fetched.job_id == job.job_id
        assert fetched.status == "completed"
        assert fetched.result is not None
        assert fetched.result.post_title == "Test Title"
        assert fetched.result.field_automations == {"phase_0": {"status": "ok"}}

        # Update
        job.status = "failed"
        job.error_message = "Test failure"
        mem_store.update(job)

        fetched_updated = mem_store.get(str(job.job_id))
        assert fetched_updated.status == "failed"
        assert fetched_updated.error_message == "Test failure"

        # Delete
        assert mem_store.delete(job.job_id) is True
        assert mem_store.get(job.job_id) is None
        assert mem_store.delete(job.job_id) is False

    def test_sqlite_persistence_across_instances(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "test_jobs.db")
            store1 = SQLiteJobStore(db_path=db_path)
            try:
                job1 = _make_dummy_job(status="pending")
                job2 = _make_dummy_job(status="completed", with_result=True)
                store1.add(job1)
                store1.add(job2)
                assert store1.count() == 2
            finally:
                store1.close()

            # Open fresh store instance pointing to same file
            store2 = SQLiteJobStore(db_path=db_path)
            try:
                assert store2.count() == 2
                fetched = store2.get(job2.job_id)
                assert fetched is not None
                assert fetched.status == "completed"
                assert fetched.result is not None
                assert fetched.result.post_title == "Test Title"

                # Filter in reloaded store
                completed = store2.list(status="completed")
                assert len(completed) == 1
                assert completed[0].job_id == job2.job_id

                store2.clear()
                assert store2.count() == 0
            finally:
                store2.close()

    def test_sqlite_dict_compatibility(self, mem_store):
        job = _make_dummy_job()
        mem_store[job.job_id] = job
        assert job.job_id in mem_store
        assert mem_store[job.job_id].job_id == job.job_id

        del mem_store[job.job_id]
        assert job.job_id not in mem_store


class TestJobStoreFactory:
    def test_factory_switching(self):
        mem = get_job_store(store_type="memory")
        assert isinstance(mem, InMemoryJobStore)

        sql = get_job_store(store_type="sqlite", db_path=":memory:")
        assert isinstance(sql, SQLiteJobStore)

        custom = InMemoryJobStore()
        set_job_store(custom)
        assert get_job_store() is custom
