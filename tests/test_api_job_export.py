"""Tests for Enterprise Job Result Export & Multi-Format Serialization Engine (TASK-077).

Covers:
- JobExportEngine unit tests across Markdown, HTML, JSON-LD, CSV, and JSON
- Frontmatter, escaping, Schema.org graph generation, and word count calculation
- Incomplete job validation and allow_partial bypass
- GET /api/v1/jobs/{job_id}/export endpoint across all formats, headers, and attachments
- POST /api/v1/jobs/batch/export endpoint for multi-job tabular and document exports
- Error paths: 404 Not Found, 400 Incomplete Job, 422 Validation Errors
"""

import csv
import io
import json
from datetime import datetime, timezone
from uuid import UUID, uuid4
import pytest
from fastapi.testclient import TestClient

from src.api.main import app
from src.api.export_engine import JobExportEngine
from src.api.job_store import get_job_store
from src.api.schemas import (
    ExportFormat,
    JobResponse,
    RowPayloadResponse,
    JobProgress,
    BatchExportRequest,
)


@pytest.fixture(autouse=True)
def clean_environment():
    """Ensure an isolated clean job store for each test."""
    from src.api.worker_pool import set_worker_pool
    set_worker_pool(None)
    store = get_job_store()
    store.clear()
    yield store
    store.clear()


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def sample_completed_job() -> JobResponse:
    """Create a fully-populated completed JobResponse for export testing."""
    now = datetime.now(timezone.utc)
    job_id = uuid4()
    result = RowPayloadResponse(
        post_id=101,
        post_title="Complete Guide to High-Performance SEO Architecture",
        post_content="Technical SEO architecture requires low latency APIs and crawl budget optimization.\n\nDeep crawl efficiency ensures rapid indexation across major search engines.",
        post_excerpt="Master high-performance technical SEO architecture.",
        seo_title="High-Performance SEO Architecture Guide | 2026",
        meta_description="Learn how to architect high-throughput SEO platforms with async queues and structured data.",
        focus_keyword="high-performance seo",
        canonical_url="https://example.com/blog/high-performance-seo",
        url_slug="high-performance-seo",
        schema_type="Article",
        schema_markup={
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": "High-Performance SEO Architecture Guide | 2026",
            "author": {"@type": "Organization", "name": "SEO Engine"},
        },
        bluf_paragraph="Async task processing reduces crawl latency by 85% compared to monolithic rendering.",
        snippet_bait_block="Key components: 1. Priority Queues 2. Structured Data 3. Concurrency Limits",
        paa_extraction=[
            {"question": "What is SEO architecture?", "answer": "The technical framework structuring website content and metadata."},
            {"question": "How does async processing help SEO?", "answer": "It decouples crawler latency from backend rendering."},
        ],
        competitor_missing_gaps=["Core Web Vitals monitoring", "Edge caching strategies"],
        ai_tell_score={"overall": 12.5, "burstiness": 88.0},
    )

    return JobResponse(
        job_id=job_id,
        status="completed",
        created_at=now,
        completed_at=now,
        priority=1,
        target_domain="example.com",
        result=result,
        retry_count=0,
    )


@pytest.fixture
def sample_pending_job() -> JobResponse:
    """Create an incomplete pending JobResponse."""
    now = datetime.now(timezone.utc)
    job_id = uuid4()
    return JobResponse(
        job_id=job_id,
        status="pending",
        created_at=now,
        completed_at=None,
        priority=3,
        target_domain="pending.org",
        result=None,
    )


# ============================================================================
# 1. JobExportEngine Unit Tests
# ============================================================================

