"""
Tests for Competitor Semantic Content Gap, Keyword Deficit & Topical Authority Engine.
Part of Enterprise SEO/GEO Platform (TASK-112).
Reference: docs/PROJECT_SPEC.md Section 5 (#5 Competitor Gap Analysis).
"""

import pytest
from fastapi.testclient import TestClient

from src.api.main import app
from src.api.content_gap_engine import ContentGapEngine
from src.api.schemas import (
    CompetitorContentItem,
    ContentGapAuditRequest,
    ContentGapType,
    GapSeverity,
    TargetContentInput,
)

client = TestClient(app)


# ============================================================================
# Unit Tests: Engine Logic
# ============================================================================

def test_tokenize_and_word_count():
    """Verify text normalization, punctuation stripping, and word counting."""
    text = "Enterprise SEO & GEO, with Next-Gen AI indexing!"
    tokens = ContentGapEngine.tokenize(text)
    assert "enterprise" in tokens
    assert "seo" in tokens
    assert "geo" in tokens
    assert "next-gen" in tokens or "gen" in tokens
    assert "indexing" in tokens

    assert ContentGapEngine.count_words("One two three four five.") == 5
    assert ContentGapEngine.count_words("") == 0


def test_extract_ngrams_and_occurrences():
    """Verify unigram, bigram, trigram extraction with stopword filtering."""
    text = "technical seo architecture provides site speed optimization and crawl budget efficiency"
    ngrams = ContentGapEngine.extract_ngrams(text)
    assert "technical" in ngrams
    assert "architecture" in ngrams
    assert "technical seo" in ngrams
    assert "site speed" in ngrams
    assert "crawl budget" in ngrams

    # Test occurrences
    count = ContentGapEngine.count_phrase_occurrences(text, "site speed")
    assert count == 1
    assert ContentGapEngine.count_phrase_occurrences(text, "not existing") == 0
    assert ContentGapEngine.count_phrase_occurrences(text, "") == 0


def test_audit_content_gaps_comprehensive():
    """Audit target with multiple identified gaps across topics, questions, structures, and freshness."""
    target = TargetContentInput(
        title="Basic Guide to Cloudflare Edge Workers",
        headings=["Introduction to Workers", "Getting Started"],
        body_text="Cloudflare workers execute javascript at the edge. They help with fast performance and edge routing.",
    )

    competitor1 = CompetitorContentItem(
        url="https://competitor1.com/workers-guide",
        title="Ultimate Cloudflare Workers & Cache-Control Guide 2026",
        headings=[
            "Introduction to Workers",
            "What Is Stale-While-Revalidate?",
            "How To Implement Edge Caching?",
            "Comparison Table of Features",
        ],
        body_text=(
            "Cloudflare workers execute javascript at the edge. "
            "They optimize cache-control headers, stale-while-revalidate directives, "
            "and edge caching protocols. In 2026, modern websites use edge workers to prevent server load. "
            "| Feature | Workers | Origin |\n| --- | --- | --- |\n| Latency | 10ms | 150ms |\n"
            "Steps to configure:\n1. Open Cloudflare dashboard\n2. Create worker script\n3. Deploy to production\n"
        ),
    )

    competitor2 = CompetitorContentItem(
        url="https://competitor2.com/edge-caching",
        title="Complete Edge Worker Optimization 2026",
        headings=[
            "Overview",
            "What Is Stale-While-Revalidate?",
            "How To Implement Edge Caching?",
            "Performance Benchmarks",
        ],
        body_text=(
            "Edge workers improve performance. "
            "Using stale-while-revalidate and edge caching allows instant content delivery. "
            "In 2026, cache invalidation is critical. "
            "| Metric | Before | After |\n| --- | --- | --- |\n| TTFB | 400ms | 35ms |\n"
            "Checklist:\n- Verify DNS\n- Configure routes\n- Test headers\n"
        ),
    )

    req = ContentGapAuditRequest(
        target=target,
        competitors=[competitor1, competitor2],
        focus_keyword="Cloudflare Edge Workers",
        min_consensus_pct=50.0,
    )

    resp = ContentGapEngine.audit_content_gaps(req)

    assert resp.focus_keyword == "Cloudflare Edge Workers"
    assert resp.target_word_count < resp.competitor_avg_word_count
    assert resp.word_count_deficit_pct < 0.0
    assert resp.topical_completeness_score < 90.0
    assert resp.total_gaps_identified > 0

    gap_types = {g.gap_type for g in resp.gaps}
    assert ContentGapType.MISSING_CRITICAL_TOPIC in gap_types or ContentGapType.KEYWORD_DEFICIT in gap_types
    assert ContentGapType.QUESTION_GAP in gap_types
    assert ContentGapType.STRUCTURAL_DEFICIT in gap_types
    assert ContentGapType.FRESHNESS_DEFICIT in gap_types

    assert len(resp.suggested_headings) >= 1
    assert len(resp.priority_recommendations) >= 1


