import pytest
from datetime import datetime, timezone
from uuid import UUID
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from src.api.schemas import (
    HealthResponse, JobSubmitRequest, JobResponse,
    RowPayloadResponse, AgentStatusResponse, ErrorResponse, JobListResponse
)

class TestHealthResponse:
    def test_health_response_creation(self):
        resp = HealthResponse(status="healthy", version="1.0.0", timestamp=datetime.now(timezone.utc))
        assert resp.status == "healthy"

    def test_health_response_forbids_extra(self):
        with pytest.raises(Exception):
            HealthResponse(status="healthy", version="1.0.0", timestamp=datetime.now(timezone.utc), extra="field")

class TestJobSubmitRequest:
    def test_valid_job_request(self):
        req = JobSubmitRequest(topic="Test Topic", keywords=["seo", "test"], content_type="blog")
        assert req.topic == "Test Topic"
        assert len(req.keywords) == 2
        assert req.priority == 3

    def test_job_request_with_optional_fields(self):
        req = JobSubmitRequest(
            topic="Testing Topic",
            keywords=["seo"],
            content_type="landing_page",
            target_audience="developers",
            tone="technical",
            priority=5
        )
        assert req.tone == "technical"
        assert req.priority == 5

    def test_job_request_rejects_short_topic(self):
        with pytest.raises(Exception):
            JobSubmitRequest(topic="ab", keywords=["seo"], content_type="blog")

class TestJobResponse:
    def test_job_response_creation(self):
        job = JobResponse(
            job_id=UUID("12345678-1234-5678-1234-567812345678"),
            status="pending",
            created_at=datetime.now(timezone.utc)
        )
        assert job.status == "pending"
        assert job.result is None

class TestAgentStatusResponse:
    def test_agent_status_creation(self):
        agent = AgentStatusResponse(
            agent_name="ia_architect",
            is_available=True,
            last_run=None,
            metrics={"runs": 0}
        )
        assert agent.agent_name == "ia_architect"
        assert agent.is_available == True
