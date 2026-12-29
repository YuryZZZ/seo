"""Comprehensive Test Suite for People Also Ask (PAA) & Search Intent Intelligence Engine (TASK-111).

Covers:
- Tokenization & Jaccard similarity metrics
- Multi-class Search Intent classification (Informational, Commercial, Transactional, Navigational, Local)
- SERP Feature weighting & Title semantic boost correlation
- Featured Snippet answer format heuristics (Paragraph, List, Table, Definition)
- PAA question tree clustering, Jaccard grouping & deduplication
- Direct BLUF answer synthesis & SEO H2 heading generation
- Schema.org FAQPage & QAPage JSON-LD generation with HTML tag auditing
- Authoritative Google search intent standards catalog
- FastAPI router endpoints, HTTP 400 validation, and HTTP 500 error handling
"""

from __future__ import annotations

from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from src.api.main import app
from src.api.paa_engine import PaaEngine
from src.api.schemas import (
    AnswerFormatType,
    FaqSchemaGenerateRequest,
    PaaClusterRequest,
    PaaQuestionItem,
    PaaSearchIntent as SearchIntent,
    SearchIntentClassifyRequest,
    SerpFeatureType,
)

client = TestClient(app)
engine = PaaEngine()


# ==============================================================================
# Unit Tests: Tokenization & Similarity
# ==============================================================================


def test_tokenize_and_similarity():
    tokens1 = engine.tokenize("How to optimize Core Web Vitals for SEO?")
    assert "optimize" in tokens1
    assert "core" in tokens1
    assert "vitals" in tokens1
    assert "seo" in tokens1
    assert "how" not in tokens1  # stopword removed

    # Without stopword removal
    tokens_raw = engine.tokenize("how to optimize", remove_stopwords=False)
    assert "how" in tokens_raw
    assert "to" in tokens_raw

    # Empty text
    assert engine.tokenize("") == set()
    assert engine.tokenize(None) == set()

    # Jaccard similarity
    set_a = {"core", "web", "vitals"}
    set_b = {"core", "web", "vitals"}
    assert engine.jaccard_similarity(set_a, set_b) == 1.0

    set_c = {"core", "web", "performance"}
    assert 0.4 < engine.jaccard_similarity(set_a, set_c) < 1.0

    assert engine.jaccard_similarity(set(), set_a) == 0.0
    assert engine.jaccard_similarity(set(), set()) == 0.0


# ==============================================================================
# Unit Tests: Search Intent Classification
# ==============================================================================


def test_classify_intent_lexical_dimensions():
    # Transactional
    res_trans = engine.classify_intent(
        SearchIntentClassifyRequest(query="buy running shoes discount coupon")
    )
    assert res_trans.primary_intent == SearchIntent.TRANSACTIONAL
    assert res_trans.intent_confidence >= 0.5
    assert any("buy" in s for s in res_trans.matched_signals)

    # Commercial
    res_comm = engine.classify_intent(
        SearchIntentClassifyRequest(query="best crm software reviews and comparison")
    )
    assert res_comm.primary_intent == SearchIntent.COMMERCIAL
    assert res_comm.intent_confidence >= 0.5
    assert any("best" in s for s in res_comm.matched_signals)

    # Informational
    res_info = engine.classify_intent(
        SearchIntentClassifyRequest(query="how to build a microservice tutorial guide")
    )
    assert res_info.primary_intent == SearchIntent.INFORMATIONAL
    assert res_info.intent_confidence >= 0.5
    assert any("how to" in s for s in res_info.matched_signals)

    # Navigational
    res_nav = engine.classify_intent(
        SearchIntentClassifyRequest(query="github login official site portal")
    )
    assert res_nav.primary_intent == SearchIntent.NAVIGATIONAL
    assert res_nav.intent_confidence >= 0.5

    # Local
    res_local = engine.classify_intent(
        SearchIntentClassifyRequest(query="emergency plumber near me open now")
    )
    assert res_local.primary_intent == SearchIntent.LOCAL
    assert res_local.intent_confidence >= 0.5


