"""
Tests for Internal Linking & Topical Authority Graph Recommendation Engine (TASK-082).
"""

import pytest
from fastapi.testclient import TestClient

from src.api.app import app
from src.api.internal_link_engine import InternalLinkEngine
from src.api.schemas import (
    AnchorTextType,
    ClusterRole,
    CorpusPageItem,
    InternalLinkRequest,
)


@pytest.fixture
def client():
    return TestClient(app)


# ---------------------------------------------------------------------------
# Unit Tests: Helpers & Text Processing
# ---------------------------------------------------------------------------

def test_normalize_and_tokenize():
    raw = "What is Modern Programmatic SEO in 2026?!"
    norm = InternalLinkEngine.normalize_text(raw)
    assert "what is modern programmatic seo in 2026" in norm

    tokens = InternalLinkEngine.tokenize(raw, remove_stopwords=True)
    assert "programmatic" in tokens
    assert "seo" in tokens
    assert "modern" in tokens
    assert "what" not in tokens
    assert "in" not in tokens

    assert InternalLinkEngine.normalize_text("") == ""
    assert InternalLinkEngine.tokenize("") == []


def test_extract_bigrams():
    tokens = ["programmatic", "seo", "automation", "framework"]
    bigrams = InternalLinkEngine.extract_bigrams(tokens)
    assert bigrams == [
        "programmatic seo",
        "seo automation",
        "automation framework",
    ]
    assert InternalLinkEngine.extract_bigrams(["single"]) == []
    assert InternalLinkEngine.extract_bigrams([]) == []


def test_compute_jaccard_and_containment():
    s1 = {"seo", "internal", "links"}
    s2 = {"seo", "internal", "links"}
    assert InternalLinkEngine.compute_jaccard_similarity(s1, s2) == 1.0
    assert InternalLinkEngine.compute_containment(s1, s2) == 1.0

    s3 = {"python", "fastapi"}
    assert InternalLinkEngine.compute_jaccard_similarity(s1, s3) == 0.0
    assert InternalLinkEngine.compute_containment(s1, s3) == 0.0
    assert InternalLinkEngine.compute_jaccard_similarity(set(), s1) == 0.0
    assert InternalLinkEngine.compute_containment(set(), s1) == 0.0

    s4 = {"seo", "strategy"}
    # s1 & s4 = {'seo'}, len = 1; union len = 4 -> 0.25
    assert InternalLinkEngine.compute_jaccard_similarity(s1, s4) == 0.25
    # containment of s4 in s1: 1 / 2 = 0.5
    assert InternalLinkEngine.compute_containment(s4, s1) == 0.5


def test_generate_anchor_options():
    page = CorpusPageItem(
        id="p-1",
        url="https://example.com/programmatic-seo",
        title="Complete Programmatic SEO Architecture Guide | Acme Corp",
        focus_keyword="programmatic seo",
    )

    primary, options = InternalLinkEngine.generate_anchor_options(page)
    assert primary.lower() == "programmatic seo"
    assert len(options) == 3

    types = [opt.anchor_type for opt in options]
    assert AnchorTextType.EXACT_MATCH in types
    assert AnchorTextType.PARTIAL_MATCH in types
    assert AnchorTextType.SEMANTIC_PHRASE in types

    # Check that brand suffix "| Acme Corp" was stripped in semantic phrase
    semantic_opt = next(o for o in options if o.anchor_type == AnchorTextType.SEMANTIC_PHRASE)
    assert "Acme Corp" not in semantic_opt.anchor_text
    assert "Complete Programmatic SEO Architecture Guide" in semantic_opt.anchor_text


# ---------------------------------------------------------------------------
# Unit Tests: Bidirectional Recommendations & Topic Clusters
# ---------------------------------------------------------------------------

