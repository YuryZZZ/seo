"""
Tests for Real-Time SERP Competitor Diffing & Structural Gap Analysis Engine (TASK-081).
"""

import pytest
from fastapi.testclient import TestClient

from src.api.app import app
from src.api.competitor_diff_engine import CompetitorDiffEngine
from src.api.schemas import (
    CompetitorDiffPriority,
    CompetitorDiffRequest,
    CompetitorPageSnapshot,
    TargetPageSnapshot,
    WordCountBenchmarkStatus,
)


@pytest.fixture
def client():
    return TestClient(app)


# ---------------------------------------------------------------------------
# Unit Tests: CompetitorDiffEngine Helper Functions
# ---------------------------------------------------------------------------

def test_normalize_and_tokenize():
    text = "How to Choose the Best Enterprise CRM Software in 2026!"
    norm = CompetitorDiffEngine.normalize_text(text)
    assert "how to choose the best enterprise crm software in 2026" in norm

    tokens = CompetitorDiffEngine.tokenize(text, remove_stopwords=True)
    assert "enterprise" in tokens
    assert "crm" in tokens
    assert "software" in tokens
    assert "how" not in tokens
    assert "in" not in tokens

    # Empty text
    assert CompetitorDiffEngine.normalize_text("") == ""
    assert CompetitorDiffEngine.tokenize("") == []


def test_compute_jaccard_similarity():
    s1 = {"crm", "software", "pricing"}
    s2 = {"crm", "software", "pricing"}
    assert CompetitorDiffEngine.compute_jaccard_similarity(s1, s2) == 1.0

    s3 = {"enterprise", "cloud", "platform"}
    assert CompetitorDiffEngine.compute_jaccard_similarity(s1, s3) == 0.0
    assert CompetitorDiffEngine.compute_jaccard_similarity(set(), s1) == 0.0
    assert CompetitorDiffEngine.compute_jaccard_similarity(set(), set()) == 0.0

    s4 = {"crm", "software", "reviews"}
    # intersection: 2 ('crm', 'software'), union: 4 ('crm', 'software', 'pricing', 'reviews')
    assert CompetitorDiffEngine.compute_jaccard_similarity(s1, s4) == 0.5


# ---------------------------------------------------------------------------
# Unit Tests: Word Count Benchmarking
# ---------------------------------------------------------------------------

def test_benchmark_word_count_optimal():
    comp_wcs = [1800, 2000, 2200]  # median: 2000
    res = CompetitorDiffEngine.benchmark_word_count(target_wc=1900, competitor_wcs=comp_wcs)
    assert res.target_word_count == 1900
    assert res.competitor_median == 2000.0
    assert res.competitor_avg == 2000.0
    assert res.competitor_min == 1800
    assert res.competitor_max == 2200
    assert res.delta_vs_median == -100
    assert res.status == WordCountBenchmarkStatus.OPTIMAL


def test_benchmark_word_count_deficit():
    comp_wcs = [2000, 2500, 3000]  # median: 2500
    # 1500 is -40% below median (>20% deficit)
    res = CompetitorDiffEngine.benchmark_word_count(target_wc=1500, competitor_wcs=comp_wcs)
    assert res.status == WordCountBenchmarkStatus.DEFICIT
    assert res.delta_vs_median == -1000


def test_benchmark_word_count_excess():
    comp_wcs = [1000, 1200, 1400]  # median: 1200
    # 2200 is +83% above median (>40% excess)
    res = CompetitorDiffEngine.benchmark_word_count(target_wc=2200, competitor_wcs=comp_wcs)
    assert res.status == WordCountBenchmarkStatus.EXCESS
    assert res.delta_vs_median == 1000


def test_benchmark_word_count_empty_competitors():
    res = CompetitorDiffEngine.benchmark_word_count(target_wc=1200, competitor_wcs=[])
    assert res.status == WordCountBenchmarkStatus.OPTIMAL
    assert res.competitor_median == 1200.0
    assert res.delta_vs_median == 0


# ---------------------------------------------------------------------------
# Unit Tests: Heading Gap Analysis & Topic Clustering
# ---------------------------------------------------------------------------

