"""API routes for SEO/GEO Framework."""

import uuid
from datetime import datetime, timezone
from typing import Dict, Any

from fastapi import APIRouter, HTTPException, BackgroundTasks

from .schemas import JobCreateRequest, JobResponse, JobStatusResponse, JobStatus

router = APIRouter()

# In-memory job storage (replace with database in production)
_jobs: Dict[str, Dict[str, Any]] = {}


def _generate_job_id() -> str:
    """Generate a unique job ID."""
    return f"job_{uuid.uuid4().hex[:12]}"


async def _process_job(job_id: str, request: JobCreateRequest) -> None:
    """Background task to process a job."""
    _jobs[job_id]["status"] = JobStatus.RUNNING
    _jobs[job_id]["updated_at"] = datetime.now(timezone.utc)
    
    try:
        # Simulate processing - replace with actual SEO/GEO pipeline
        import asyncio
        await asyncio.sleep(2)  # Simulate work
        
        _jobs[job_id]["status"] = JobStatus.COMPLETED
        _jobs[job_id]["progress"] = 100.0
        _jobs[job_id]["result"] = {
            "url": request.url,
            "keywords_processed": len(request.keywords),
            "output": "SEO/GEO processing completed"
        }
    except Exception as e:
        _jobs[job_id]["status"] = JobStatus.FAILED
        _jobs[job_id]["error"] = str(e)
    
    _jobs[job_id]["updated_at"] = datetime.now(timezone.utc)


@router.post("/jobs", response_model=JobResponse, status_code=201)
async def create_job(request: JobCreateRequest, background_tasks: BackgroundTasks) -> JobResponse:
    """
    Create a new SEO/GEO processing job.
    
    The job will be processed asynchronously in the background.
    """
    job_id = _generate_job_id()
    now = datetime.now(timezone.utc)
    
    _jobs[job_id] = {
        "job_id": job_id,
        "status": JobStatus.PENDING,
        "created_at": now,
        "updated_at": now,
        "request": request.dict(),
        "progress": 0.0,
        "result": None,
        "error": None
    }
    
    # Start background processing
    background_tasks.add_task(_process_job, job_id, request)
    
    return JobResponse(
        job_id=job_id,
        status=JobStatus.PENDING,
        created_at=now,
        message="Job created and queued for processing"
    )


@router.get("/jobs/{job_id}", response_model=JobStatusResponse)
async def get_job_status(job_id: str) -> JobStatusResponse:
    """
    Get the status and results of a job.
    
    Returns 404 if the job does not exist.
    """
    if job_id not in _jobs:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    
    job = _jobs[job_id]
    return JobStatusResponse(
        job_id=job["job_id"],
        status=job["status"],
        progress=job.get("progress"),
        result=job.get("result"),
        error=job.get("error"),
        created_at=job["created_at"],
        updated_at=job.get("updated_at")
    )


@router.get("/jobs", response_model=list)
async def list_jobs() -> list:
    """
    List all jobs and their statuses.
    """
    return [
        {
            "job_id": job["job_id"],
            "status": job["status"],
            "created_at": job["created_at"],
            "progress": job.get("progress")
        }
        for job in _jobs.values()
    ]


@router.delete("/jobs/{job_id}", status_code=204)
async def cancel_job(job_id: str) -> None:
    """
    Cancel a pending or running job.
    
    Returns 404 if the job does not exist.
    """
    if job_id not in _jobs:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    
    job = _jobs[job_id]
    if job["status"] in [JobStatus.PENDING, JobStatus.RUNNING]:
        job["status"] = JobStatus.CANCELLED
        job["updated_at"] = datetime.now(timezone.utc)
