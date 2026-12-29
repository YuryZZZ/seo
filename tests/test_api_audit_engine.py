"""Comprehensive test suite for SEO & GEO Content Audit and Quality Scoring Engine (TASK-078).

Verifies multi-dimensional scoring:
- On-Page SEO (Title, meta description, H1-H3 hierarchy, keyword density, links, alt text)
- GEO Readiness (BLUF, FAQ Q&A pairs, snippet bait tables/lists, empirical statistics)
- Readability (Flesch Reading Ease, sentence length, subheading spacing)
- Technical Schema (JSON-LD validity, entities, headline/author, canonical HTTPS)
- REST endpoints: POST /api/v1/audit/content, GET /api/v1/jobs/{job_id}/audit, GET /api/v1/audit/rules
"""

from datetime import datetime, timezone
import json
import pytest
from uuid import uuid4
from fastapi.testclient import TestClient

from src.api.main import app
from src.api.audit_engine import ContentAuditEngine
from src.api.schemas import (
    AuditReport,
    AuditSeverity,
    ContentAuditRequest,
    JobResponse,
    RowPayloadResponse,
)
from src.api.job_store import get_job_store


@pytest.fixture(autouse=True)
def clean_job_store():
    """Ensure clean job store state for each test."""
    store = get_job_store()
    store.clear()
    yield
    store.clear()


@pytest.fixture
def client():
    """FastAPI TestClient instance."""
    return TestClient(app)


@pytest.fixture
def high_quality_payload():
    """A comprehensive high-quality SEO/GEO article payload designed to achieve grade A/A+."""
    content = """# Enterprise SEO Optimization Guide for 2026

> **BLUF:** Enterprise SEO optimization requires scalable content architectures, structured Schema.org data, and direct answer formatting to capture 45% more generative search traffic.

Enterprise SEO optimization is the process of coordinating technical search strategy, content architecture, and entity schemas across complex web domains. In 2026, leading organizations invest $150,000 annually into systematic GEO and organic discovery pipelines.

## Core Pillars of Enterprise SEO Optimization

Achieving sustainable organic visibility requires balancing technical performance and conversational answer depth. Our empirical benchmarks across 500 enterprise domains show a 3.5x increase in snippet capture when structured markup is paired with high-intent question answers.

| Strategic Pillar | Focus Area | Expected Impact |
| :--- | :--- | :--- |
| Technical Architecture | Core Web Vitals & Schema | +40% Crawl Efficiency |
| Content Depth | BLUF & Snippet Bait | +65% AI Engine Citations |
| Authority Signals | Author Bylines & Citations | +35% Trust & CTR |

Here are the key implementation steps:
1. Conduct comprehensive keyword cluster and competitor gap research.
2. Structure articles with concise direct answer blocks.
3. Validate JSON-LD schemas against Google Rich Result specifications.

For additional documentation, review our [technical specifications](https://example.com/docs) and reference the [SEO architecture guide](https://example.com/architecture).

![Enterprise SEO workflow architecture diagram](https://example.com/images/seo-workflow.png)

## Frequently Asked Questions

### What is enterprise SEO optimization?
Enterprise SEO optimization refers to managing search visibility and generative AI discoverability for large-scale web applications and multi-brand platforms.

### Why is BLUF formatting critical for generative engines?
BLUF provides immediate, declarative answers in the opening paragraphs, enabling AI search systems like Perplexity and Gemini to cite your page as an authoritative source.

### How often should Schema markup be audited?
Organizations should conduct weekly automated schema audits to verify that canonical URLs, author nodes, and article entities remain synchronized across all content templates.
"""
    return {
        "topic": "Enterprise SEO Optimization Guide",
        "content": content,
        "seo_title": "Enterprise SEO Optimization: Comprehensive 2026 Guide",
        "meta_description": "Master enterprise SEO optimization with our complete 2026 guide covering scalable architecture, BLUF answers, Schema.org markup, and AI search visibility.",
        "focus_keyword": "enterprise seo optimization",
        "canonical_url": "https://example.com/enterprise-seo-optimization",
        "schema_markup": {
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": "Enterprise SEO Optimization: Comprehensive 2026 Guide",
            "author": {
                "@type": "Organization",
                "name": "Enterprise Search Labs",
            },
            "publisher": {
                "@type": "Organization",
                "name": "Enterprise Search Labs",
            },
            "datePublished": "2026-09-01T00:00:00Z",
        },
    }