def test_audit_content_gaps_underrepresented_keyword():
    """Verify identification of under-represented keyword deficit."""
    target = TargetContentInput(
        title="Technical SEO Overview",
        headings=["Overview"],
        body_text="Technical seo involves crawling and indexing. We monitor crawl budget once.",
    )

    competitor1 = CompetitorContentItem(
        body_text="crawl budget crawl budget crawl budget crawl budget is vital for large enterprise sites.",
    )
    competitor2 = CompetitorContentItem(
        body_text="Optimizing crawl budget crawl budget crawl budget crawl budget prevents crawler waste.",
    )

    req = ContentGapAuditRequest(
        target=target,
        competitors=[competitor1, competitor2],
        focus_keyword="technical seo",
        min_consensus_pct=50.0,
    )

    resp = ContentGapEngine.audit_content_gaps(req)
    terms = [g.term_or_topic for g in resp.gaps]
    assert any("crawl budget" in t for t in terms)


def test_audit_content_gaps_high_parity_strong_score():
    """Target with complete parity and high word count receives a top score."""
    target = TargetContentInput(
        title="Comprehensive Python Tutorial 2026",
        headings=["What Is Python?", "How To Install Python?", "Features Comparison"],
        body_text=(
            "Python is a versatile programming language for web development and data science. "
            "In 2026, Python continues to lead. "
            "| Feature | Python 2 | Python 3 |\n| --- | --- | --- |\n| Print | Statement | Function |\n"
            "Key steps:\n1. Download installer\n2. Run setup\n3. Verify in terminal\n"
            + " ".join(["programming tutorial" for _ in range(50)])
        ),
    )

    competitor = CompetitorContentItem(
        title="Python Tutorial 2026",
        headings=["What Is Python?", "How To Install Python?"],
        body_text="Python tutorial for web development and data science in 2026. "
                  "| Feature | Python 2 | Python 3 |\n| --- | --- | --- |\n| Print | Statement | Function |\n"
                  + " ".join(["programming tutorial" for _ in range(20)]),
    )

    req = ContentGapAuditRequest(
        target=target,
        competitors=[competitor],
        focus_keyword="python tutorial",
        min_consensus_pct=50.0,
    )

    resp = ContentGapEngine.audit_content_gaps(req)
    assert resp.topical_completeness_score >= 90.0
    assert resp.word_count_deficit_pct >= 0.0


def test_audit_content_gaps_min_consensus_filter():
    """Verify that topics with consensus below min_consensus_pct are filtered out."""
    target = TargetContentInput(
        title="Target Page",
        headings=["Introduction"],
        body_text="General overview of cloud computing architectures and virtualization.",
    )
    comp1 = CompetitorContentItem(
        body_text="Unique topic mentioning quantum computing clusters and entanglement simulation.",
    )
    comp2 = CompetitorContentItem(
        body_text="Standard cloud computing infrastructure and virtualization protocols.",
    )
    req = ContentGapAuditRequest(
        target=target,
        competitors=[comp1, comp2],
        focus_keyword="cloud computing",
        min_consensus_pct=75.0,  # Quantum computing is only 50%, so should be filtered
    )
    resp = ContentGapEngine.audit_content_gaps(req)
    terms = [g.term_or_topic for g in resp.gaps]
    assert not any("quantum" in t for t in terms)


def test_audit_content_gaps_validation_failures():
    """Validation errors for missing focus keyword or empty competitors list."""
    target = TargetContentInput(title="Title", headings=[], body_text="Some text")

    # Empty keyword
    req_bad_keyword = ContentGapAuditRequest(
        target=target,
        competitors=[CompetitorContentItem(body_text="Comp text")],
        focus_keyword="   ",
    )
    with pytest.raises(ValueError, match="Focus keyword cannot be empty"):
        ContentGapEngine.audit_content_gaps(req_bad_keyword)

    # Empty competitors
    req_no_comps = ContentGapAuditRequest(
        target=target,
        competitors=[],
        focus_keyword="valid keyword",
    )
    with pytest.raises(ValueError, match="At least one competitor document must be provided"):
        ContentGapEngine.audit_content_gaps(req_no_comps)


