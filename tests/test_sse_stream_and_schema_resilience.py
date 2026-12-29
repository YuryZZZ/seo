import asyncio
import json
import os
import pytest
from datetime import datetime, timezone
from uuid import uuid4
from fastapi.testclient import TestClient

from src.api.main import app
from src.api.job_store import get_job_store, SQLiteJobStore
from src.api.schemas import (
    JobResponse,
    JobProgress,
    JobEvent,
    RowPayloadResponse,
)


def parse_sse_events(raw_body: str):
    """Utility to parse SSE string body into structured list of event dicts."""
    blocks = raw_body.strip().split("\n\n")
    events = []
    for block in blocks:
        if not block.strip():
            continue
        lines = block.split("\n")
        event_dict = {"id": None, "event": "message", "data": None}
        data_lines = []
        for line in lines:
            if line.startswith(":"):
                # Comment
                event_dict["comment"] = line[1:].strip()
            elif line.startswith("id:"):
                event_dict["id"] = line[3:].strip()
            elif line.startswith("event:"):
                event_dict["event"] = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if data_lines:
            joined_data = "\n".join(data_lines)
            try:
                event_dict["data"] = json.loads(joined_data)
            except Exception:
                event_dict["data"] = joined_data
        events.append(event_dict)
    return events


@pytest.fixture
def client():
    os.environ["TESTING"] = "1"
    store = get_job_store()
    store.clear()
    return TestClient(app)


def test_stream_job_not_found(client):
    random_id = uuid4()
    response = client.get(f"/api/v1/jobs/{random_id}/stream")
    assert response.status_code == 404
    assert response.json()["detail"] == "Job not found"


def test_stream_job_already_completed(client):
    store = get_job_store()
    job_id = uuid4()
    now = datetime.now(timezone.utc)

    job = JobResponse(
        job_id=job_id,
        status="completed",
        created_at=now,
        completed_at=now,
        progress=JobProgress(
            progress_pct=100.0,
            completed_phases=10,
            total_phases=10,
            message="All phases complete",
            updated_at=now,
        ),
    )
    store.add(job)

    store.add_event(
        job_id,
        JobEvent(
            event_id="evt-1",
            job_id=job_id,
            event_type="job.started",
            timestamp=now,
            message="Job started",
            data={"phase": 0},
        ),
    )
    store.add_event(
        job_id,
        JobEvent(
            event_id="evt-2",
            job_id=job_id,
            event_type="phase.completed",
            timestamp=now,
            message="Phase 1 completed",
            data={"phase": 1},
        ),
    )

    with client.stream("GET", f"/api/v1/jobs/{job_id}/stream") as res:
        assert res.status_code == 200
        assert "text/event-stream" in res.headers["content-type"]
        body = res.read().decode("utf-8")

    parsed = parse_sse_events(body)
    assert len(parsed) >= 4

    # First event: evt-1
    assert parsed[0]["id"] == "evt-1"
    assert parsed[0]["event"] == "job.started"
    assert parsed[0]["data"]["job_id"] == str(job_id)

    # Second event: evt-2
    assert parsed[1]["id"] == "evt-2"
    assert parsed[1]["event"] == "phase.completed"

    # Third event: job.progress
    progress_events = [e for e in parsed if e["event"] == "job.progress"]
    assert len(progress_events) >= 1
    assert progress_events[0]["data"]["progress_pct"] == 100.0

    # Final event: job.status
    status_events = [e for e in parsed if e["event"] == "job.status"]
    assert len(status_events) == 1
    assert status_events[0]["data"]["status"] == "completed"


def test_stream_job_resuming_with_last_event_id_query(client):
    store = get_job_store()
    job_id = uuid4()
    now = datetime.now(timezone.utc)

    job = JobResponse(
        job_id=job_id,
        status="completed",
        created_at=now,
        completed_at=now,
        progress=JobProgress(progress_pct=100.0, message="Done", updated_at=now),
    )
    store.add(job)

    store.add_event(
        job_id,
        JobEvent(
            event_id="evt-1",
            job_id=job_id,
            event_type="job.started",
            timestamp=now,
            message="First event",
        ),
    )
    store.add_event(
        job_id,
        JobEvent(
            event_id="evt-2",
            job_id=job_id,
            event_type="phase.completed",
            timestamp=now,
            message="Second event",
        ),
    )

    # Resume with last_event_id=evt-1 query parameter
    with client.stream("GET", f"/api/v1/jobs/{job_id}/stream?last_event_id=evt-1") as res:
        assert res.status_code == 200
        body = res.read().decode("utf-8")

    parsed = parse_sse_events(body)
    event_ids = [e["id"] for e in parsed if e["id"] is not None]
    assert "evt-1" not in event_ids
    assert "evt-2" in event_ids


def test_stream_job_resuming_with_last_event_id_header(client):
    store = get_job_store()
    job_id = uuid4()
    now = datetime.now(timezone.utc)

    job = JobResponse(
        job_id=job_id,
        status="completed",
        created_at=now,
        completed_at=now,
        progress=JobProgress(progress_pct=100.0, message="Done", updated_at=now),
    )
    store.add(job)

    store.add_event(
        job_id,
        JobEvent(
            event_id="evt-A",
            job_id=job_id,
            event_type="job.started",
            timestamp=now,
            message="First event",
        ),
    )
    store.add_event(
        job_id,
        JobEvent(
            event_id="evt-B",
            job_id=job_id,
            event_type="phase.completed",
            timestamp=now,
            message="Second event",
        ),
    )

    # Resume with Last-Event-ID header
    headers = {"Last-Event-ID": "evt-A"}
    with client.stream("GET", f"/api/v1/jobs/{job_id}/stream", headers=headers) as res:
        assert res.status_code == 200
        body = res.read().decode("utf-8")

    parsed = parse_sse_events(body)
    event_ids = [e["id"] for e in parsed if e["id"] is not None]
    assert "evt-A" not in event_ids
    assert "evt-B" in event_ids


