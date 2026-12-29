"""
Comprehensive unit and integration test suite for Keyword Cannibalization Engine & API routes.
"""

import pytest
from fastapi.testclient import TestClient

from src.api.app import app
from src.api.cannibalization_engine import KeywordCannibalizationEngine
from src.api.schemas import (
    CannibalizationAction,
    CannibalizationRisk,
    CorpusPageItem,
    SearchIntent,
)


@pytest.fixture
def client():
    return TestClient(app)


# ---------------------------------------------------------------------------
# Unit Tests: Text Normalization & Tokenization
# ---------------------------------------------------------------------------


def test_normalize_and_tokenize():
    text = "The quick brown FOX, jumping over the lazy dog!!!"
    normalized = KeywordCannibalizationEngine.normalize_text(text)
    assert normalized == "the quick brown fox jumping over the lazy dog"

    tokens = KeywordCannibalizationEngine.tokenize(text, remove_stopwords=True)
    assert "quick" in tokens
    assert "brown" in tokens
    assert "fox" in tokens
    assert "the" not in tokens  # stopword removed

    raw_tokens = KeywordCannibalizationEngine.tokenize(text, remove_stopwords=False)
    assert "the" in raw_tokens

    # Empty text edge cases
    assert KeywordCannibalizationEngine.normalize_text("") == ""
    assert KeywordCannibalizationEngine.tokenize("") == []


def test_extract_ngrams():
    tokens = ["best", "seo", "audit", "tool"]
    bigrams = KeywordCannibalizationEngine.extract_ngrams(tokens, 2)
    assert "best seo" in bigrams
    assert "seo audit" in bigrams
    assert "audit tool" in bigrams
    assert len(bigrams) == 3

    assert KeywordCannibalizationEngine.extract_ngrams(["alone"], 2) == set()


# ---------------------------------------------------------------------------
# Unit Tests: Search Intent Classification
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text,expected_intent",
    [
        ("buy cheap enterprise crm software pricing", SearchIntent.TRANSACTIONAL),
        ("hire professional london seo agency quote", SearchIntent.TRANSACTIONAL),
        ("best crm software for startups vs salesforce review", SearchIntent.COMMERCIAL),
        ("top rated python web frameworks comparison", SearchIntent.COMMERCIAL),
        ("how to install postgresql on ubuntu step by step guide", SearchIntent.INFORMATIONAL),
        ("what is semantic search explained tutorial", SearchIntent.INFORMATIONAL),
        ("google cloud console login portal account", SearchIntent.NAVIGATIONAL),
        ("unknown query with zero standard keywords", SearchIntent.INFORMATIONAL),
    ],
)
def test_classify_search_intent(text, expected_intent):
    intent, confidence, indicators = KeywordCannibalizationEngine.classify_search_intent(text)
    assert intent == expected_intent
    assert 0.0 <= confidence <= 1.0
    assert isinstance(indicators, list)


def test_classify_search_intent_empty():
    intent, conf, ind = KeywordCannibalizationEngine.classify_search_intent("")
    assert intent == SearchIntent.INFORMATIONAL
    assert conf == 0.5
    assert ind == []


# ---------------------------------------------------------------------------
# Unit Tests: Similarity & Overlap Calculations
# ---------------------------------------------------------------------------


def test_jaccard_and_containment():
    s1 = {"seo", "agency", "london"}
    s2 = {"seo", "agency", "services"}
    jaccard = KeywordCannibalizationEngine.compute_jaccard_similarity(s1, s2)
    # Intersection: {seo, agency} (2), Union: {seo, agency, london, services} (4) -> 0.5
    assert jaccard == 0.5

    assert KeywordCannibalizationEngine.compute_jaccard_similarity(set(), s2) == 0.0
    assert KeywordCannibalizationEngine.compute_containment(set(), s2) == 0.0

    subset = {"seo", "audit"}
    superset = {"best", "seo", "audit", "guide"}
    assert KeywordCannibalizationEngine.compute_containment(subset, superset) == 1.0


def test_keyword_overlap_scoring():
    # Exact match
    assert KeywordCannibalizationEngine.compute_keyword_overlap("seo audit", "seo audit") == 1.0

    # Substring containment & partial overlap
    overlap = KeywordCannibalizationEngine.compute_keyword_overlap(
        "seo audit checklist", "comprehensive technical seo audit checklist 2026"
    )
    assert overlap > 0.5

    # Secondary keywords boost
    overlap_with_sec = KeywordCannibalizationEngine.compute_keyword_overlap(
        "running shoes",
        "running shoes",
        secondary1=["marathon footwear", "trail running"],
        secondary2=["marathon footwear", "racing flats"],
    )
    assert overlap_with_sec > 0.8

    # Completely disjoint
    assert KeywordCannibalizationEngine.compute_keyword_overlap("plumbing repair", "vegan recipes") == 0.0
    assert KeywordCannibalizationEngine.compute_keyword_overlap("", "anything") == 0.0