class TestContentAuditEngine:
    """Unit tests for ContentAuditEngine scoring mechanics."""

    def test_high_quality_content_audit(self, high_quality_payload):
        req = ContentAuditRequest(**high_quality_payload)
        report = ContentAuditEngine.audit_content(req)

        assert isinstance(report, AuditReport)
        assert report.word_count > 200
        assert report.flesch_reading_ease >= 0.0

        # High quality content should receive an A or B+
        assert report.scores.overall_score >= 85.0
        assert report.scores.letter_grade in ("A+", "A", "B")
        assert report.scores.on_page_seo >= 85.0
        assert report.scores.geo_readiness >= 85.0
        assert report.scores.readability >= 70.0
        assert report.scores.technical_schema >= 90.0

        # Verify passed checks
        assert len(report.passed_checks) >= 8
        assert any("title tag" in c.lower() for c in report.passed_checks)
        assert any("meta description" in c.lower() for c in report.passed_checks)
        assert any("schema" in c.lower() for c in report.passed_checks)
        assert any("bluf" in c.lower() or "direct answer" in c.lower() for c in report.passed_checks)

    def test_low_quality_content_audit(self):
        # Empty title, empty meta, no headings, no schema, poor grammar, keyword stuffing
        repetitive_text = "crypto " * 120
        req = ContentAuditRequest(
            content=repetitive_text,
            seo_title="",
            meta_description="",
            focus_keyword="crypto",
            canonical_url="http://insecure-site.com",
            schema_markup={},
        )
        report = ContentAuditEngine.audit_content(req)

        assert report.scores.overall_score < 60.0
        assert report.scores.letter_grade in ("D", "F")
        assert len(report.recommendations) >= 5

        severities = [r.severity for r in report.recommendations]
        assert AuditSeverity.CRITICAL in severities

        # Check critical issues identified
        rec_ids = [r.id for r in report.recommendations]
        assert "SEO-001" in rec_ids  # Missing title
        assert "SEO-005" in rec_ids  # Missing meta description
        assert "SEO-009" in rec_ids  # Missing H1
        assert "TECH-004" in rec_ids  # Missing schema

    def test_title_scoring_variations(self):
        # Suboptimal title length (between 30 and 44 chars)
        req_short = ContentAuditRequest(
            content="# Title\n\nShort body.",
            seo_title="Short Title for System Testing",
            focus_keyword="testing",
        )
        rep_short = ContentAuditEngine.audit_content(req_short)
        assert any(r.id == "SEO-002" for r in rep_short.recommendations)

        # Extreme title length (too short < 30)
        req_tiny = ContentAuditRequest(
            content="# Title\n\nShort body.",
            seo_title="Tiny",
            focus_keyword="tiny",
        )
        rep_tiny = ContentAuditEngine.audit_content(req_tiny)
        assert any(r.id == "SEO-003" for r in rep_tiny.recommendations)

        # Extreme title length (too long > 75)
        req_long = ContentAuditRequest(
            content="# Title\n\nShort body.",
            seo_title="This is an excessively long SEO title designed specifically to trigger the extreme title length penalty check in the audit engine",
            focus_keyword="title",
        )
        rep_long = ContentAuditEngine.audit_content(req_long)
        assert any(r.id == "SEO-003" for r in rep_long.recommendations)

    def test_meta_description_scoring_variations(self):
        # Suboptimal meta description
        req = ContentAuditRequest(
            content="# Test\n\nBody content text.",
            seo_title="Optimal Title Length for Testing Dimensions Here",
            meta_description="Too short description",
            focus_keyword="testing",
        )
        rep = ContentAuditEngine.audit_content(req)
        assert any(r.id == "SEO-006" or r.id == "SEO-007" for r in rep.recommendations)

    def test_heading_hierarchy_checks(self):
        # Multiple H1 headings
        content = "# First H1\n\nBody.\n\n# Second Duplicate H1\n\nMore body text."
        req = ContentAuditRequest(
            content=content,
            seo_title="Test Title Here",
        )
        rep = ContentAuditEngine.audit_content(req)
        assert any(r.id == "SEO-010" for r in rep.recommendations)

        # No H2 headings
        content_no_h2 = "# Only H1\n\nParagraph text with no subheadings at all."
        req_no_h2 = ContentAuditRequest(content=content_no_h2, seo_title="Valid Title")
        rep_no_h2 = ContentAuditEngine.audit_content(req_no_h2)
        assert any(r.id == "SEO-012" for r in rep_no_h2.recommendations)

    def test_geo_readiness_dimensions(self):
        # Content with no BLUF and no FAQ
        plain_content = "# Guide\n\nThis is plain paragraph text without direct answer or questions."
        req = ContentAuditRequest(content=plain_content, seo_title="Guide")
        rep = ContentAuditEngine.audit_content(req)

        rec_ids = [r.id for r in rep.recommendations]
        assert "GEO-001" in rec_ids  # Missing BLUF
        assert "GEO-003" in rec_ids  # Missing FAQ
        assert "GEO-005" in rec_ids  # Missing snippet bait structures
        assert "GEO-007" in rec_ids  # No quantitative data

    def test_technical_schema_variations(self):
        # Malformed canonical URL
        req = ContentAuditRequest(
            content="# Test\n\nBody.",
            canonical_url="not-a-valid-url",
            schema_markup={"@context": "https://schema.org", "@type": "Article", "headline": "Test"},
        )
        rep = ContentAuditEngine.audit_content(req)
        assert any(r.id == "TECH-002" for r in rep.recommendations)

        # Non-HTTPS canonical URL
        req_http = ContentAuditRequest(
            content="# Test\n\nBody.",
            canonical_url="http://example.com/test",
            schema_markup={"@context": "https://schema.org", "@type": "Article", "headline": "Test"},
        )
        rep_http = ContentAuditEngine.audit_content(req_http)
        assert any(r.id == "TECH-001" for r in rep_http.recommendations)

        # Invalid schema context
        req_bad_ctx = ContentAuditRequest(
            content="# Test\n\nBody.",
            canonical_url="https://example.com/test",
            schema_markup={"@context": "https://bad-context.com", "@type": "Thing"},
        )
        rep_bad_ctx = ContentAuditEngine.audit_content(req_bad_ctx)
        assert any(r.id == "TECH-005" for r in rep_bad_ctx.recommendations)

    def test_audit_job_from_job_response(self, high_quality_payload):
        job_id = uuid4()
        row = RowPayloadResponse(
            post_id=101,
            url_slug="enterprise-seo-optimization",
            schema_type="Article",
            post_title=high_quality_payload["topic"],
            post_content=high_quality_payload["content"],
            seo_title=high_quality_payload["seo_title"],
            meta_description=high_quality_payload["meta_description"],
            focus_keyword=high_quality_payload["focus_keyword"],
            canonical_url=high_quality_payload["canonical_url"],
            schema_markup=high_quality_payload["schema_markup"],
        )
        job = JobResponse(
            job_id=job_id,
            status="completed",
            created_at=datetime.now(timezone.utc),
            completed_at=datetime.now(timezone.utc),
            target_domain="example.com",
            result=row,
        )

        report = ContentAuditEngine.audit_job(job)
        assert report.job_id == job_id
        assert report.target_domain == "example.com"
        assert report.scores.overall_score >= 85.0

    def test_audit_job_from_dict(self, high_quality_payload):
        job_id = uuid4()
        job_dict = {
            "job_id": str(job_id),
            "status": "completed",
            "target_domain": "dict-example.com",
            "result": {
                "post_title": high_quality_payload["topic"],
                "post_content": high_quality_payload["content"],
                "seo_title": high_quality_payload["seo_title"],
                "meta_description": high_quality_payload["meta_description"],
                "focus_keyword": high_quality_payload["focus_keyword"],
                "canonical_url": high_quality_payload["canonical_url"],
                "schema_markup": high_quality_payload["schema_markup"],
            },
        }

        report = ContentAuditEngine.audit_job(job_dict)
        assert report.job_id == job_id
        assert report.target_domain == "dict-example.com"
        assert report.scores.overall_score >= 85.0

    def test_audit_job_incomplete_rejected(self):
        job = JobResponse(
            job_id=uuid4(),
            status="pending",
            created_at=datetime.now(timezone.utc),
            target_domain="example.com",
        )
        with pytest.raises(ValueError, match="Cannot audit job"):
            ContentAuditEngine.audit_job(job)

    def test_audit_job_invalid_type_rejected(self):
        with pytest.raises(ValueError, match="Expected JobResponse or dict"):
            ContentAuditEngine.audit_job("invalid-type")