class TestJobExportEngineUnit:
    def test_content_type_and_extension_lookup(self):
        assert JobExportEngine.get_content_type(ExportFormat.MARKDOWN) == "text/markdown; charset=utf-8"
        assert JobExportEngine.get_content_type("md") == "text/markdown; charset=utf-8"
        assert JobExportEngine.get_content_type(ExportFormat.HTML) == "text/html; charset=utf-8"
        assert JobExportEngine.get_content_type(ExportFormat.JSONLD) == "application/ld+json; charset=utf-8"
        assert JobExportEngine.get_content_type(ExportFormat.CSV) == "text/csv; charset=utf-8"
        assert JobExportEngine.get_content_type(ExportFormat.JSON) == "application/json; charset=utf-8"
        assert JobExportEngine.get_content_type("unknown_fmt") == "text/plain; charset=utf-8"

        assert JobExportEngine.get_file_extension(ExportFormat.MARKDOWN) == "md"
        assert JobExportEngine.get_file_extension(ExportFormat.HTML) == "html"
        assert JobExportEngine.get_file_extension(ExportFormat.JSONLD) == "jsonld"
        assert JobExportEngine.get_file_extension(ExportFormat.CSV) == "csv"
        assert JobExportEngine.get_file_extension(ExportFormat.JSON) == "json"
        assert JobExportEngine.get_file_extension("unknown_fmt") == "txt"

    def test_to_markdown_formatting(self, sample_completed_job):
        md = JobExportEngine.to_markdown(sample_completed_job)
        assert md.startswith("---")
        assert 'title: "High-Performance SEO Architecture Guide | 2026"' in md
        assert 'focus_keyword: "high-performance seo"' in md
        assert 'canonical_url: "https://example.com/blog/high-performance-seo"' in md
        assert 'priority: 1' in md
        assert 'target_domain: "example.com"' in md
        assert "# Complete Guide to High-Performance SEO Architecture" in md
        assert "> **Summary (BLUF):** Async task processing" in md
        assert "## Frequently Asked Questions" in md
        assert "### What is SEO architecture?" in md
        assert "The technical framework structuring website content and metadata." in md
        assert "## Additional Insights" in md
        assert "- Core Web Vitals monitoring" in md
        assert "*Generated by SEO/GEO Multi-Phase Automation Engine*" in md

    def test_to_html_formatting(self, sample_completed_job):
        html_doc = JobExportEngine.to_html(sample_completed_job)
        assert "<!DOCTYPE html>" in html_doc
        assert "<title>High-Performance SEO Architecture Guide | 2026</title>" in html_doc
        assert '<meta name="description" content="Learn how to architect high-throughput SEO platforms' in html_doc
        assert '<link rel="canonical" href="https://example.com/blog/high-performance-seo">' in html_doc
        assert '<script type="application/ld+json">' in html_doc
        assert '<article>' in html_doc
        assert "<h1>Complete Guide to High-Performance SEO Architecture</h1>" in html_doc
        assert '<section class="bluf-summary">' in html_doc
        assert '<section class="faq-section">' in html_doc
        assert "<details><summary><strong>What is SEO architecture?</strong></summary>" in html_doc

    def test_to_jsonld_graph(self, sample_completed_job):
        jsonld = JobExportEngine.to_jsonld(sample_completed_job)
        assert jsonld["@context"] == "https://schema.org"
        assert "@graph" in jsonld
        graph = jsonld["@graph"]

        # Check Article entity
        article = next((item for item in graph if item.get("@type") == "Article"), None)
        assert article is not None
        assert "High-Performance SEO Architecture" in article["headline"]

        # Check FAQPage entity
        faq = next((item for item in graph if item.get("@type") == "FAQPage"), None)
        assert faq is not None
        assert len(faq["mainEntity"]) == 2
        assert faq["mainEntity"][0]["name"] == "What is SEO architecture?"

    def test_to_csv_formatting(self, sample_completed_job):
        csv_text = JobExportEngine.to_csv(sample_completed_job)
        reader = csv.DictReader(io.StringIO(csv_text))
        rows = list(reader)
        assert len(rows) == 1
        row = rows[0]
        assert row["job_id"] == str(sample_completed_job.job_id)
        assert row["status"] == "completed"
        assert row["priority"] == "1"
        assert row["target_domain"] == "example.com"
        assert row["seo_title"] == "High-Performance SEO Architecture Guide | 2026"
        assert row["focus_keyword"] == "high-performance seo"
        assert int(row["word_count"]) > 10

    def test_to_json_formatting(self, sample_completed_job):
        json_str = JobExportEngine.to_json(sample_completed_job)
        data = json.loads(json_str)
        assert data["job_id"] == str(sample_completed_job.job_id)
        assert data["status"] == "completed"
        assert data["result"]["post_id"] == 101

    def test_incomplete_job_validation_and_partial_override(self, sample_pending_job):
        # By default, incomplete jobs raise ValueError
        with pytest.raises(ValueError, match="is in 'pending' status"):
            JobExportEngine.to_markdown(sample_pending_job, allow_partial=False)

        with pytest.raises(ValueError, match="is in 'pending' status"):
            JobExportEngine.to_html(sample_pending_job, allow_partial=False)

        with pytest.raises(ValueError, match="is in 'pending' status"):
            JobExportEngine.to_jsonld(sample_pending_job, allow_partial=False)

        with pytest.raises(ValueError, match="is in 'pending' status"):
            JobExportEngine.to_csv(sample_pending_job, allow_partial=False)

        with pytest.raises(ValueError, match="is in 'pending' status"):
            JobExportEngine.to_json(sample_pending_job, allow_partial=False)

        # With allow_partial=True, partial exports succeed
        md_partial = JobExportEngine.to_markdown(sample_pending_job, allow_partial=True)
        assert "Notice" in md_partial
        assert "pending" in md_partial

        html_partial = JobExportEngine.to_html(sample_pending_job, allow_partial=True)
        assert "Notice" in html_partial
        assert "pending" in html_partial

        json_partial = JobExportEngine.to_json(sample_pending_job, allow_partial=True)
        parsed = json.loads(json_partial)
        assert parsed["status"] == "pending"

    def test_batch_export_multi_format(self, sample_completed_job):
        # Create a second job
        job2 = sample_completed_job.model_copy(deep=True)
        job2.job_id = uuid4()
        job2.target_domain = "secondsite.com"

        jobs = [sample_completed_job, job2]

        # CSV batch
        csv_out, content_type = JobExportEngine.export_jobs_batch(jobs, format=ExportFormat.CSV)
        assert "text/csv" in content_type
        reader = csv.DictReader(io.StringIO(csv_out))
        assert len(list(reader)) == 2

        # JSON batch
        json_out, content_type = JobExportEngine.export_jobs_batch(jobs, format=ExportFormat.JSON)
        assert "application/json" in content_type
        parsed = json.loads(json_out)
        assert parsed["total_jobs"] == 2

        # Markdown batch
        md_out, content_type = JobExportEngine.export_jobs_batch(jobs, format=ExportFormat.MARKDOWN)
        assert "text/markdown" in content_type
        assert md_out.count("---") >= 4

        # HTML batch
        html_out, content_type = JobExportEngine.export_jobs_batch(jobs, format=ExportFormat.HTML)
        assert "text/html" in content_type
        assert "<!-- PAGE BREAK -->" in html_out

        # JSON-LD batch
        jsonld_out, content_type = JobExportEngine.export_jobs_batch(jobs, format=ExportFormat.JSONLD)
        assert "application/ld+json" in content_type
        parsed_ld = json.loads(jsonld_out)
        assert len(parsed_ld["@graph"]) >= 2

    def test_unsupported_formats(self, sample_completed_job):
        with pytest.raises(ValueError, match="Unsupported export format"):
            JobExportEngine.export_job(sample_completed_job, export_format="docx")

        with pytest.raises(ValueError, match="Unsupported batch export format"):
            JobExportEngine.export_jobs_batch([sample_completed_job], export_format="pdf")