def test_extract_heading_gaps_and_unique_angles():
    target_headings = [
        "What is Programmatic SEO?",
        "Setting Up SQLite Queue Architecture",
        "Our Proprietary Real-Time Benchmark Data",  # Unique angle
    ]

    competitors = [
        CompetitorPageSnapshot(
            url="https://example.com/p1",
            title="Programmatic SEO Playbook",
            rank_position=1,
            word_count=2000,
            headings=[
                "Understanding Programmatic SEO Basics",
                "Pricing & Cost Comparison",  # Missing in target
                "Common Implementation Mistakes",  # Missing in target
            ],
            has_faq=True,
            has_tables=True,
            schema_types=["Article", "FAQPage"],
        ),
        CompetitorPageSnapshot(
            url="https://example.com/p2",
            title="Scaling SEO Content with Automation",
            rank_position=2,
            word_count=2200,
            headings=[
                "Programmatic SEO Foundations",
                "Pricing Analysis & ROI",  # Clusters with 'Pricing & Cost Comparison'
                "Top Implementation Mistakes",  # Clusters with 'Common Implementation Mistakes'
            ],
            has_faq=True,
            has_tables=True,
            schema_types=["Article", "FAQPage"],
        ),
    ]

    missing_subtopics, unique_angles = CompetitorDiffEngine.extract_heading_gaps(
        target_headings, competitors
    )

    assert len(missing_subtopics) >= 1
    # Check that pricing or mistakes is captured as missing
    missing_topics_str = " ".join([m.topic.lower() for m in missing_subtopics])
    assert "pricing" in missing_topics_str or "mistakes" in missing_topics_str

    # Unique angle check
    assert len(unique_angles) >= 1
    assert any("benchmark data" in u.lower() or "sqlite" in u.lower() for u in unique_angles)


def test_extract_heading_gaps_empty_competitors():
    missing, unique = CompetitorDiffEngine.extract_heading_gaps(
        ["Heading 1", "Heading 2"], []
    )
    assert missing == []
    assert unique == ["Heading 1", "Heading 2"]


# ---------------------------------------------------------------------------
# Unit Tests: Feature Matrix & Schema Gap
# ---------------------------------------------------------------------------

def test_evaluate_feature_matrix_gap():
    target = TargetPageSnapshot(
        title="CRM Buying Guide",
        focus_keyword="crm software",
        word_count=1800,
        headings=["Introduction", "Features"],
        schema_types=["Article"],
        has_faq=False,
        has_tables=False,
        has_bluf=True,
    )

    competitors = [
        CompetitorPageSnapshot(
            url="https://c1.com",
            title="CRM 1",
            rank_position=1,
            word_count=2000,
            schema_types=["Article", "FAQPage"],
            has_faq=True,
            has_tables=True,
            has_bluf=True,
        ),
        CompetitorPageSnapshot(
            url="https://c2.com",
            title="CRM 2",
            rank_position=2,
            word_count=2100,
            schema_types=["Article", "FAQPage", "Product"],
            has_faq=True,
            has_tables=True,
            has_bluf=False,
        ),
    ]

    feat_gap = CompetitorDiffEngine.evaluate_feature_matrix_gap(target, competitors)

    assert feat_gap.faq_coverage_competitors_pct == 100.0
    assert feat_gap.target_has_faq is False
    assert feat_gap.tables_coverage_competitors_pct == 100.0
    assert feat_gap.target_has_tables is False
    assert feat_gap.bluf_coverage_competitors_pct == 50.0
    assert feat_gap.target_has_bluf is True
    # FAQPage is in 100% of competitors and missing in target
    assert "FAQPage" in feat_gap.missing_schema_types


def test_evaluate_feature_matrix_gap_empty_competitors():
    target = TargetPageSnapshot(
        title="CRM Guide",
        focus_keyword="crm",
        word_count=1000,
        has_faq=True,
    )
    feat_gap = CompetitorDiffEngine.evaluate_feature_matrix_gap(target, [])
    assert feat_gap.faq_coverage_competitors_pct == 0.0
    assert feat_gap.target_has_faq is True
    assert feat_gap.missing_schema_types == []


# ---------------------------------------------------------------------------
# Unit Tests: Structural Gap Scoring & Recommendations
# ---------------------------------------------------------------------------

def test_structural_gap_scoring_high():
    req = CompetitorDiffRequest(
        target=TargetPageSnapshot(
            title="Best Enterprise CRM Software Complete Guide",
            focus_keyword="enterprise crm software",
            word_count=2100,
            headings=[
                "Enterprise CRM Core Capabilities",
                "Pricing and License Cost Breakdown",
                "Implementation Roadmap & Timeline",
                "Proprietary Benchmark Analysis 2026",  # Unique angle
            ],
            schema_types=["Article", "FAQPage"],
            has_faq=True,
            has_tables=True,
            has_bluf=True,
        ),
        competitors=[
            CompetitorPageSnapshot(
                url="https://comp1.com",
                title="Enterprise CRM Overview",
                rank_position=1,
                word_count=2000,
                headings=[
                    "Enterprise CRM Capabilities",
                    "Pricing and License Cost Breakdown",
                    "Implementation Roadmap & Timeline",
                ],
                schema_types=["Article", "FAQPage"],
                has_faq=True,
                has_tables=True,
                has_bluf=True,
            )
        ],
    )

    report = CompetitorDiffEngine.diff_competitors(req)
    assert report.structural_gap_score >= 80.0
    assert report.word_count_benchmark.status == WordCountBenchmarkStatus.OPTIMAL
    assert len(report.unique_target_angles) >= 1