def test_title_overlap():
    t1 = "10 Best SEO Audit Tools for Small Businesses"
    t2 = "Best SEO Audit Tools for Small Businesses in 2026"
    sim = KeywordCannibalizationEngine.compute_title_overlap(t1, t2)
    assert sim > 0.6

    assert KeywordCannibalizationEngine.compute_title_overlap("", t2) == 0.0
    assert KeywordCannibalizationEngine.compute_title_overlap(t1, t1) == 1.0


def test_headings_overlap():
    h1 = ["Introduction", "What is an SEO Audit?", "Step by Step Checklist", "Recommended Tools"]
    h2 = ["What is an SEO Audit?", "Step by Step Checklist", "Pricing Plans", "Conclusion"]
    sim = KeywordCannibalizationEngine.compute_headings_overlap(h1, h2)
    assert sim > 0.3

    assert KeywordCannibalizationEngine.compute_headings_overlap([], h2) == 0.0


# ---------------------------------------------------------------------------
# Unit Tests: Page Comparison & Actions
# ---------------------------------------------------------------------------


def test_compare_pages_critical_merge():
    cand = CorpusPageItem(
        id="cand-1",
        title="Best SEO Services London - Affordable Pricing",
        focus_keyword="seo services london",
        headings=["Affordable SEO Services London", "Our Pricing Packages"],
        search_intent=SearchIntent.TRANSACTIONAL,
    )
    target = CorpusPageItem(
        id="target-1",
        title="Affordable SEO Services London - Pricing & Packages",
        focus_keyword="seo services london",
        headings=["Affordable SEO Services London", "SEO Pricing Packages"],
        search_intent=SearchIntent.TRANSACTIONAL,
    )

    conflict = KeywordCannibalizationEngine.compare_pages(cand, target)
    assert conflict.risk_score >= 80.0
    assert conflict.risk_level == CannibalizationRisk.CRITICAL
    assert conflict.action == CannibalizationAction.MERGE_CONTENT
    assert "Severe cannibalization risk" in conflict.reasoning


def test_compare_pages_differentiate_intent():
    cand = CorpusPageItem(
        id="cand-2",
        title="How to Choose the Right CRM Software: A Complete Guide",
        focus_keyword="crm software",
        headings=["What is CRM Software?", "Key Features to Look For"],
        search_intent=SearchIntent.INFORMATIONAL,
    )
    target = CorpusPageItem(
        id="target-2",
        title="Buy Enterprise CRM Software - Pricing & Plans",
        focus_keyword="crm software",
        headings=["Enterprise CRM Software Pricing", "Order Your License"],
        search_intent=SearchIntent.TRANSACTIONAL,
    )

    conflict = KeywordCannibalizationEngine.compare_pages(cand, target)
    assert conflict.candidate_intent == SearchIntent.INFORMATIONAL
    assert conflict.target_intent == SearchIntent.TRANSACTIONAL
    assert conflict.action == CannibalizationAction.DIFFERENTIATE_INTENT
    assert "Differentiate headings" in conflict.reasoning


def test_compare_pages_retarget_keyword():
    cand = CorpusPageItem(
        id="cand-3",
        title="Technical SEO Automation Architecture",
        focus_keyword="seo automation",
        headings=["Python Async Worker Pools", "SQLite Job Queueing System"],
    )
    target = CorpusPageItem(
        id="target-3",
        title="SEO Automation Case Studies for Ecommerce Brands",
        focus_keyword="seo automation",
        headings=["Shopify Revenue Growth", "Conversion Rate Optimization"],
    )

    conflict = KeywordCannibalizationEngine.compare_pages(cand, target)
    assert conflict.keyword_overlap >= 0.70
    assert conflict.action == CannibalizationAction.RETARGET_KEYWORD


def test_compare_pages_proceed_clean():
    cand = CorpusPageItem(
        id="cand-clean",
        title="Ultimate Guide to Sourdough Bread Baking",
        focus_keyword="sourdough bread baking",
        headings=["Flour Types", "Hydration Ratios", "Baking in Dutch Oven"],
    )
    target = CorpusPageItem(
        id="target-clean",
        title="Top 10 Kubernetes Monitoring Tools in 2026",
        focus_keyword="kubernetes monitoring tools",
        headings=["Prometheus Setup", "Grafana Dashboards"],
    )

    conflict = KeywordCannibalizationEngine.compare_pages(cand, target)
    assert conflict.risk_score < 40.0
    assert conflict.risk_level == CannibalizationRisk.LOW
    assert conflict.action == CannibalizationAction.PROCEED


# ---------------------------------------------------------------------------
# Unit Tests: Candidate Checking & Corpus Auditing
# ---------------------------------------------------------------------------