def test_recommend_links_outgoing_and_incoming():
    target = CorpusPageItem(
        id="target-1",
        url="https://example.com/blog/technical-seo-checklist",
        title="The Ultimate Technical SEO Checklist for Developers",
        focus_keyword="technical seo",
        headings=[
            "Crawlability and Indexation",
            "Internal Linking Best Practices",
            "XML Sitemaps and Robots.txt",
        ],
        secondary_keywords=["internal links", "crawl budget"],
    )

    corpus = [
        CorpusPageItem(
            id="corpus-1",
            url="https://example.com/blog/internal-linking-strategies",
            title="Advanced Internal Linking Strategies to Boost Rankings",
            focus_keyword="internal links",
            headings=["Anchor Text Diversity", "Pillar Spoke Model"],
            secondary_keywords=["link equity", "seo architecture"],
        ),
        CorpusPageItem(
            id="corpus-2",
            url="https://example.com/blog/crawl-budget-optimization",
            title="How to Optimize Crawl Budget for Massive Web Apps",
            focus_keyword="crawl budget",
            headings=["Log Analysis", "Server Response Time"],
        ),
        CorpusPageItem(
            id="corpus-3",
            url="https://example.com/blog/cooking-recipes-pasta",
            title="Best Italian Pasta Recipes for Beginners",
            focus_keyword="pasta recipes",
        ),
    ]

    req = InternalLinkRequest(
        target_page=target,
        corpus=corpus,
        target_content="When setting up technical seo, configuring internal links and managing crawl budget is vital.",
        target_word_count=2000,
        max_outgoing=3,
        max_incoming=3,
    )

    resp = InternalLinkEngine.recommend_links(req)

    assert resp.target_id == "target-1"
    assert len(resp.outgoing_recommendations) >= 1
    # Check that outgoing targets are relevant (internal links / crawl budget, NOT pasta)
    outgoing_ids = [r.target_id for r in resp.outgoing_recommendations]
    assert "corpus-1" in outgoing_ids or "corpus-2" in outgoing_ids
    assert "corpus-3" not in outgoing_ids

    # Outgoing recommendation attributes
    first_out = resp.outgoing_recommendations[0]
    assert first_out.direction == "outgoing"
    assert first_out.relevance_score >= 0.15
    assert len(first_out.anchor_options) == 3

    # Incoming recommendations check
    assert len(resp.incoming_recommendations) >= 1
    first_in = resp.incoming_recommendations[0]
    assert first_in.direction == "incoming"
    assert first_in.target_id == "target-1"

    # Link density recommendation for 2,000 words: ~6 links
    assert resp.recommended_link_count == 6


def test_cluster_role_pillar_hub():
    target = CorpusPageItem(
        id="hub-1",
        url="https://example.com/seo",
        title="Complete Search Engine Optimization Guide",
        focus_keyword="seo",  # Short broad keyword
        headings=["Technical SEO", "Content SEO", "Off Page SEO"],
    )

    corpus = [
        CorpusPageItem(
            id="spoke-1",
            url="https://example.com/seo/technical",
            title="Technical SEO Blueprint",
            focus_keyword="technical seo",
        ),
        CorpusPageItem(
            id="spoke-2",
            url="https://example.com/seo/content",
            title="Content SEO Strategy",
            focus_keyword="content seo",
        ),
        CorpusPageItem(
            id="spoke-3",
            url="https://example.com/seo/local",
            title="Local SEO Checklist",
            focus_keyword="local seo",
        ),
    ]

    req = InternalLinkRequest(target_page=target, corpus=corpus)
    resp = InternalLinkEngine.recommend_links(req)

    assert resp.cluster_analysis.assigned_role == ClusterRole.PILLAR_HUB
    assert resp.cluster_analysis.spoke_count >= 2
    assert resp.cluster_analysis.is_orphan_risk is False