def test_structural_gap_scoring_low_with_recommendations():
    req = CompetitorDiffRequest(
        target=TargetPageSnapshot(
            title="Short CRM Post",
            focus_keyword="enterprise crm",
            word_count=400,  # Severe deficit vs 2500
            headings=["Intro to CRM"],
            schema_types=[],
            has_faq=False,
            has_tables=False,
            has_bluf=False,
        ),
        competitors=[
            CompetitorPageSnapshot(
                url="https://comp1.com",
                title="Complete Guide to Enterprise CRM",
                rank_position=1,
                word_count=2400,
                headings=[
                    "Core CRM Architecture",
                    "Enterprise Pricing Models",
                    "Security and Compliance Standards",
                ],
                schema_types=["Article", "FAQPage"],
                has_faq=True,
                has_tables=True,
                has_bluf=True,
            ),
            CompetitorPageSnapshot(
                url="https://comp2.com",
                title="Enterprise CRM Strategy",
                rank_position=2,
                word_count=2600,
                headings=[
                    "Core CRM Architecture",
                    "Enterprise Pricing Comparison",
                    "Security and Compliance Certifications",
                ],
                schema_types=["Article", "FAQPage"],
                has_faq=True,
                has_tables=True,
                has_bluf=True,
            ),
        ],
    )

    report = CompetitorDiffEngine.diff_competitors(req)
    assert report.structural_gap_score < 50.0
    assert report.word_count_benchmark.status == WordCountBenchmarkStatus.DEFICIT
    assert len(report.recommendations) >= 3

    # Check recommendation priorities
    priorities = [r.priority for r in report.recommendations]
    assert CompetitorDiffPriority.HIGH in priorities


# ---------------------------------------------------------------------------
# Integration Tests: FastAPI Endpoints
# ---------------------------------------------------------------------------

def test_route_diff_competitors_success(client):
    payload = {
        "target": {
            "title": "How to Automate Technical SEO Audits",
            "focus_keyword": "technical seo audits",
            "word_count": 1800,
            "headings": [
                "What is a Technical SEO Audit?",
                "Crawl Budget Optimization",
                "Schema Markup Validation",
            ],
            "schema_types": ["TechArticle"],
            "has_faq": True,
            "has_bluf": True,
            "has_tables": True,
        },
        "competitors": [
            {
                "url": "https://competitor.com/technical-audit",
                "title": "Complete Technical SEO Audit Guide",
                "rank_position": 1,
                "word_count": 2200,
                "headings": [
                    "What is a Technical SEO Audit?",
                    "Crawl Budget & Server Logs",
                    "JavaScript Rendering Issues",
                ],
                "schema_types": ["TechArticle", "FAQPage"],
                "has_faq": True,
                "has_bluf": True,
                "has_tables": True,
            }
        ],
    }

    resp = client.post("/api/v1/competitors/diff", json=payload)
    assert resp.status_code == 200
    data = resp.json()

    assert data["target_title"] == "How to Automate Technical SEO Audits"
    assert data["target_keyword"] == "technical seo audits"
    assert data["competitors_analyzed"] == 1
    assert "structural_gap_score" in data
    assert "word_count_benchmark" in data
    assert "missing_subtopics" in data
    assert "unique_target_angles" in data
    assert "feature_matrix_gap" in data
    assert "recommendations" in data


def test_route_get_rules_success(client):
    resp = client.get("/api/v1/competitors/rules")
    assert resp.status_code == 200
    data = resp.json()

    assert "scoring_weights" in data
    assert data["scoring_weights"]["word_count_alignment"] == 25
    assert data["scoring_weights"]["topical_subtopic_coverage"] == 35
    assert "word_count_thresholds" in data
    assert "benchmark_dimensions" in data


def test_route_diff_validation_error_empty_competitors(client):
    payload = {
        "target": {
            "title": "Test Title",
            "focus_keyword": "test keyword",
            "word_count": 500,
        },
        "competitors": [],
    }
    resp = client.post("/api/v1/competitors/diff", json=payload)
    assert resp.status_code == 422


def test_route_diff_validation_error_invalid_rank(client):
    payload = {
        "target": {
            "title": "Test Title",
            "focus_keyword": "test keyword",
            "word_count": 500,
        },
        "competitors": [
            {
                "url": "https://comp.com",
                "title": "Comp Title",
                "rank_position": 150,  # Max is 100
                "word_count": 500,
            }
        ],
    }
    resp = client.post("/api/v1/competitors/diff", json=payload)
    assert resp.status_code == 422


def test_route_diff_validation_error_negative_word_count(client):
    payload = {
        "target": {
            "title": "Test Title",
            "focus_keyword": "test keyword",
            "word_count": -50,  # Negative
        },
        "competitors": [
            {
                "url": "https://comp.com",
                "title": "Comp Title",
                "rank_position": 1,
                "word_count": 500,
            }
        ],
    }
    resp = client.post("/api/v1/competitors/diff", json=payload)
    assert resp.status_code == 422
