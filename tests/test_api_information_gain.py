"""Tests for TASK-102: Information Gain, Citational Authority & AI Overview Fact-Density Engine.

Tests unit logic in InformationGainEngine, schema validations, and FastAPI endpoints
via TestClient.
"""

from __future__ import annotations

import pytest
from unittest.mock import patch
from fastapi.testclient import TestClient

from src.api.main import app
from src.api.information_gain_engine import InformationGainEngine
from src.api.schemas import (
    DecayUrgency,
    FluffCategory,
    FreshnessDecayRequest,
    FreshnessDecayResponse,
    InformationGainAuditRequest,
    InformationGainAuditResponse,
    InformationGainBand,
    InformationGainCatalogResponse,
    InformationGainCompareRequest,
    InformationGainCompareResponse,
    TopicFreshnessCategory,
)



@pytest.fixture
def client():
    """Create FastAPI TestClient."""
    return TestClient(app)


@pytest.fixture
def engine():
    """Instantiate InformationGainEngine."""
    return InformationGainEngine()


# ==============================================================================
# Engine Unit Tests
# ==============================================================================

class TestInformationGainEngineUnit:
    """Unit tests for core information gain, fact extraction, and fluff detection."""

    def test_split_sentences_handles_abbreviations(self, engine: InformationGainEngine):
        text = "In 2025, e.g. when testing latency, response time dropped. However, i.e. under load, p99 was 120 ms!"
        sentences = engine._split_sentences(text)
        assert len(sentences) == 2
        assert "e.g." in sentences[0]
        assert "i.e." in sentences[1]

    def test_tokenize(self, engine: InformationGainEngine):
        text = "AI-powered Search Engine Optimization in 2026!"
        tokens = engine._tokenize(text)
        assert "ai-powered" in tokens or "search" in tokens
        assert "2026" in tokens

    def test_audit_fluff_clean_prose(self, engine: InformationGainEngine):
        clean_text = (
            "PostgreSQL indexing reduced database latency by 45% during peak traffic. "
            "Composite B-tree indexes improved query throughput to 14,000 queries per second."
        )
        res = engine.audit_fluff(clean_text)
        assert res.fluff_count == 0
        assert res.fluff_density_pct == 0.0
        assert res.fluff_cleanliness_score == 100.0
        assert len(res.fluff_instances) == 0

    def test_audit_fluff_detected_cliches(self, engine: InformationGainEngine):
        fluffy_text = (
            "In today's fast-paced digital world, it goes without saying that SEO is a game changer. "
            "Let's delve into the rich tapestry of techniques. "
            "Needless to say, there is a plethora of methods to move the needle."
        )
        res = engine.audit_fluff(fluffy_text)
        assert res.fluff_count >= 5
        assert res.fluff_density_pct > 0.0
        assert res.fluff_cleanliness_score < 90.0

        categories = {inst.category for inst in res.fluff_instances}
        assert FluffCategory.PREAMBLE_FILLER in categories
        assert FluffCategory.SYNTHETIC_TRANSITION in categories
        assert FluffCategory.SUPERFICIAL_INTENSIFIER in categories
        assert FluffCategory.CLICHE_METAPHOR in categories

        # Check suggestions
        delve_match = next((m for m in res.fluff_instances if "delve" in m.phrase), None)
        assert delve_match is not None
        assert "examine" in delve_match.suggested_replacement

    def test_extract_facts_comprehensive(self, engine: InformationGainEngine):
        text = (
            "According to Stanford Research Institute, website conversion rates increased by 34.5% in Q3 2025. "
            "The engineering team reduced TTFB to 150 ms across 50,000 requests. "
            "Enterprise organizations invested $4.5 million USD into headless CMS architectures. "
            "Overall database query duration dropped by 18%."
        )
        metrics = engine.extract_facts(text)
        assert metrics.facts_count >= 5
        assert metrics.total_words > 20
        assert metrics.facts_per_100_words > 0.0
        assert metrics.fact_to_sentence_ratio > 0.0
        assert metrics.quotability_index > 50.0

        claim_types = {f.claim_type for f in metrics.extracted_facts}
        assert "percentage" in claim_types
        assert "currency" in claim_types
        assert "numerical_metric" in claim_types
        assert "benchmark" in claim_types
        assert "temporal_anchor" in claim_types
        assert "primary_study" in claim_types

    def test_extract_facts_zero_facts(self, engine: InformationGainEngine):
        text = "This is a purely conceptual explanation with no numbers or empirical data whatsoever."
        metrics = engine.extract_facts(text)
        assert metrics.facts_count == 0
        assert metrics.facts_per_100_words == 0.0
        assert metrics.quotability_index == 0.0

    def test_detect_structured_elements(self, engine: InformationGainEngine):
        markdown_text = """
# System Architecture

**BLUF**: Direct answer to user intent.

| Metric | Baseline | Optimized |
| --- | --- | --- |
| Latency | 350 ms | 120 ms |

Key steps:
- Configure edge caching
- Invalidate stale tags
* Warm CDN points of presence

```python
def optimize():
    return True
```
"""
        elements = engine.detect_structured_elements(markdown_text)
        assert elements["tables"] >= 1
        assert elements["list_items"] >= 3
        assert elements["code_blocks"] >= 1
        assert elements["definitions"] >= 1

    def test_compare_corpus_exceptional_novelty(self, engine: InformationGainEngine):
        target = (
            "We discovered an undocumented heuristic in Google's indexing pipeline called Semantic Delta Decay. "
            "By profiling 25,000 server logs, we measured a 42% faster re-crawl rate when emitting "
            "Surrogate-Key HTTP headers with ISO-8601 timestamps."
        )
        competitors = [
            "SEO involves keywords, meta tags, and backlinks to improve rankings.",
            "Make sure your site is fast, mobile friendly, and has good content for search engines.",
        ]
        res = engine.compare_corpus(target, competitors)
        assert res.baseline_documents_count == 2
        assert res.novel_unigrams_count > 10
        assert res.novel_information_ratio > 0.6
        assert res.information_gain_score > 60.0
        assert res.information_gain_band in (InformationGainBand.HIGH, InformationGainBand.EXCEPTIONAL)

    def test_compare_corpus_commodity_low_novelty(self, engine: InformationGainEngine):
        target = "SEO involves keywords, meta tags, and backlinks to improve search engine rankings."
        competitors = [
            "SEO involves keywords, meta tags, and backlinks to improve rankings in search engines.",
            "Keywords, backlinks, and meta tags improve rankings in SEO.",
        ]
        res = engine.compare_corpus(target, competitors)
        assert res.corpus_overlap_ratio > 0.5
        assert res.information_gain_band in (InformationGainBand.LOW, InformationGainBand.MODERATE)

    def test_audit_document_full(self, engine: InformationGainEngine):
        content = (
            "# PageSpeed Optimization Guide\n\n"
            "**Core Web Vitals**: Critical user experience metrics measured by Chrome.\n\n"
            "| Metric | Target |\n| --- | --- |\n| LCP | < 2.5 s |\n\n"
            "According to Google Web Dev, optimizing images reduced LCP by 45% in 2025. "
            "Average server response time was improved to 180 ms."
        )
        report = engine.audit_document(
            content=content,
            title="PageSpeed Guide",
            target_query="how to optimize lcp",
        )
        assert report.title == "PageSpeed Guide"
        assert report.target_query == "how to optimize lcp"
        assert report.fact_metrics.facts_count >= 3
        assert report.fluff_audit.fluff_cleanliness_score == 100.0
        assert report.quotability_score > 50.0
        assert report.ai_overview_inclusion_probability > 50.0
        assert len(report.actionable_recommendations) > 0

    def test_compare_competitors_full(self, engine: InformationGainEngine):
        target = (
            "Our benchmark of 1,000 ecommerce domains showed a 32% revenue increase with sub-second LCP. "
            "We analyzed 4.5 million pageviews in Q1 2026."
        )
        competitors = [
            "Page speed is important for ecommerce. Slow pages hurt user conversions and bounce rates.",
            "Fast websites convert better. Make sure your images are optimized.",
        ]
        res = engine.compare_competitors(
            target_content=target,
            competitor_contents=competitors,
            target_query="ecommerce page speed impact",
        )
        assert res.competitor_count == 2
        assert res.target_word_count > 10
        assert res.fact_density_advantage > 1.0
        assert len(res.recommendations) > 0

    def test_compare_competitors_competitor_advantage(self, engine: InformationGainEngine):
        target = "General article about website optimization without specific numbers."
        competitors = [
            "We measured 45% faster page rendering and 250 ms TTFB in Q3 2025 across 10,000 requests.",
            "According to Cloudflare, $2.5 million revenue increase was recorded with 99.9% uptime.",
        ]
        res = engine.compare_competitors(
            target_content=target,
            competitor_contents=competitors,
        )
        assert res.fact_density_advantage < 1.0
        assert any("Competitors average" in r for r in res.recommendations)

    def test_compare_corpus_without_headings_novel_terms(self, engine: InformationGainEngine):
        target = "Quantum annealing algorithms resolve combinatorial optimization bottlenecks."
        competitors = ["Classical computers run standard algorithms."]
        res = engine.compare_corpus(target, competitors)
        assert any("Novel topical terms" in angle for angle in res.unique_angles)

    def test_audit_document_low_and_moderate_bands(self, engine: InformationGainEngine):
        # Fluffy, no facts, no structure -> Low band
        fluffy_doc = (
            "In today's fast-paced digital world, it goes without saying that SEO is a game changer. "
            "Let's delve into the rich tapestry of things. "
            "Needless to say, there is a plethora of things."
        )
        report = engine.audit_document(fluffy_doc)
        assert report.information_gain_band in (InformationGainBand.LOW, InformationGainBand.MODERATE)
        assert report.quotability_score < 40.0
        assert any("Eliminate" in r for r in report.actionable_recommendations)

    def test_audit_document_perfect_coverage(self, engine: InformationGainEngine):
        # Document with high facts, zero fluff, table, definition
        perfect_doc = (
            "**Definition**: Throughput measures requests processed per second.\n\n"
            "| Tier | Latency |\n| --- | --- |\n| High | 100 ms |\n\n"
            "According to Stanford Lab, system efficiency grew by 45% in 2025 with $1.5 million budget. "
            "We observed 99.9% reliability across 50,000 queries."
        )
        report = engine.audit_document(perfect_doc)
        assert report.information_gain_band in (InformationGainBand.HIGH, InformationGainBand.EXCEPTIONAL)
        assert report.fact_metrics.facts_per_100_words >= 1.5


    def test_detect_outdated_signals_stale_phrases(self, engine: InformationGainEngine):
        text = (
            "As of recently, Google rolled out algorithmic updates. "
            "In recent times, site speed has become a key factor. "
            "At the time of writing, our team recorded positive lift."
        )
        signals = engine.detect_outdated_signals(text, reference_year=2026)
        assert len(signals) >= 3
        types = {s.signal_type for s in signals}
        assert "stale_temporal_phrase" in types
        assert all(s.recommended_action for s in signals)

    def test_detect_outdated_signals_obsolete_projections_and_years(self, engine: InformationGainEngine):
        text = (
            "Upcoming in 2021, the new Core Web Vitals standard was expected to roll out. "
            "Looking ahead to 2022, search engineers forecast rapid changes. "
            "In 2018, HTTP/2 adoption reached 30%."
        )
        signals = engine.detect_outdated_signals(text, reference_year=2026)
        assert len(signals) >= 3
        types = {s.signal_type for s in signals}
        assert "obsolete_projection" in types
        assert "obsolete_year_anchor" in types
        severities = {s.severity for s in signals}
        assert "critical" in severities
        assert "moderate" in severities

    def test_detect_outdated_signals_clean_text(self, engine: InformationGainEngine):
        clean_text = (
            "According to the 2026 Web Performance Report, modern compression algorithms "
            "reduced initial payload sizes by 28% across 10,000 domains."
        )
        signals = engine.detect_outdated_signals(clean_text, reference_year=2026)
        assert len(signals) == 0

    def test_evaluate_content_decay_breaking_news(self, engine: InformationGainEngine):
        # 14 days old breaking news should experience ~75% decay with 7-day half-life
        content = "Breaking news: Search console rolled out a major index reporting overhaul."
        result = engine.evaluate_content_decay(
            content=content,
            topic_category=TopicFreshnessCategory.BREAKING_NEWS,
            publication_date="2026-02-01",
            reference_year=2026,
        )
        assert result.half_life_days == 7
        assert result.document_age_days is not None
        assert result.half_life_decay_percentage > 50.0
        assert result.urgency in (DecayUrgency.CRITICAL_REFRESH, DecayUrgency.SCHEDULED_UPDATE)

    def test_evaluate_content_decay_rapid_evolution(self, engine: InformationGainEngine):
        # 90-day half-life for rapid evolution
        content = (
            "Upcoming in 2021, AI Overviews will replace featured snippets. "
            "As of recently, model latency decreased by 40%."
        )
        result = engine.evaluate_content_decay(
            content=content,
            topic_category=TopicFreshnessCategory.RAPID_EVOLUTION,
            publication_date="2025-01-01",
            reference_year=2026,
        )
        assert result.half_life_days == 90
        assert result.decay_risk_score > 50.0
        assert result.urgency == DecayUrgency.CRITICAL_REFRESH
        assert len(result.outdated_signals) >= 2
        assert len(result.refresh_priority_reasons) > 0

    def test_evaluate_content_decay_cyclical_annual(self, engine: InformationGainEngine):
        content = "Annual SEO Strategy Guide for Enterprise E-Commerce."
        result = engine.evaluate_content_decay(
            content=content,
            topic_category=TopicFreshnessCategory.CYCLICAL_ANNUAL,
            publication_date="2026-01-01",
            reference_year=2026,
        )
        assert result.half_life_days == 365
        assert result.decay_risk_score < 50.0

    def test_evaluate_content_decay_evergreen(self, engine: InformationGainEngine):
        content = "The mathematical foundation of PageRank relies on eigenvector centrality in directed graphs."
        result = engine.evaluate_content_decay(
            content=content,
            topic_category=TopicFreshnessCategory.EVERGREEN,
            publication_date="2024-01-01",
            reference_year=2026,
        )
        assert result.half_life_days == 1095
        assert result.urgency in (DecayUrgency.EVERGREEN, DecayUrgency.STABLE)

    def test_evaluate_content_decay_without_explicit_date(self, engine: InformationGainEngine):
        content = (
            "In 2021, our survey of 100 enterprise websites revealed slow database connections. "
            "In recent times, caching has become essential."
        )
        result = engine.evaluate_content_decay(
            content=content,
            topic_category=TopicFreshnessCategory.RAPID_EVOLUTION,
            publication_date=None,
            reference_year=2026,
        )
        assert result.document_age_days is not None
        assert "2021" in result.temporal_anchors_found
        assert result.decay_risk_score > 20.0

    def test_evaluate_freshness_decay_response(self, engine: InformationGainEngine):
        content = (
            "Looking ahead to 2023, automated testing frameworks will improve. "
            "Our benchmarks in 2020 demonstrated 15% latency reduction."
        )
        resp = engine.evaluate_freshness_decay_response(
            content=content,
            topic_category=TopicFreshnessCategory.RAPID_EVOLUTION,
            publication_date="2022-06-01",
            reference_year=2026,
        )
        assert resp.content_length == len(content)
        assert resp.word_count > 10
        assert resp.decay_risk_score >= 40.0
        assert len(resp.recommendations) >= 1
        assert "Content decay risk is" in resp.summary

    def test_audit_document_with_freshness_decay(self, engine: InformationGainEngine):
        outdated_doc = (
            "Upcoming in 2022, generative search engines will transform technical SEO. "
            "According to Google, p95 latency improved by 35% in 2021 across 10,000 queries."
        )
        report = engine.audit_document(
            content=outdated_doc,
            topic_category=TopicFreshnessCategory.RAPID_EVOLUTION,
            publication_date="2022-01-15",
            reference_year=2026,
        )
        assert report.decay_result is not None
        assert report.decay_result.urgency in (DecayUrgency.CRITICAL_REFRESH, DecayUrgency.SCHEDULED_UPDATE)
        assert any("decay risk" in rec for rec in report.actionable_recommendations)

    def test_get_catalog(self, engine: InformationGainEngine):
        catalog = engine.get_catalog()
        assert "US_10956521" in catalog.patent_principles
        assert "preamble_filler" in catalog.fluff_phrase_categories
        assert "percentages" in catalog.fact_extraction_heuristics
        assert "rapid_evolution" in catalog.qdf_half_life_benchmarks
        assert "obsolete_projections" in catalog.outdated_signal_patterns
        assert len(catalog.best_practices) >= 4