def test_classify_intent_serp_features_and_titles():
    # SERP features boosting transactional and local
    res = engine.classify_intent(
        SearchIntentClassifyRequest(
            query="macbook pro",
            serp_features=[
                SerpFeatureType.SHOPPING_ADS,
                SerpFeatureType.FEATURED_SNIPPET,
                SerpFeatureType.PEOPLE_ALSO_ASK,
            ],
            top_titles=[
                "Buy Apple MacBook Pro - Official Store",
                "Best MacBook Pro Reviews and Deals",
            ],
        )
    )
    assert res.primary_intent in [SearchIntent.TRANSACTIONAL, SearchIntent.COMMERCIAL, SearchIntent.INFORMATIONAL]
    assert len(res.matched_signals) > 0
    assert res.recommended_serp_strategy is not None

    # Local pack boost
    res_local_boost = engine.classify_intent(
        SearchIntentClassifyRequest(
            query="italian pasta restaurant",
            serp_features=[SerpFeatureType.LOCAL_PACK],
        )
    )
    assert res_local_boost.primary_intent == SearchIntent.LOCAL

    # Sitelinks boost
    res_sitelinks = engine.classify_intent(
        SearchIntentClassifyRequest(
            query="salesforce portal",
            serp_features=[SerpFeatureType.SITELINKS],
        )
    )
    assert res_sitelinks.primary_intent == SearchIntent.NAVIGATIONAL

    # Video carousel boost
    res_video = engine.classify_intent(
        SearchIntentClassifyRequest(
            query="guitar chords lesson",
            serp_features=[SerpFeatureType.VIDEO_CAROUSEL],
        )
    )
    assert res_video.primary_intent == SearchIntent.INFORMATIONAL


def test_classify_intent_empty_query():
    with pytest.raises(ValueError, match="Query string cannot be empty"):
        engine.classify_intent(SearchIntentClassifyRequest(query="   "))


# ==============================================================================
# Unit Tests: Answer Format & Heading Heuristics
# ==============================================================================


def test_determine_answer_format():
    assert engine.determine_answer_format("How to configure FastAPI router?") == AnswerFormatType.LIST
    assert engine.determine_answer_format("Best practices for Kubernetes deployment") == AnswerFormatType.LIST
    assert engine.determine_answer_format("What is an XML sitemap index?") == AnswerFormatType.DEFINITION
    assert engine.determine_answer_format("Define canonical URL in SEO") == AnswerFormatType.DEFINITION
    assert engine.determine_answer_format("Postgres vs MySQL comparison") == AnswerFormatType.TABLE
    assert engine.determine_answer_format("Cost of cloud hosting plans") == AnswerFormatType.TABLE
    assert engine.determine_answer_format("Why does Google crawl JavaScript?") == AnswerFormatType.PARAGRAPH
    assert engine.determine_answer_format("Can I use multiple canonical tags?") == AnswerFormatType.PARAGRAPH


def test_suggest_h2_and_synthesize_answer():
    h2 = engine.suggest_h2("how to optimize images for web?")
    assert h2.endswith("?")
    assert "Optimize" in h2

    h2_empty = engine.suggest_h2("  ")
    assert h2_empty == "Key Question Overview"

    # Definition snippet
    def_snippet = engine.synthesize_answer_snippet(
        "What is video SEO?", AnswerFormatType.DEFINITION, "video SEO"
    )
    assert "refers to" in def_snippet
    assert len(def_snippet.split()) < 58

    # List snippet
    list_snippet = engine.synthesize_answer_snippet(
        "How to audit sitemaps?", AnswerFormatType.LIST, "sitemap audit"
    )
    assert "1." in list_snippet
    assert len(list_snippet.split()) < 58

    # Table snippet
    tbl_snippet = engine.synthesize_answer_snippet(
        "Postgres vs MongoDB comparison", AnswerFormatType.TABLE, "databases"
    )
    assert "comparing" in tbl_snippet
    assert len(tbl_snippet.split()) < 58

    # Paragraph snippet
    p_snippet = engine.synthesize_answer_snippet(
        "Why is page speed important?", AnswerFormatType.PARAGRAPH, "page speed"
    )
    assert "depends on" in p_snippet
    assert len(p_snippet.split()) < 58


# ==============================================================================
# Unit Tests: PAA Question Clustering
# ==============================================================================