def test_check_candidate_corpus_filtering():
    candidate = CorpusPageItem(
        id="page-new",
        title="Best B2B Email Marketing Software Reviews",
        focus_keyword="b2b email marketing software",
        headings=["Top Email Tools", "Feature Comparison", "Pricing"],
    )
    corpus = [
        CorpusPageItem(
            id="page-1",
            title="Top B2B Email Marketing Software Reviews & Comparison",
            focus_keyword="b2b email marketing software",
            headings=["Top Email Tools", "Feature Comparison", "Pricing"],
        ),
        CorpusPageItem(
            id="page-2",
            title="How to Build High-Converting Landing Pages",
            focus_keyword="landing page design",
            headings=["Headline Best Practices", "Form Optimization"],
        ),
        CorpusPageItem(
            id="page-new",  # Self identity check
            title="Best B2B Email Marketing Software Reviews",
            focus_keyword="b2b email marketing software",
        ),
    ]

    res = KeywordCannibalizationEngine.check_candidate(candidate, corpus, threshold=40.0)
    assert res.conflicts_count == 1
    assert res.conflicts[0].target_id == "page-1"
    assert res.highest_risk_level in [CannibalizationRisk.HIGH, CannibalizationRisk.CRITICAL]
    assert res.overall_action in [CannibalizationAction.MERGE_CONTENT, CannibalizationAction.RETARGET_KEYWORD]


def test_audit_corpus_clusters():
    corpus = [
        CorpusPageItem(
            id="p1",
            title="Best Project Management Software 2026",
            focus_keyword="project management software",
            headings=["Top Tools", "Asana vs Jira"],
        ),
        CorpusPageItem(
            id="p2",
            title="Top Project Management Software Comparison",
            focus_keyword="project management software",
            headings=["Top Tools", "Monday vs ClickUp"],
        ),
        CorpusPageItem(
            id="p3",
            title="How to Bake Homemade Pizza Dough",
            focus_keyword="homemade pizza dough",
            headings=["Yeast Fermentation", "Oven Temperatures"],
        ),
        CorpusPageItem(
            id="p4",
            title="Best Homemade Pizza Dough Recipe",
            focus_keyword="homemade pizza dough",
            headings=["Yeast Fermentation", "Crispy Crust Tips"],
        ),
    ]

    res = KeywordCannibalizationEngine.audit_corpus(corpus, threshold=40.0)
    assert res.total_pages == 4
    assert res.cannibalization_clusters_count == 2
    assert res.conflict_pairs_count == 2
    assert len(res.clusters) == 2

    # Verify cluster content
    keywords = {c.primary_keyword for c in res.clusters}
    assert "project management software" in keywords
    assert "homemade pizza dough" in keywords


# ---------------------------------------------------------------------------
# Integration Tests: FastAPI Routes
# ---------------------------------------------------------------------------


def test_route_classify_intent(client):
    payload = {"query": "how to implement oauth2 in fastapi step by step guide"}
    response = client.post("/api/v1/cannibalization/classify-intent", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["detected_intent"] == "informational"
    assert data["confidence"] >= 0.70
    assert "how" in data["matched_indicators"] or "guide" in data["matched_indicators"]


def test_route_check_candidate(client):
    payload = {
        "candidate": {
            "id": "cand-route",
            "title": "Best Cloud Database Solutions in 2026",
            "focus_keyword": "cloud database solutions",
            "headings": ["Top Cloud Databases", "Postgres vs MySQL"],
        },
        "existing_corpus": [
            {
                "id": "target-route",
                "title": "Top Cloud Database Solutions Compared",
                "focus_keyword": "cloud database solutions",
                "headings": ["Top Cloud Databases", "AWS RDS vs Cloud SQL"],
            }
        ],
        "threshold": 30.0,
    }
    response = client.post("/api/v1/cannibalization/check", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["candidate_title"] == "Best Cloud Database Solutions in 2026"
    assert data["conflicts_count"] == 1
    assert data["conflicts"][0]["target_id"] == "target-route"
    assert data["highest_risk_score"] > 30.0


def test_route_audit_corpus(client):
    payload = {
        "pages": [
            {
                "id": "page-a",
                "title": "Affordable Accounting Software for Small Business",
                "focus_keyword": "accounting software",
            },
            {
                "id": "page-b",
                "title": "Best Accounting Software for Small Business",
                "focus_keyword": "accounting software",
            },
        ],
        "threshold": 40.0,
    }
    response = client.post("/api/v1/cannibalization/audit-corpus", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["total_pages"] == 2
    assert data["conflict_pairs_count"] == 1
    assert data["cannibalization_clusters_count"] == 1


def test_route_get_rules(client):
    response = client.get("/api/v1/cannibalization/rules")
    assert response.status_code == 200
    data = response.json()
    assert "scoring_weights" in data
    assert "risk_levels" in data
    assert "actions" in data
    assert "supported_intents" in data


def test_route_validation_error(client):
    # Missing required query field
    response = client.post("/api/v1/cannibalization/classify-intent", json={})
    assert response.status_code == 422