def test_stream_job_failed_status(client):
    store = get_job_store()
    job_id = uuid4()
    now = datetime.now(timezone.utc)

    job = JobResponse(
        job_id=job_id,
        status="failed",
        created_at=now,
        completed_at=now,
        error_message="Fatal execution error occurred",
        progress=JobProgress(progress_pct=40.0, message="Failed", updated_at=now),
    )
    store.add(job)

    store.add_event(
        job_id,
        JobEvent(
            event_id="evt-fail",
            job_id=job_id,
            event_type="job.failed",
            timestamp=now,
            message="Job crashed",
            data={"error": "Fatal execution error occurred"},
        ),
    )

    with client.stream("GET", f"/api/v1/jobs/{job_id}/stream") as res:
        assert res.status_code == 200
        body = res.read().decode("utf-8")

    parsed = parse_sse_events(body)
    status_events = [e for e in parsed if e["event"] == "job.status"]
    assert len(status_events) == 1
    assert status_events[0]["data"]["status"] == "failed"
    assert status_events[0]["data"]["error_message"] == "Fatal execution error occurred"


def test_stream_job_cancelled_status(client):
    store = get_job_store()
    job_id = uuid4()
    now = datetime.now(timezone.utc)

    job = JobResponse(
        job_id=job_id,
        status="cancelled",
        created_at=now,
        completed_at=now,
        progress=JobProgress(progress_pct=25.0, message="Job cancelled by user", updated_at=now),
    )
    store.add(job)

    store.add_event(
        job_id,
        JobEvent(
            event_id="evt-cancel",
            job_id=job_id,
            event_type="job.cancelled",
            timestamp=now,
            message="Cancelled",
        ),
    )

    with client.stream("GET", f"/api/v1/jobs/{job_id}/stream") as res:
        assert res.status_code == 200
        body = res.read().decode("utf-8")

    parsed = parse_sse_events(body)
    status_events = [e for e in parsed if e["event"] == "job.status"]
    assert len(status_events) == 1
    assert status_events[0]["data"]["status"] == "cancelled"


def test_row_payload_response_resilience():
    # 1. Dict for snippet_bait_block and schema_markup
    payload_dict = RowPayloadResponse(
        post_id=1,
        post_title="Title",
        post_content="Content",
        seo_title="SEO Title",
        meta_description="Meta Description",
        focus_keyword="keyword",
        canonical_url="https://example.com/item",
        url_slug="item",
        schema_type="Article",
        schema_markup={"@context": "https://schema.org", "@type": "Article"},
        serp_snapshot_raw=[{"rank": 1, "title": "Top Rank"}],
        paa_extraction=[{"question": "How to do X?", "snippet": "Do X this way."}],
        competitor_missing_gaps=["Gap 1", "Gap 2"],
        bluf_paragraph="BLUF text",
        snippet_bait_block={"definition": "Definition text", "list_html": "<ul><li>1</li></ul>"},
        ai_tell_score={"density": 0.05, "flagged": False},
        field_automations={"001": {"score": 98}},
    )
    assert isinstance(payload_dict.snippet_bait_block, dict)
    assert payload_dict.snippet_bait_block["definition"] == "Definition text"
    assert isinstance(payload_dict.schema_markup, dict)
    assert payload_dict.schema_markup["@type"] == "Article"
    assert isinstance(payload_dict.ai_tell_score, dict)

    # 2. String fallback for snippet_bait_block and schema_markup
    payload_str = RowPayloadResponse(
        post_id=2,
        post_title="Title 2",
        post_content="Content 2",
        seo_title="SEO Title 2",
        meta_description="Meta Description 2",
        focus_keyword="keyword2",
        canonical_url="https://example.com/item2",
        url_slug="item2",
        schema_type="Article",
        schema_markup="<script type='application/ld+json'>{}</script>",
        serp_snapshot_raw="Raw serp html",
        paa_extraction=["Question 1", "Question 2"],
        competitor_missing_gaps=["Gap A"],
        bluf_paragraph="BLUF text 2",
        snippet_bait_block="Snippet bait formatted string",
        ai_tell_score=0.12,
        field_automations=None,
    )
    assert isinstance(payload_str.snippet_bait_block, str)
    assert isinstance(payload_str.schema_markup, str)
    assert isinstance(payload_str.ai_tell_score, float)

    # 3. Forbid extra fields validation
    with pytest.raises(Exception):
        RowPayloadResponse(
            post_id=3,
            post_title="Title 3",
            post_content="Content 3",
            seo_title="SEO Title 3",
            meta_description="Meta Description 3",
            focus_keyword="keyword3",
            canonical_url="https://example.com/item3",
            url_slug="item3",
            schema_type="Article",
            unknown_random_field="Not allowed",
        )


def test_end_to_end_job_submission_and_sse_streaming(client):
    # Submit job
    post_res = client.post(
        "/api/v1/jobs",
        json={
            "topic": "Search Experience Optimization",
            "keywords": ["sge", "geo"],
            "content_type": "blog",
        },
    )
    assert post_res.status_code == 201
    job_data = post_res.json()
    job_id = job_data["job_id"]

    # Stream events from endpoint
    with client.stream("GET", f"/api/v1/jobs/{job_id}/stream") as stream_res:
        assert stream_res.status_code == 200
        raw_body = stream_res.read().decode("utf-8")

    parsed = parse_sse_events(raw_body)
    assert len(parsed) >= 2
    status_events = [e for e in parsed if e["event"] == "job.status"]
    assert len(status_events) == 1
    assert status_events[0]["data"]["status"] == "completed"