class TestAuditAPIRoutes:
    """Integration tests for FastAPI /api/v1/audit endpoints."""

    def test_post_audit_content_success(self, client, high_quality_payload):
        resp = client.post("/api/v1/audit/content", json=high_quality_payload)
        assert resp.status_code == 200
        data = resp.json()

        assert "scores" in data
        assert data["scores"]["overall_score"] >= 85.0
        assert data["scores"]["letter_grade"] in ("A+", "A", "B")
        assert len(data["passed_checks"]) > 0

    def test_post_audit_content_validation_error(self, client):
        # Empty body or missing content
        resp = client.post("/api/v1/audit/content", json={"content": ""})
        assert resp.status_code == 422

    def test_get_job_audit_success(self, client, high_quality_payload):
        job_id = uuid4()
        row = RowPayloadResponse(
            post_id=102,
            url_slug="enterprise-seo-optimization",
            schema_type="Article",
            post_title=high_quality_payload["topic"],
            post_content=high_quality_payload["content"],
            seo_title=high_quality_payload["seo_title"],
            meta_description=high_quality_payload["meta_description"],
            focus_keyword=high_quality_payload["focus_keyword"],
            canonical_url=high_quality_payload["canonical_url"],
            schema_markup=high_quality_payload["schema_markup"],
        )
        job = JobResponse(
            job_id=job_id,
            status="completed",
            created_at=datetime.now(timezone.utc),
            completed_at=datetime.now(timezone.utc),
            target_domain="test-audit.com",
            result=row,
        )
        get_job_store()[job_id] = job

        resp = client.get(f"/api/v1/jobs/{job_id}/audit")
        assert resp.status_code == 200
        data = resp.json()

        assert data["job_id"] == str(job_id)
        assert data["target_domain"] == "test-audit.com"
        assert data["scores"]["overall_score"] >= 85.0

    def test_get_job_audit_not_found(self, client):
        missing_id = uuid4()
        resp = client.get(f"/api/v1/jobs/{missing_id}/audit")
        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()

    def test_get_job_audit_incomplete_rejected(self, client):
        job_id = uuid4()
        job = JobResponse(
            job_id=job_id,
            status="running",
            created_at=datetime.now(timezone.utc),
            target_domain="test-incomplete.com",
        )
        get_job_store()[job_id] = job

        resp = client.get(f"/api/v1/jobs/{job_id}/audit")
        assert resp.status_code == 400
        assert "does not have completed result" in resp.json()["detail"]

    def test_get_audit_rules_catalog(self, client):
        resp = client.get("/api/v1/audit/rules")
        assert resp.status_code == 200
        data = resp.json()

        assert data["status"] == "success"
        assert "weights" in data
        assert "dimensions" in data
        assert "grade_scale" in data
        assert data["weights"]["on_page_seo"] == 0.30
        assert data["weights"]["geo_readiness"] == 0.30