def test_get_standards():
    """Ensure standards catalog returns rich taxonomy and principles."""
    standards = ContentGapEngine.get_standards()
    assert "MISSING_CRITICAL_TOPIC" in standards.gap_taxonomy
    assert "QUESTION_GAP" in standards.gap_taxonomy
    assert "high_priority_consensus_pct" in standards.consensus_thresholds
    assert len(standards.ranking_impact_principles) >= 3


# ============================================================================
# API Endpoint Integration Tests
# ============================================================================

def test_endpoint_audit_success():
    """POST /api/v1/content-gap/audit returns 200 and schema compliant response."""
    payload = {
        "target": {
            "title": "Short Article",
            "headings": ["Intro"],
            "body_text": "This is a very short article with minimal coverage.",
        },
        "competitors": [
            {
                "url": "https://comp.com/page",
                "title": "Comprehensive Guide",
                "headings": ["Intro", "What Is Advanced Optimization?"],
                "body_text": "Advanced optimization techniques require structured data and fast server timing in 2026. | Col1 | Col2 |\n|---|---|\n| A | B |\n1. Step one\n2. Step two",
            }
        ],
        "focus_keyword": "advanced optimization",
        "min_consensus_pct": 50.0,
    }

    response = client.post("/api/v1/content-gap/audit", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["focus_keyword"] == "advanced optimization"
    assert "gaps" in data
    assert "topical_completeness_score" in data
    assert "suggested_headings" in data
    assert "priority_recommendations" in data


def test_endpoint_audit_empty_keyword_400():
    """POST /api/v1/content-gap/audit with whitespace keyword returns 400."""
    payload = {
        "target": {"body_text": "text"},
        "competitors": [{"body_text": "comp text"}],
        "focus_keyword": "   ",
    }
    response = client.post("/api/v1/content-gap/audit", json=payload)
    assert response.status_code == 400
    assert "keyword cannot be empty" in response.json()["detail"].lower()


def test_endpoint_audit_empty_competitors_400():
    """POST /api/v1/content-gap/audit with empty competitors returns 400."""
    payload = {
        "target": {"body_text": "text"},
        "competitors": [],
        "focus_keyword": "valid keyword",
    }
    response = client.post("/api/v1/content-gap/audit", json=payload)
    assert response.status_code == 400
    assert "competitor document must be provided" in response.json()["detail"].lower()


def test_endpoint_audit_invalid_schema_422():
    """POST /api/v1/content-gap/audit with malformed payload returns 422."""
    response = client.post("/api/v1/content-gap/audit", json={"target": {}})
    assert response.status_code == 422


def test_endpoint_get_standards():
    """GET /api/v1/content-gap/standards returns 200."""
    response = client.get("/api/v1/content-gap/standards")
    assert response.status_code == 200
    data = response.json()
    assert "gap_taxonomy" in data
    assert "consensus_thresholds" in data
    assert "ranking_impact_principles" in data


def test_endpoint_audit_500_mock(monkeypatch):
    """Simulate internal exception in audit endpoint to verify 500 handling."""
    def mock_audit(*args, **kwargs):
        raise RuntimeError("Simulated internal gap engine crash")

    monkeypatch.setattr(ContentGapEngine, "audit_content_gaps", mock_audit)

    payload = {
        "target": {"body_text": "text"},
        "competitors": [{"body_text": "comp text"}],
        "focus_keyword": "keyword",
    }
    response = client.post("/api/v1/content-gap/audit", json=payload)
    assert response.status_code == 500
    assert "Content gap audit failed" in response.json()["detail"]


def test_endpoint_get_standards_500_mock(monkeypatch):
    """Simulate internal exception in standards endpoint to verify 500 handling."""
    def mock_standards():
        raise RuntimeError("Simulated catalog failure")

    monkeypatch.setattr(ContentGapEngine, "get_standards", mock_standards)

    response = client.get("/api/v1/content-gap/standards")
    assert response.status_code == 500
    assert "Failed to retrieve standards" in response.json()["detail"]
