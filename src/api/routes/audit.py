"""Audit and Content Quality Scorer API Routes (TASK-078).

Provides REST endpoints for evaluating on-page SEO, GEO (generative engine optimization),
readability, and Schema.org structured data compliance for raw drafts and completed jobs.
"""

import logging
from typing import Any, Dict
from uuid import UUID
from fastapi import APIRouter, HTTPException, Query

from src.api.schemas import (
    AuditReport,
    ContentAuditRequest,
)
from src.api.audit_engine import ContentAuditEngine
from src.api.job_store import get_job_store

logger = logging.getLogger("SEO_GEO_Framework.Routes.Audit")

router = APIRouter(prefix="/api/v1", tags=["audit"])


@router.post("/audit/content", response_model=AuditReport, status_code=200)
async def audit_content_draft(request: ContentAuditRequest) -> AuditReport:
    """Run full multi-dimensional SEO, GEO, readability, and Schema.org audit on arbitrary content."""
    try:
        report = ContentAuditEngine.audit_content(request)
        return report
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to audit content: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Internal audit error.")


@router.get("/jobs/{job_id}/audit", response_model=AuditReport, status_code=200)
async def audit_job_result(job_id: UUID) -> AuditReport:
    """Run full quality audit on the generated results of a completed background job."""
    store = get_job_store()
    job = store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

    status = job.status if hasattr(job, "status") else job.get("status")
    result = job.result if hasattr(job, "result") else job.get("result")

    if status != "completed" or not result:
        raise HTTPException(
            status_code=400,
            detail=f"Job {job_id} is '{status}' and does not have completed result data to audit",
        )

    try:
        report = ContentAuditEngine.audit_job(job)
        return report
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Internal audit error for job %s: %s", job_id, e, exc_info=True)
        raise HTTPException(status_code=500, detail="Internal audit error.")


@router.get("/audit/rules", status_code=200)
async def get_audit_rules_catalog() -> Dict[str, Any]:
    """Retrieve the active scoring dimensions, weights, and criteria used by the audit engine."""
    return {
        "status": "success",
        "engine": "ContentAuditEngine",
        "version": "1.0.0",
        "weights": {
            "on_page_seo": ContentAuditEngine.WEIGHT_ON_PAGE_SEO,
            "geo_readiness": ContentAuditEngine.WEIGHT_GEO_READINESS,
            "readability": ContentAuditEngine.WEIGHT_READABILITY,
            "technical_schema": ContentAuditEngine.WEIGHT_TECHNICAL_SCHEMA,
        },
        "dimensions": {
            "on_page_seo": [
                "Title tag length (45-65 chars optimal)",
                "Meta description length (120-160 chars optimal)",
                "Heading hierarchy (single H1, multiple H2 subheadings)",
                "Keyword density (0.6% - 2.5% ideal) and introduction in first 100 words",
                "Internal/external links and image alt text presence",
            ],
            "geo_readiness": [
                "BLUF (Bottom Line Up Front) / direct answer detection in opening section",
                "Structured Q&A / FAQ section targeting People Also Ask queries",
                "Snippet bait formatting (comparison tables, numbered steps, bullet points)",
                "Quantitative data density (statistics, percentages, benchmark figures)",
            ],
            "readability": [
                "Flesch Reading Ease score computation (60-80 plain English)",
                "Average sentence length (10-20 words optimal)",
                "Heading spacing frequency (H2 every <= 350 words)",
            ],
            "technical_schema": [
                "Valid Schema.org context and entity types (Article, FAQPage, WebPage)",
                "Required property population (headline, author/publisher)",
                "Valid HTTPS canonical URL definition",
            ],
        },
        "grade_scale": {
            "A+": ">= 95.0",
            "A": ">= 90.0",
            "B": ">= 80.0",
            "C": ">= 70.0",
            "D": ">= 60.0",
            "F": "< 60.0",
        },
    }
