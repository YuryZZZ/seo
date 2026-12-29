"""
Tests for Topic Hierarchy & Semantic Content Outline Architect Engine (TASK-084).
"""

from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from src.api.app import app
from src.api.outline_engine import OutlineEngine, TEMPLATES
from src.api.schemas import (
    HeadingLevel,
    OutlineGenerateRequest,
    OutlineScoreRequest,
    SearchIntent,
    SnippetBaitType,
)


@pytest.fixture
def client():
    return TestClient(app)


# ---------------------------------------------------------------------------
# Unit Tests: Question Detection & Metadata Crafting
# ---------------------------------------------------------------------------

def test_is_question_heading():
    assert OutlineEngine.is_question_heading("What is Programmatic SEO?") is True
    assert OutlineEngine.is_question_heading("How does real-time SERP diffing work") is True
    assert OutlineEngine.is_question_heading("Why does latency matter") is True
    assert OutlineEngine.is_question_heading("Can you rank without backlinks?") is True
    assert OutlineEngine.is_question_heading("Which tool is best for enterprise SEO") is True
    assert OutlineEngine.is_question_heading("Is Next.js good for SEO?") is True
    assert OutlineEngine.is_question_heading("Implementation Best Practices") is False
    assert OutlineEngine.is_question_heading("Architecture Overview") is False
    assert OutlineEngine.is_question_heading("") is False
    assert OutlineEngine.is_question_heading(None) is False  # type: ignore


def test_craft_title_and_meta_all_intents():
    # Informational
    h1, meta = OutlineEngine.craft_title_and_meta("SEO", "SEO Automation", SearchIntent.INFORMATIONAL)
    assert "The Definitive Guide to Seo Automation" in h1
    assert "Master seo automation" in meta

    # Commercial
    h1, meta = OutlineEngine.craft_title_and_meta("SEO", "SEO Automation", SearchIntent.COMMERCIAL)
    assert "Best Seo Automation Solutions" in h1
    assert "Compare the top seo automation options" in meta

    # Transactional
    h1, meta = OutlineEngine.craft_title_and_meta("SEO", "SEO Automation", SearchIntent.TRANSACTIONAL)
    assert "Get Started with Seo Automation" in h1
    assert "Streamline your seo automation onboarding" in meta

    # Navigational
    h1, meta = OutlineEngine.craft_title_and_meta("SEO", "SEO Automation", SearchIntent.NAVIGATIONAL)
    assert "Seo Automation Portal & Official Resource Guide" in h1
    assert "Direct access guide" in meta


# ---------------------------------------------------------------------------
# Unit Tests: Outline Generation & Hierarchy
# ---------------------------------------------------------------------------

def test_generate_outline_informational_defaults():
    req = OutlineGenerateRequest(
        topic="SEO Audits",
        primary_keyword="automated seo audit",
        secondary_keywords=["lighthouse audit", "core web vitals", "crawler directives"],
        target_word_count=2000,
        search_intent=SearchIntent.INFORMATIONAL,
        include_faq=True,
        include_comparison_table=True,
    )
    res = OutlineEngine.generate_outline(req)

    assert res.topic == "SEO Audits"
    assert res.primary_keyword == "automated seo audit"
    assert res.total_target_words == 2000
    assert res.outline_quality_score >= 80.0
    assert len(res.headings) >= 4
    assert len(res.snippet_baits) >= 3

    # Check Markdown formatting
    assert "# The Definitive Guide" in res.markdown_outline
    assert "lighthouse audit" in res.markdown_outline
    assert "Snippet Bait" in res.markdown_outline


def test_generate_outline_commercial_with_competitors():
    req = OutlineGenerateRequest(
        topic="Cloud Storage",
        primary_keyword="enterprise cloud storage",
        secondary_keywords=["s3 alternative", "zero egress fees"],
        target_word_count=3000,
        search_intent=SearchIntent.COMMERCIAL,
        include_faq=True,
        include_comparison_table=True,
        competitor_headings=["Multi-Region Redundancy Protocols", "Coldline Archival Tiers"],
    )
    res = OutlineEngine.generate_outline(req)

    assert res.outline_quality_score > 70.0
    # Check competitor headings were integrated
    comp_heading = next((h for h in res.headings if "Advanced Considerations" in h.title), None)
    assert comp_heading is not None
    assert len(comp_heading.subheadings) >= 2


def test_generate_outline_filter_options():
    # Exclude FAQs and comparison tables
    req = OutlineGenerateRequest(
        topic="Quick Start",
        primary_keyword="api quickstart",
        target_word_count=1000,
        search_intent=SearchIntent.INFORMATIONAL,
        include_faq=False,
        include_comparison_table=False,
    )
    res = OutlineEngine.generate_outline(req)

    bait_types = {b.bait_type for b in res.snippet_baits}
    assert SnippetBaitType.FAQ_ACCORDION not in bait_types
    assert SnippetBaitType.COMPARISON_TABLE not in bait_types


