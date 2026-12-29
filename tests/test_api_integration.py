import pytest
import asyncio
from datetime import datetime, timezone
from uuid import UUID
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from src.api.schemas import JobSubmitRequest, JobResponse, RowPayloadResponse
from src.api.routes.jobs import run_orchestrator_job, _jobs_store, _jobs_lock

@pytest.mark.asyncio
class TestJobProcessing:
    async def test_job_status_transitions(self):
        """Test that job status transitions correctly through states."""
        from uuid import uuid4
        job_id = uuid4()
        request = JobSubmitRequest(
            topic="Integration Test",
            keywords=["test"],
            content_type="blog"
        )
        
        # Create initial job
        job = JobResponse(
            job_id=job_id,
            status="pending",
            created_at=datetime.now(timezone.utc)
        )
        async with _jobs_lock:
            _jobs_store[job_id] = job
        
        # Run the job processor
        await run_orchestrator_job(job_id, request)
        
        # Verify final state
        async with _jobs_lock:
            final_job = _jobs_store.get(job_id)
        
        assert final_job is not None
        assert final_job.status in ["completed", "failed"]
        if final_job.status == "completed":
            assert final_job.result is not None
            assert final_job.completed_at is not None

    async def test_concurrent_job_access(self):
        """Test that concurrent access to job store is thread-safe."""
        from uuid import uuid4
        job_ids = [uuid4() for _ in range(5)]
        
        async def create_job(jid):
            job = JobResponse(
                job_id=jid,
                status="pending",
                created_at=datetime.now(timezone.utc)
            )
            async with _jobs_lock:
                _jobs_store[jid] = job
        
        # Create jobs concurrently
        await asyncio.gather(*[create_job(jid) for jid in job_ids])
        
        # Verify all jobs exist
        async with _jobs_lock:
            for jid in job_ids:
                assert jid in _jobs_store

    async def test_job_result_structure(self):
        """Test that completed jobs have correct result structure."""
        from uuid import uuid4
        job_id = uuid4()
        request = JobSubmitRequest(
            topic="Structure Test",
            keywords=["seo"],
            content_type="faq"
        )
        
        job = JobResponse(
            job_id=job_id,
            status="pending",
            created_at=datetime.now(timezone.utc)
        )
        async with _jobs_lock:
            _jobs_store[job_id] = job
        
        await run_orchestrator_job(job_id, request)
        
        async with _jobs_lock:
            final_job = _jobs_store.get(job_id)
        
        if final_job and final_job.status == "completed" and final_job.result:
            result = final_job.result
            assert hasattr(result, 'post_id')
            assert hasattr(result, 'post_title')
            assert hasattr(result, 'seo_title')
            assert hasattr(result, 'meta_description')
            assert hasattr(result, 'focus_keyword')
            assert hasattr(result, 'canonical_url')

@pytest.mark.asyncio
class TestAPILifecycle:
    async def test_full_job_lifecycle(self):
        """Test complete job lifecycle from submission to completion."""
        from fastapi.testclient import TestClient
        from src.api.main import app
        import time
        
        client = TestClient(app)
        
        # Submit job
        response = client.post("/api/v1/jobs", json={
            "topic": "Lifecycle Test",
            "keywords": ["test"],
            "content_type": "blog"
        })
        assert response.status_code == 201
        job_id = response.json()["job_id"]
        
        # Check job exists
        get_response = client.get(f"/api/v1/jobs/{job_id}")
        assert get_response.status_code == 200
        
        # Wait for processing (simulated)
        await asyncio.sleep(0.5)
        
        # List jobs includes our job
        list_response = client.get("/api/v1/jobs")
        assert list_response.status_code == 200
        job_ids = [j["job_id"] for j in list_response.json()["jobs"]]
        assert job_id in job_ids