def test_cluster_questions_success():
    req = PaaClusterRequest(
        query="python web framework",
        questions=[
            PaaQuestionItem(question="   ", depth=1),  # empty text item to test skipping
            PaaQuestionItem(question="What is the best Python web framework?", depth=1),
            PaaQuestionItem(question="Which is the top Python web framework for APIs?", depth=1),
            PaaQuestionItem(question="How to build a web app in Python?", depth=1),
            PaaQuestionItem(question="Steps to create Python web application?", depth=2),
            PaaQuestionItem(question="FastAPI vs Django comparison?", depth=1),
            PaaQuestionItem(question="Difference between FastAPI and Django?", depth=2),
        ],
        similarity_threshold=0.3,
    )
    resp = engine.cluster_questions(req)

    assert resp.query == "python web framework"
    assert resp.total_questions == 7
    assert resp.deduplicated_count <= 4
    assert len(resp.clusters) > 0
    for cluster in resp.clusters:
        assert len(cluster.questions) > 0
        assert cluster.suggested_h2.endswith("?")
        assert len(cluster.recommended_answer_snippet.split()) < 58


def test_cluster_questions_validation_failures():
    with pytest.raises(ValueError, match="Query string cannot be empty"):
        engine.cluster_questions(
            PaaClusterRequest(
                query="   ",
                questions=[PaaQuestionItem(question="What is SEO?")],
            )
        )

    with pytest.raises(ValueError, match="Questions list cannot be empty"):
        engine.cluster_questions(
            PaaClusterRequest(
                query="valid query",
                questions=[],
            )
        )


# ==============================================================================
# Unit Tests: Schema.org FAQPage Structured Data Generation
# ==============================================================================


def test_generate_faq_schema_success():
    req = FaqSchemaGenerateRequest(
        questions=[
            PaaQuestionItem(
                question="What is an XML Sitemap?",
                answer="An XML sitemap is a machine-readable document listing critical URLs on your website to assist search engines in discovering and crawling content efficiently.",
            ),
            PaaQuestionItem(
                question="How often does Google crawl sitemaps?",
                answer="Google crawls XML sitemaps regularly based on website change frequency, domain crawl budget, and past update consistency.",
            ),
        ],
        schema_type="FAQPage",
    )
    resp = engine.generate_faq_schema(req)

    assert resp.rich_result_eligible is True
    assert resp.question_count == 2
    assert resp.json_ld["@type"] == "FAQPage"
    assert resp.json_ld["@context"] == "https://schema.org"
    assert len(resp.json_ld["mainEntity"]) == 2
    assert resp.json_ld["mainEntity"][0]["name"] == "What is an XML Sitemap?"
    assert '<script type="application/ld+json">' in resp.script_tag


def test_generate_qa_schema_and_warnings():
    req = FaqSchemaGenerateRequest(
        questions=[
            PaaQuestionItem(
                question="Brief answer question",
                answer="Too short.",  # <10 words triggers warning
            ),
            PaaQuestionItem(
                question="Disallowed HTML question",
                answer="This answer contains <script>alert(1)</script> and <iframe src='foo'></iframe> which are not permitted.",
            ),
            PaaQuestionItem(
                question="Overly verbose question",
                answer="Word " * 260,  # >250 words triggers warning
            ),
            PaaQuestionItem(
                question="   ",  # Missing question
                answer="Valid answer text.",
            ),
            PaaQuestionItem(
                question="Missing answer question",
                answer="   ",  # Missing answer
            ),
        ],
        schema_type="QAPage",
    )
    resp = engine.generate_faq_schema(req)

    assert resp.json_ld["@type"] == "QAPage"
    assert resp.rich_result_eligible is False
    assert any("very brief" in w for w in resp.validation_issues)
    assert any("Disallowed HTML tags" in w for w in resp.validation_issues)
    assert any("excessively long" in w for w in resp.validation_issues)
    assert any("Missing question text" in w for w in resp.validation_issues)
    assert any("Missing answer text" in w for w in resp.validation_issues)


def test_generate_faq_schema_empty_list():
    with pytest.raises(ValueError, match="Questions list cannot be empty"):
        engine.generate_faq_schema(FaqSchemaGenerateRequest(questions=[]))


def test_get_standards():
    standards = engine.get_standards()
    assert "Informational" in standards.intent_definitions
    assert "bluf_principle" in standards.featured_snippet_rules
    assert "dynamic_expansion" in standards.paa_mechanics
    assert "google_august_2023_update" in standards.faq_schema_guidelines


# ==============================================================================
# Integration Tests: FastAPI Endpoints
# ==============================================================================