def test_generate_bait_description():
    desc_def = OutlineEngine._generate_bait_description(SnippetBaitType.DEFINITION_PARAGRAPH, "What is SEO?", "seo")
    assert "45-60 word authoritative answer" in desc_def

    desc_table = OutlineEngine._generate_bait_description(SnippetBaitType.COMPARISON_TABLE, "Top Tools", "tools")
    assert "markdown comparison table" in desc_table

    desc_steps = OutlineEngine._generate_bait_description(SnippetBaitType.ORDERED_STEPS, "How to install", "cli")
    assert "numbered step-by-step" in desc_steps

    desc_bullets = OutlineEngine._generate_bait_description(SnippetBaitType.BULLET_LIST, "Key Features", "features")
    assert "bullet list" in desc_bullets

    desc_faq = OutlineEngine._generate_bait_description(SnippetBaitType.FAQ_ACCORDION, "Questions", "faq")
    assert "People Also Ask" in desc_faq


# ---------------------------------------------------------------------------
# Unit Tests: Outline Quality Scoring
# ---------------------------------------------------------------------------

def test_score_outline_empty():
    # The Pydantic model requires min_length=1 on headings, so test internal directly for empty edge case
    res = OutlineEngine.score_headings_internal(headings=[], primary_keyword="enterprise search")
    assert res.quality_score == 0.0
    assert len(res.issues) > 0


def test_score_outline_low_quality():
    # Only 2 headings, no questions, missing keyword
    req = OutlineScoreRequest(
        headings=["Introduction Overview", "Final Conclusion"],
        primary_keyword="programmatic seo",
    )
    res = OutlineEngine.score_outline(req)
    assert res.quality_score < 50.0
    assert any("Insufficient heading count" in i for i in res.issues)
    assert any("Low question-based heading percentage" in i for i in res.issues)
    assert any("Primary keyword" in i for i in res.issues)


def test_score_outline_high_quality():
    headings = [
        "What Is Programmatic SEO?",
        "How Does Programmatic SEO Work?",
        "What Are the Primary Benefits of Programmatic SEO?",
        "Step-by-Step Programmatic SEO Implementation",
        "How to Compare Programmatic SEO Platforms?",
        "Frequently Asked Questions About Programmatic SEO",
    ]
    req = OutlineScoreRequest(
        headings=headings,
        primary_keyword="programmatic seo",
    )
    res = OutlineEngine.score_outline(req)
    assert res.quality_score >= 85.0
    assert res.question_percentage >= 60.0
    assert len(res.issues) == 0


def test_get_templates():
    templates = OutlineEngine.get_templates()
    assert "informational" in templates["sample_templates"]
    assert "commercial" in templates["sample_templates"]
    assert "transactional" in templates["sample_templates"]
    assert len(templates["snippet_bait_types"]) >= 5


# ---------------------------------------------------------------------------
# Integration Tests: FastAPI Endpoints
# ---------------------------------------------------------------------------

def test_route_generate_outline(client):
    payload = {
        "topic": "Search Engine Optimization",
        "primary_keyword": "semantic search",
        "secondary_keywords": ["dense vectors", "sparse retrieval"],
        "target_word_count": 2500,
        "search_intent": "informational",
        "include_faq": True,
        "include_comparison_table": True,
    }
    resp = client.post("/api/v1/outlines/generate", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["topic"] == "Search Engine Optimization"
    assert data["primary_keyword"] == "semantic search"
    assert len(data["headings"]) > 0
    assert data["outline_quality_score"] > 70.0
    assert "# The Definitive Guide" in data["markdown_outline"]


def test_route_generate_outline_validation_error(client):
    # Word count too low (< 300)
    payload = {
        "topic": "Search",
        "primary_keyword": "semantic search",
        "target_word_count": 100,
    }
    resp = client.post("/api/v1/outlines/generate", json=payload)
    assert resp.status_code == 422


def test_route_score_outline(client):
    payload = {
        "headings": [
            "What Is Latency Optimization?",
            "How Does Edge Caching Work?",
            "Top Caching Protocols Compared",
            "Frequently Asked Questions",
        ],
        "primary_keyword": "latency optimization",
        "search_intent": "informational",
    }
    resp = client.post("/api/v1/outlines/score", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["heading_count"] == 4
    assert data["quality_score"] > 60.0
    assert data["question_percentage"] == 50.0


def test_route_get_templates(client):
    resp = client.get("/api/v1/outlines/templates")
    assert resp.status_code == 200
    data = resp.json()
    assert data["templates_count"] >= 3
    assert "informational" in data["sample_templates"]


def test_route_generate_outline_exception_handling(client):
    with patch.object(OutlineEngine, "generate_outline", side_effect=RuntimeError("Simulated engine crash")):
        payload = {
            "topic": "Failure Test",
            "primary_keyword": "failure test",
        }
        resp = client.post("/api/v1/outlines/generate", json=payload)
        assert resp.status_code == 500
        assert "Failed to generate content outline" in resp.json()["detail"]


def test_route_score_outline_exception_handling(client):
    with patch.object(OutlineEngine, "score_outline", side_effect=RuntimeError("Simulated scoring crash")):
        payload = {
            "headings": ["Heading 1"],
            "primary_keyword": "keyword",
        }
        resp = client.post("/api/v1/outlines/score", json=payload)
        assert resp.status_code == 500
        assert "Failed to score outline" in resp.json()["detail"]


def test_route_list_templates_exception_handling(client):
    with patch.object(OutlineEngine, "get_templates", side_effect=RuntimeError("Simulated templates crash")):
        resp = client.get("/api/v1/outlines/templates")
        assert resp.status_code == 500
        assert "Failed to list outline templates" in resp.json()["detail"]
