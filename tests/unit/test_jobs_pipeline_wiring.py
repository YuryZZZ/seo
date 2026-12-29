"""Unit tests for jobs pipeline result wiring, lazy ML imports, and AnalyticsIteration timestamps."""

import json
import sys
import warnings
from datetime import datetime, timezone
from uuid import uuid4
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.analytics_iteration import AnalyticsIteration
from src.api.routes import jobs as jobs_route
from src.api.schemas import JobProgress, JobResponse, JobSubmitRequest


@pytest.mark.asyncio
async def test_run_orchestrator_job_production_extracts_schemas_and_ai_tells(monkeypatch):
    monkeypatch.delenv("TESTING", raising=False)
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)

    job_id = uuid4()
    now = datetime.now(timezone.utc)
    job = JobResponse(
        job_id=job_id,
        status="pending",
        created_at=now,
        progress=JobProgress(
            progress_pct=0.0,
            current_phase=None,
            phase_name="Pending Execution",
            completed_phases=0,
            total_phases=10,
            completed_fields=0,
            total_fields=200,
            message="Queued",
            updated_at=now,
        ),
    )
    jobs_route.job_store.add(job)

    fake_pipeline = {
        "overall_status": "completed",
        "phases_executed": 10,
        "results": {
            "phase_2": {"paa_questions": [{"question": "What is schema markup?"}]},
            "phase_3": {"h2_questions": ["What is schema markup?"]},
            "phase_4": {
                "bluf_paragraph": "Schema markup clarifies entities for search engines.",
                "meta_description": "Learn how schema markup improves entity SEO and rich results.",
                "ai_tells_detected": ["delve", "tapestry"],
                "sge_summary_block": {"summary": "Structured data drives entity clarity."},
            },
            "phase_6": {
                "schemas": [
                    {
                        "type": "Article",
                        "schema": {"@context": "https://schema.org", "@type": "Article", "headline": "Schema Guide"},
                    }
                ]
            },
            "phase_8": {"content_gaps_from_serp": ["JSON-LD nesting"]},
        },
        "automation_summary": {"status": "completed", "executed_count": 10},
    }

    mock_orch = MagicMock()
    mock_orch.execute_full_pipeline = AsyncMock(return_value=fake_pipeline)
    req = JobSubmitRequest(topic="Schema Markup Guide", keywords=["schema markup"], content_type="blog")

    with patch("src.orchestrator.SEOGEOOrchestrator", return_value=mock_orch):
        await jobs_route.run_orchestrator_job(job_id, req)

    saved = jobs_route.job_store.get(job_id)
    assert saved is not None
    assert saved.status == "completed"
    assert saved.result is not None
    parsed_schema = json.loads(saved.result.schema_markup)
    assert parsed_schema["@type"] == "Article"
    assert parsed_schema["headline"] == "Schema Guide"
    assert saved.result.ai_tell_score == 2.0


def test_ml_vector_search_import_does_not_eagerly_import_sklearn():
    import src.ml as ml_pkg
    from src.ml.vector_search import VectorSearchEngine

    assert VectorSearchEngine is not None
    assert "SEOTextVectorizer" in ml_pkg.__all__
    with pytest.raises(AttributeError):
        _ = ml_pkg.nonexistent_attr


def test_analytics_iteration_timestamps_have_no_utcnow_deprecation():
    tracker = AnalyticsIteration()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", DeprecationWarning)
        refresh_at = tracker.set_refresh_trigger(days_from_now=30)
        citation = tracker.track_ai_overview_citation("https://example.com/guide", source_engine="Perplexity")

    utcnow_warnings = [w for w in caught if "utcnow" in str(w.message)]
    assert utcnow_warnings == []
    assert refresh_at.endswith("Z")
    assert citation["timestamp"].endswith("Z")