def test_cluster_role_spoke():
    target = CorpusPageItem(
        id="spoke-child",
        url="https://example.com/seo/programmatic-seo-for-ecommerce",
        title="Programmatic SEO for Ecommerce Brands",
        focus_keyword="programmatic seo ecommerce",
    )

    corpus = [
        CorpusPageItem(
            id="pillar-parent",
            url="https://example.com/seo/programmatic-seo",
            title="The Definitive Guide to Programmatic SEO",
            focus_keyword="programmatic seo",
        )
    ]

    req = InternalLinkRequest(target_page=target, corpus=corpus)
    resp = InternalLinkEngine.recommend_links(req)

    assert resp.cluster_analysis.assigned_role == ClusterRole.SPOKE
    assert resp.cluster_analysis.pillar_candidate_id == "pillar-parent"


def test_cluster_role_supporting_and_orphan():
    target = CorpusPageItem(
        id="orphan-page",
        url="https://example.com/unrelated-topic",
        title="Cryptocurrency Staking Rewards in 2026",
        focus_keyword="crypto staking",
    )

    corpus = [
        CorpusPageItem(
            id="seo-page",
            url="https://example.com/seo",
            title="Enterprise SEO Framework",
            focus_keyword="enterprise seo",
        )
    ]

    req = InternalLinkRequest(target_page=target, corpus=corpus)
    resp = InternalLinkEngine.recommend_links(req)

    assert resp.cluster_analysis.assigned_role == ClusterRole.SUPPORTING
    assert resp.cluster_analysis.is_orphan_risk is True


# ---------------------------------------------------------------------------
# Integration Tests: FastAPI Endpoints
# ---------------------------------------------------------------------------

def test_route_recommend_links_success(client):
    payload = {
        "target_page": {
            "id": "pg-101",
            "url": "https://example.com/blog/core-web-vitals",
            "title": "Optimizing Core Web Vitals for Modern Websites",
            "focus_keyword": "core web vitals",
            "headings": ["LCP Optimization", "CLS Prevention", "INP Latency"],
            "secondary_keywords": ["page speed", "web performance"],
        },
        "corpus": [
            {
                "id": "pg-102",
                "url": "https://example.com/blog/page-speed",
                "title": "Top 10 Page Speed Optimization Strategies",
                "focus_keyword": "page speed",
                "headings": ["Image Compression", "Caching Strategies"],
            },
            {
                "id": "pg-103",
                "url": "https://example.com/blog/inp-responsiveness",
                "title": "A Deep Dive into Interaction to Next Paint",
                "focus_keyword": "inp latency",
            }
        ],
        "target_content": "Enhancing page speed directly stabilizes INP latency and overall core web vitals.",
        "target_word_count": 1600,
        "max_outgoing": 5,
        "max_incoming": 5,
    }

    resp = client.post("/api/v1/links/recommendations", json=payload)
    assert resp.status_code == 200
    data = resp.json()

    assert data["target_id"] == "pg-101"
    assert "outgoing_recommendations" in data
    assert "incoming_recommendations" in data
    assert "cluster_analysis" in data
    assert "recommended_link_count" in data
    assert data["recommended_link_count"] >= 2


def test_route_get_rules_success(client):
    resp = client.get("/api/v1/links/rules")
    assert resp.status_code == 200
    data = resp.json()

    assert "link_density_standards" in data
    assert "anchor_text_diversity_targets" in data
    assert data["anchor_text_diversity_targets"]["exact_match_target_pct"] == 20.0
    assert "topic_cluster_architecture" in data


def test_route_recommend_validation_empty_corpus(client):
    payload = {
        "target_page": {
            "id": "pg-test",
            "title": "Test Title",
            "focus_keyword": "test keyword",
        },
        "corpus": [],  # Empty corpus violates min_length=1
    }
    resp = client.post("/api/v1/links/recommendations", json=payload)
    assert resp.status_code == 422


def test_route_recommend_validation_invalid_max_outgoing(client):
    payload = {
        "target_page": {
            "id": "pg-test",
            "title": "Test Title",
            "focus_keyword": "test keyword",
        },
        "corpus": [
            {
                "id": "pg-c1",
                "title": "Comp 1",
                "focus_keyword": "kw 1",
            }
        ],
        "max_outgoing": 100,  # Max is 20
    }
    resp = client.post("/api/v1/links/recommendations", json=payload)
    assert resp.status_code == 422