def test_endpoint_classify_intent_success():
    payload = {
        "query": "best wireless noise cancelling headphones review",
        "serp_features": ["FEATURED_SNIPPET", "PEOPLE_ALSO_ASK"],
    }
    response = client.post("/api/v1/paa/classify-intent", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["primary_intent"] == "COMMERCIAL"
    assert data["intent_confidence"] > 0.0


def test_endpoint_classify_intent_empty():
    payload = {"query": "   "}
    response = client.post("/api/v1/paa/classify-intent", json=payload)
    assert response.status_code == 400
    assert "cannot be empty" in response.json()["detail"]


def test_endpoint_cluster_success():
    payload = {
        "query": "technical seo checklist",
        "questions": [
            {"question": "What is technical SEO?", "depth": 1},
            {"question": "How to perform technical SEO audit?", "depth": 1},
            {"question": "Steps for technical SEO audit?", "depth": 2},
        ],
    }
    response = client.post("/api/v1/paa/cluster", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["total_questions"] == 3
    assert len(data["clusters"]) >= 1


def test_endpoint_cluster_empty_query():
    payload = {
        "query": "   ",
        "questions": [{"question": "What is SEO?"}],
    }
    response = client.post("/api/v1/paa/cluster", json=payload)
    assert response.status_code == 400
    assert "cannot be empty" in response.json()["detail"].lower()


def test_endpoint_cluster_empty_questions():
    payload = {
        "query": "technical seo",
        "questions": [],
    }
    response = client.post("/api/v1/paa/cluster", json=payload)
    assert response.status_code == 400
    assert "cannot be empty" in response.json()["detail"].lower()


def test_endpoint_generate_faq_schema_success():
    payload = {
        "questions": [
            {
                "question": "What is schema markup?",
                "answer": "Schema markup is code placed on your website to help search engines provide informative results to users.",
            }
        ],
        "schema_type": "FAQPage",
    }
    response = client.post("/api/v1/paa/generate-faq-schema", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["rich_result_eligible"] is True
    assert data["question_count"] == 1


def test_endpoint_generate_faq_schema_empty():
    payload = {"questions": []}
    response = client.post("/api/v1/paa/generate-faq-schema", json=payload)
    assert response.status_code == 400
    assert "cannot be empty" in response.json()["detail"].lower()


def test_endpoint_get_standards():
    response = client.get("/api/v1/paa/standards")
    assert response.status_code == 200
    data = response.json()
    assert "intent_definitions" in data
    assert "featured_snippet_rules" in data


# ==============================================================================
# Error Handling: 500 Server Errors
# ==============================================================================


def test_endpoint_classify_intent_500():
    from src.api.routes import paa as paa_module

    with patch.object(
        paa_module.engine, "classify_intent", side_effect=RuntimeError("Intent model crashed")
    ):
        payload = {"query": "valid query"}
        response = client.post("/api/v1/paa/classify-intent", json=payload)
        assert response.status_code == 500
        assert "Search intent classification failed" in response.json()["detail"]


def test_endpoint_cluster_500():
    from src.api.routes import paa as paa_module

    with patch.object(
        paa_module.engine, "cluster_questions", side_effect=RuntimeError("Clustering crashed")
    ):
        payload = {
            "query": "valid query",
            "questions": [{"question": "Valid Question?"}],
        }
        response = client.post("/api/v1/paa/cluster", json=payload)
        assert response.status_code == 500
        assert "PAA question clustering failed" in response.json()["detail"]


def test_endpoint_generate_faq_schema_500():
    from src.api.routes import paa as paa_module

    with patch.object(
        paa_module.engine, "generate_faq_schema", side_effect=RuntimeError("Schema crashed")
    ):
        payload = {
            "questions": [{"question": "Q?", "answer": "Answer here."}],
        }
        response = client.post("/api/v1/paa/generate-faq-schema", json=payload)
        assert response.status_code == 500
        assert "FAQ schema generation failed" in response.json()["detail"]


def test_endpoint_get_standards_500():
    from src.api.routes import paa as paa_module

    with patch.object(
        paa_module.engine, "get_standards", side_effect=RuntimeError("Catalog lookup crashed")
    ):
        response = client.get("/api/v1/paa/standards")
        assert response.status_code == 500
        assert "Failed to retrieve PAA standards" in response.json()["detail"]