# ============================================================================
# 2. REST API Endpoint Tests
# ============================================================================

class TestJobExportAPI:
    def test_export_single_job_markdown_default(self, client, sample_completed_job):
        store = get_job_store()
        store.add(sample_completed_job)

        resp = client.get(f"/api/v1/jobs/{sample_completed_job.job_id}/export")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "text/markdown; charset=utf-8"
        assert 'title: "High-Performance SEO Architecture Guide | 2026"' in resp.text
        assert "# Complete Guide to High-Performance SEO Architecture" in resp.text

    def test_export_single_job_html(self, client, sample_completed_job):
        store = get_job_store()
        store.add(sample_completed_job)

        resp = client.get(f"/api/v1/jobs/{sample_completed_job.job_id}/export?format=html")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "text/html; charset=utf-8"
        assert "<!DOCTYPE html>" in resp.text
        assert "<title>High-Performance SEO Architecture Guide | 2026</title>" in resp.text

    def test_export_single_job_jsonld(self, client, sample_completed_job):
        store = get_job_store()
        store.add(sample_completed_job)

        resp = client.get(f"/api/v1/jobs/{sample_completed_job.job_id}/export?format=jsonld")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "application/ld+json; charset=utf-8"
        data = resp.json()
        assert data["@context"] == "https://schema.org"
        assert any(item["@type"] == "Article" for item in data["@graph"])

    def test_export_single_job_csv(self, client, sample_completed_job):
        store = get_job_store()
        store.add(sample_completed_job)

        resp = client.get(f"/api/v1/jobs/{sample_completed_job.job_id}/export?format=csv")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "text/csv; charset=utf-8"
        assert "job_id,status,created_at" in resp.text
        assert str(sample_completed_job.job_id) in resp.text

    def test_export_single_job_json(self, client, sample_completed_job):
        store = get_job_store()
        store.add(sample_completed_job)

        resp = client.get(f"/api/v1/jobs/{sample_completed_job.job_id}/export?format=json")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "application/json; charset=utf-8"
        data = resp.json()
        assert data["job_id"] == str(sample_completed_job.job_id)
        assert data["status"] == "completed"

    def test_export_download_attachment_header(self, client, sample_completed_job):
        store = get_job_store()
        store.add(sample_completed_job)

        # Markdown attachment
        resp = client.get(f"/api/v1/jobs/{sample_completed_job.job_id}/export?format=markdown&download=true")
        assert resp.status_code == 200
        assert resp.headers["content-disposition"] == f'attachment; filename="{sample_completed_job.job_id}.md"'

        # CSV attachment
        resp = client.get(f"/api/v1/jobs/{sample_completed_job.job_id}/export?format=csv&download=true")
        assert resp.status_code == 200
        assert resp.headers["content-disposition"] == f'attachment; filename="{sample_completed_job.job_id}.csv"'

    def test_export_job_not_found(self, client):
        missing_id = uuid4()
        resp = client.get(f"/api/v1/jobs/{missing_id}/export")
        assert resp.status_code == 404
        assert f"Job {missing_id} not found" in resp.json()["detail"]

    def test_export_incomplete_job_rejected_without_partial(self, client, sample_pending_job):
        store = get_job_store()
        store.add(sample_pending_job)

        resp = client.get(f"/api/v1/jobs/{sample_pending_job.job_id}/export")
        assert resp.status_code == 400
        assert "is in 'pending' status and has not completed yet" in resp.json()["detail"]

    def test_export_incomplete_job_allowed_with_partial_flag(self, client, sample_pending_job):
        store = get_job_store()
        store.add(sample_pending_job)

        resp = client.get(f"/api/v1/jobs/{sample_pending_job.job_id}/export?allow_partial=true")
        assert resp.status_code == 200
        assert "Notice" in resp.text
        assert "pending" in resp.text

    def test_export_invalid_format_rejected(self, client, sample_completed_job):
        store = get_job_store()
        store.add(sample_completed_job)

        resp = client.get(f"/api/v1/jobs/{sample_completed_job.job_id}/export?format=invalid_fmt")
        assert resp.status_code == 422

    def test_batch_export_csv_success(self, client, sample_completed_job):
        store = get_job_store()
        job2 = sample_completed_job.model_copy(deep=True)
        job2.job_id = uuid4()
        job2.target_domain = "bulk-export.com"

        store.add(sample_completed_job)
        store.add(job2)

        payload = {
            "job_ids": [str(sample_completed_job.job_id), str(job2.job_id)],
            "format": "csv",
            "allow_partial": False,
        }

        resp = client.post("/api/v1/jobs/batch/export", json=payload)
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "text/csv; charset=utf-8"
        reader = csv.DictReader(io.StringIO(resp.text))
        rows = list(reader)
        assert len(rows) == 2
        assert {rows[0]["job_id"], rows[1]["job_id"]} == {str(sample_completed_job.job_id), str(job2.job_id)}

    def test_batch_export_json_with_download_header(self, client, sample_completed_job):
        store = get_job_store()
        store.add(sample_completed_job)

        payload = {
            "job_ids": [str(sample_completed_job.job_id)],
            "format": "json",
            "allow_partial": False,
        }

        resp = client.post("/api/v1/jobs/batch/export?download=true", json=payload)
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "application/json; charset=utf-8"
        assert 'attachment; filename="batch_export_' in resp.headers["content-disposition"]
        data = resp.json()
        assert data["total_jobs"] == 1

    def test_batch_export_none_found(self, client):
        payload = {
            "job_ids": [str(uuid4()), str(uuid4())],
            "format": "csv",
        }
        resp = client.post("/api/v1/jobs/batch/export", json=payload)
        assert resp.status_code == 404
        assert "None of the specified jobs were found" in resp.json()["detail"]

    def test_batch_export_validation_empty_job_ids(self, client):
        payload = {
            "job_ids": [],
            "format": "csv",
        }
        resp = client.post("/api/v1/jobs/batch/export", json=payload)
        assert resp.status_code == 422

    def test_batch_export_incomplete_jobs_rejected_without_partial(self, client, sample_pending_job):
        store = get_job_store()
        store.add(sample_pending_job)
        payload = {
            "job_ids": [str(sample_pending_job.job_id)],
            "format": "csv",
            "allow_partial": False,
        }
        resp = client.post("/api/v1/jobs/batch/export", json=payload)
        assert resp.status_code == 400
        assert "is in 'pending' status" in resp.json()["detail"]

    def test_batch_export_incomplete_jobs_allowed_with_partial(self, client, sample_pending_job):
        store = get_job_store()
        store.add(sample_pending_job)
        payload = {
            "job_ids": [str(sample_pending_job.job_id)],
            "format": "csv",
            "allow_partial": True,
        }
        resp = client.post("/api/v1/jobs/batch/export", json=payload)
        assert resp.status_code == 200
        assert str(sample_pending_job.job_id) in resp.text

    def test_batch_export_csv_with_download_header(self, client, sample_completed_job):
        store = get_job_store()
        store.add(sample_completed_job)
        payload = {
            "job_ids": [str(sample_completed_job.job_id)],
            "format": "csv",
        }
        resp = client.post("/api/v1/jobs/batch/export?download=true", json=payload)
        assert resp.status_code == 200
        assert "batch_export_" in resp.headers["content-disposition"]
        assert ".csv" in resp.headers["content-disposition"]

    def test_raw_dict_job_export(self):
        job_dict = {
            "job_id": "99999999-9999-9999-9999-999999999999",
            "status": "completed",
            "created_at": "2026-09-06T12:00:00Z",
            "completed_at": "2026-09-06T12:05:00Z",
            "priority": 2,
            "target_domain": "rawdict.org",
            "result": {
                "post_id": 999,
                "post_title": "Raw Dict Export Guide",
                "post_content": "Content from raw dictionary job structure.",
                "seo_title": "Raw Dict SEO",
                "meta_description": "Meta for raw dict",
                "focus_keyword": "raw dict",
                "canonical_url": "https://rawdict.org/guide",
            },
        }
        md = JobExportEngine.to_markdown(job_dict)
        assert "title: \"Raw Dict SEO\"" in md
        assert "# Raw Dict Export Guide" in md

        html = JobExportEngine.to_html(job_dict)
        assert "<title>Raw Dict SEO</title>" in html

        csv_text = JobExportEngine.to_csv(job_dict)
        assert "rawdict.org" in csv_text

    def test_sparse_completed_job_export(self):
        sparse_job = {
            "job_id": "88888888-8888-8888-8888-888888888888",
            "status": "completed",
            "created_at": "2026-09-06T12:00:00Z",
            "result": {
                "post_title": "Minimal Article",
            },
        }
        md = JobExportEngine.to_markdown(sparse_job)
        assert "# Minimal Article" in md
        html = JobExportEngine.to_html(sparse_job)
        assert "Minimal Article" in html