# ==============================================================================
# FastAPI Route Tests
# ==============================================================================

class TestInformationGainRoutes:
    """Test suite for /api/v1/information-gain FastAPI endpoints."""

    def test_audit_endpoint_success(self, client: TestClient):
        payload = {
            "content": (
                "# Database Performance Analysis\n\n"
                "**Definition**: Query latency is measured at the storage engine tier.\n\n"
                "According to Mozilla Performance Team, indexing reduced p95 latency by 54% in 2025. "
                "Throughput reached 15,000 requests per second across $1.2 million infrastructure."
            ),
            "title": "Database Optimization",
            "target_query": "reduce database query latency",
            "publication_date": "2026-09-01",
        }
        resp = client.post("/api/v1/information-gain/audit", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["title"] == "Database Optimization"
        assert data["fact_metrics"]["facts_count"] >= 3
        assert data["fluff_audit"]["fluff_cleanliness_score"] == 100.0
        assert data["quotability_score"] > 0.0
        assert data["information_gain_score"] > 0.0
        assert data["information_gain_band"] in ["low", "moderate", "high", "exceptional"]
        assert "analyzed_at" in data

    def test_audit_endpoint_with_competitor_corpus(self, client: TestClient):
        payload = {
            "content": "Novel research findings: 78% of edge workers achieve zero cold start with V8 isolates in 2026.",
            "competitor_corpus": [
                "Edge computing runs code closer to users. It reduces roundtrip latency.",
                "Serverless functions execute on demand.",
            ],
        }
        resp = client.post("/api/v1/information-gain/audit", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["corpus_comparison"] is not None
        assert data["corpus_comparison"]["baseline_documents_count"] == 2
        assert data["corpus_comparison"]["novel_unigrams_count"] > 0

    def test_audit_endpoint_empty_content_400(self, client: TestClient):
        payload = {"content": "   "}
        resp = client.post("/api/v1/information-gain/audit", json=payload)
        assert resp.status_code == 400
        assert "cannot be empty" in resp.json()["detail"]

    def test_audit_endpoint_internal_error_500(self, client: TestClient):
        with patch.object(InformationGainEngine, "audit_document", side_effect=RuntimeError("Engine failure")):
            payload = {"content": "Valid content for testing internal error"}
            resp = client.post("/api/v1/information-gain/audit", json=payload)
            assert resp.status_code == 500
            assert "Failed to execute Information Gain audit" in resp.json()["detail"]

    def test_compare_endpoint_success(self, client: TestClient):
        payload = {
            "target_content": (
                "Our experimental trial tested 500 domains and demonstrated a 40% reduction in bounce rate. "
                "According to Cloudflare Labs, Brotli compression saved 25% bandwidth in 2025."
            ),
            "competitor_contents": [
                "Brotli is a compression algorithm developed by Google to make web files smaller.",
                "Website speed improves user retention and search engine rankings.",
            ],
            "target_query": "brotli compression benefits",
        }
        resp = client.post("/api/v1/information-gain/compare", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["target_query"] == "brotli compression benefits"
        assert data["competitor_count"] == 2
        assert data["fact_density_advantage"] > 0.0
        assert len(data["comparison"]["unique_angles"]) >= 0
        assert len(data["recommendations"]) > 0

    def test_compare_endpoint_empty_target_400(self, client: TestClient):
        payload = {
            "target_content": "   ",
            "competitor_contents": ["Competitor article about web speed."],
        }
        resp = client.post("/api/v1/information-gain/compare", json=payload)
        assert resp.status_code == 400
        assert "Target content cannot be empty" in resp.json()["detail"]

    def test_compare_endpoint_empty_competitors_400(self, client: TestClient):
        # Empty list triggers pydantic validation min_length=1 or ValueError
        payload = {
            "target_content": "Valid target content",
            "competitor_contents": [],
        }
        resp = client.post("/api/v1/information-gain/compare", json=payload)
        assert resp.status_code == 422 or resp.status_code == 400

    def test_compare_endpoint_blank_competitor_doc_400(self, client: TestClient):
        payload = {
            "target_content": "Valid target content",
            "competitor_contents": ["   "],
        }
        resp = client.post("/api/v1/information-gain/compare", json=payload)
        assert resp.status_code == 400
        assert "cannot be empty" in resp.json()["detail"]

    def test_compare_endpoint_internal_error_500(self, client: TestClient):
        with patch.object(InformationGainEngine, "compare_competitors", side_effect=RuntimeError("Comparison failure")):
            payload = {
                "target_content": "Valid target",
                "competitor_contents": ["Competitor article content"],
            }
            resp = client.post("/api/v1/information-gain/compare", json=payload)
            assert resp.status_code == 500
            assert "Failed to execute competitor comparison" in resp.json()["detail"]

    def test_catalog_endpoint_success(self, client: TestClient):
        resp = client.get("/api/v1/information-gain/catalog")
        assert resp.status_code == 200
        data = resp.json()
        assert "US_10956521" in data["patent_principles"]
        assert "preamble_filler" in data["fluff_phrase_categories"]
        assert "percentages" in data["fact_extraction_heuristics"]
        assert "rapid_evolution" in data["qdf_half_life_benchmarks"]
        assert "obsolete_projections" in data["outdated_signal_patterns"]
        assert len(data["best_practices"]) >= 4

    def test_catalog_endpoint_internal_error_500(self, client: TestClient):
        with patch.object(InformationGainEngine, "get_catalog", side_effect=RuntimeError("Catalog failure")):
            resp = client.get("/api/v1/information-gain/catalog")
            assert resp.status_code == 500
            assert "Failed to retrieve catalog" in resp.json()["detail"]

    def test_freshness_decay_endpoint_success(self, client: TestClient):
        payload = {
            "content": (
                "Upcoming in 2021, the algorithm update will prioritize mobile experiences. "
                "In 2019, our team measured 25% lower bounce rates across 5,000 URLs."
            ),
            "topic_category": "rapid_evolution",
            "publication_date": "2021-03-15",
            "reference_year": 2026,
        }
        resp = client.post("/api/v1/information-gain/freshness-decay", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["topic_category"] == "rapid_evolution"
        assert data["decay_risk_score"] > 50.0
        assert data["urgency"] == "critical_refresh"
        assert len(data["decay_details"]["outdated_signals"]) >= 2
        assert len(data["recommendations"]) > 0
        assert "Content decay risk is" in data["summary"]

    def test_freshness_decay_endpoint_defaults(self, client: TestClient):
        payload = {
            "content": "A comprehensive guide to CSS flexbox layout and alignment properties.",
        }
        resp = client.post("/api/v1/information-gain/freshness-decay", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["topic_category"] == "rapid_evolution"
        assert data["decay_risk_score"] <= 20.0
        assert data["urgency"] in ("stable", "evergreen")

    def test_freshness_decay_endpoint_empty_content_400(self, client: TestClient):
        payload = {"content": "   "}
        resp = client.post("/api/v1/information-gain/freshness-decay", json=payload)
        assert resp.status_code == 400
        assert "cannot be empty" in resp.json()["detail"]

    def test_freshness_decay_endpoint_invalid_category_422(self, client: TestClient):
        payload = {
            "content": "Valid content",
            "topic_category": "non_existent_category",
        }
        resp = client.post("/api/v1/information-gain/freshness-decay", json=payload)
        assert resp.status_code == 422

    def test_freshness_decay_endpoint_internal_error_500(self, client: TestClient):
        with patch.object(InformationGainEngine, "evaluate_freshness_decay_response", side_effect=RuntimeError("Decay failure")):
            payload = {"content": "Valid content"}
            resp = client.post("/api/v1/information-gain/freshness-decay", json=payload)
            assert resp.status_code == 500
            assert "Failed to evaluate content decay" in resp.json()["detail"]

    def test_audit_endpoint_with_freshness_parameters(self, client: TestClient):
        payload = {
            "content": (
                "# Search Engine Updates\n\n"
                "Upcoming in 2021, Core Web Vitals launched as a ranking factor. "
                "In 2020, our research showed 40% speed improvements."
            ),
            "topic_category": "rapid_evolution",
            "publication_date": "2021-06-01",
            "reference_year": 2026,
        }
        resp = client.post("/api/v1/information-gain/audit", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["decay_result"] is not None
        assert data["decay_result"]["urgency"] == "critical_refresh"
        assert any("decay risk" in rec for rec in data["actionable_recommendations"])

