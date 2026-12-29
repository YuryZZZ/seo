"""Comprehensive test suite for Generative Engine Optimization (GEO) & LLM Citation Optimizer (TASK-102).

Tests cover:
- GeoOptimizerEngine unit methods (BLUF evaluation, empirical information gain, structural extractability,
  RAG semantic chunk diagnostics, multi-platform citation propensity, and BLUF synthesis).
- Edge cases, error handling, scoring boundary conditions, and functional aliases.
- Direct coroutine invocations for all route error branches.
- FastAPI endpoints in src/api/routes/geo_optimizer.py (200, 400, 422, and 500 error paths).
"""

from __future__ import annotations

from unittest.mock import patch
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from src.api.geo_optimizer_engine import (
    GeoOptimizerEngine,
    audit_geo_content,
    audit_rag_chunking,
    get_geo_benchmarks,
    synthesize_bluf_block,
)
from src.api.main import app
from src.api.routes.geo_optimizer import (
    audit_geo_content_endpoint,
    audit_rag_chunks_endpoint,
    synthesize_bluf_endpoint,
)
from src.api.schemas import (
    BlufSynthesisRequest,
    GeoAuditRequest,
    GeoPlatform,
    InformationGainGrade,
    RagChunkAuditRequest,
    RagChunkBoundaryRisk,
)


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


# =============================================================================
# Unit Tests: GeoOptimizerEngine.audit_content
# =============================================================================


def test_audit_content_comprehensive():
    """Test full GEO audit with optimal BLUF, high information gain, tables, lists, and headings."""
    content = (
        "Enterprise GEO optimization is defined as the strategic structuring of content to maximize "
        "direct citation by generative AI engines. It delivers an average 45.2% increase in organic AI visibility.\n\n"
        "## Key Industry Benchmarks in 2025\n\n"
        "According to research by Stanford University, $4.2 billion was invested into generative search engines in 2024. "
        "A survey of 1,200 enterprises found that 78.4% of B2B buyers consult Perplexity Pro before making software purchases.\n\n"
        "| Engine | Citation Frequency | Average Word Count |\n"
        "|---|---|---|\n"
        "| Google AI Overviews | 32.5% | 52 words |\n"
        "| Perplexity Pro | 41.8% | 145 words |\n"
        "| OpenAI SearchGPT | 25.7% | 68 words |\n\n"
        "### Strategic Remediation Steps\n\n"
        "- Prioritize Bottom Line Up Front (BLUF) direct answers within the top 60 words.\n"
        "- Incorporate at least 10 quantitative statistics per 1,000 words.\n"
        "- Ensure clean semantic markdown headings without relying on ambiguous pronouns.\n\n"
        "Quantitative benchmarks demonstrate that optimized schemas yield a 3.4x lift in crawler extraction."
    )

    request = GeoAuditRequest(
        content=content,
        target_query="What is enterprise GEO optimization?",
        url="https://example.com/geo-optimization-guide",
        platforms=[
            GeoPlatform.GOOGLE_AI_OVERVIEWS,
            GeoPlatform.PERPLEXITY_PRO,
            GeoPlatform.OPENAI_SEARCHGPT,
            GeoPlatform.CLAUDE_SONNET,
            GeoPlatform.GEMINI_PRO,
        ],
    )

    response = GeoOptimizerEngine.audit_content(request)

    assert response.url == "https://example.com/geo-optimization-guide"
    assert response.target_query == "What is enterprise GEO optimization?"
    assert response.total_word_count > 100
    assert response.bluf_score >= 80.0
    assert response.has_preamble_filler is False
    assert len(response.detected_fillers) == 0
    assert response.data_point_density_per_1k > 12.0
    assert response.information_gain_grade == InformationGainGrade.EXCEPTIONAL
    assert response.empirical_data_points_count >= 8
    assert response.structural_extractability_score >= 80.0
    assert response.composite_geo_score >= 80.0
    assert len(response.platform_scores) == 5
    assert len(response.chunks_diagnostics) >= 3
    assert len(response.recommendations) > 0
    assert "GEO Audit completed" in response.summary


def test_audit_content_empty_or_whitespace():
    """Test that empty or whitespace content raises ValueError."""
    with pytest.raises(ValueError, match="Audited content cannot be empty"):
        GeoOptimizerEngine.audit_content(GeoAuditRequest(content="   "))


def test_audit_content_with_filler_cliches():
    """Test detection of preamble conversational filler clichés and penalty application."""
    content = (
        "In today's digital landscape, when it comes to search engine optimization, it is widely known that "
        "ranking high is important. Without further ado, let us dive deep into the world of AI search.\n\n"
        "This is a revolutionary game changer that will unlock the potential of your website."
    )

    request = GeoAuditRequest(content=content)
    response = GeoOptimizerEngine.audit_content(request)

    assert response.has_preamble_filler is True
    assert "in today's digital landscape" in response.detected_fillers
    assert "when it comes to" in response.detected_fillers
    assert "it is widely known that" in response.detected_fillers
    assert "without further ado" in response.detected_fillers
    assert "dive deep into" in response.detected_fillers
    assert "game changer" in response.detected_fillers
    assert "unlock the potential" in response.detected_fillers
    assert response.bluf_score < 70.0
    assert any("filler clichés" in rec for rec in response.recommendations)


def test_audit_content_information_gain_classification():
    """Test information gain grading across all density tiers."""
    # Commodity (< 1.5 per 1k)
    commodity_text = "Content marketing is very helpful. Writing articles brings visitors. Good articles create interest."
    resp_commodity = GeoOptimizerEngine.audit_content(GeoAuditRequest(content=commodity_text))
    assert resp_commodity.information_gain_grade == InformationGainGrade.COMMODITY

    # Low (>= 1.5 and < 3.5 per 1k)
    low_text = "In 2025, search engines evolved significantly. " + "word " * 500
    resp_low = GeoOptimizerEngine.audit_content(GeoAuditRequest(content=low_text))
    assert resp_low.information_gain_grade == InformationGainGrade.LOW

    # Moderate (>= 3.5 and < 7.0 per 1k)
    mod_text = "In 2025, revenue grew by 15.4% across the entire industry. " + "word " * 400
    resp_mod = GeoOptimizerEngine.audit_content(GeoAuditRequest(content=mod_text))
    assert resp_mod.information_gain_grade == InformationGainGrade.MODERATE

    # Strong (>= 7.0 and < 12.0 per 1k)
    strong_text = "In 2025, conversion reached 12.5%, saving $50,000 across the enterprise platform. " + "filler " * 350
    resp_strong = GeoOptimizerEngine.audit_content(GeoAuditRequest(content=strong_text))
    assert resp_strong.information_gain_grade == InformationGainGrade.STRONG

    # Exceptional (>= 12.0 per 1k)
    exceptional_text = "In 2024 and 2025, conversion reached 12.5%, saving $50,000 across 4,000 queries, 3.4x lift."
    resp_exceptional = GeoOptimizerEngine.audit_content(GeoAuditRequest(content=exceptional_text))
    assert resp_exceptional.information_gain_grade == InformationGainGrade.EXCEPTIONAL


def test_audit_content_extractability_scoring():
    """Test extractability scoring for tables, bullet lists, numbered lists, headings, and bold."""
    content_raw = "Just plain text with no formatting at all. It is simple and lacks structural elements."
    resp_raw = GeoOptimizerEngine.audit_content(GeoAuditRequest(content=content_raw))
    assert resp_raw.structural_extractability_score == 50.0

    content_rich = (
        "## Overview\n\n"
        "1. First item\n"
        "2. Second item\n\n"
        "- Bullet one\n"
        "- Bullet two\n\n"
        "| Metric | Value |\n"
        "|---|---|\n"
        "| Rate | 10% |\n\n"
        "**Key Takeaway**: Formatting helps."
    )
    resp_rich = GeoOptimizerEngine.audit_content(GeoAuditRequest(content=content_rich))
    assert resp_rich.structural_extractability_score == 100.0


def test_audit_content_target_query_alignment():
    """Test BLUF scoring adjustments based on target query match in opening paragraph."""
    content = "Direct retrieval architectures allow vector databases to return relevant context swiftly."

    # High match
    resp_high = GeoOptimizerEngine.audit_content(
        GeoAuditRequest(content=content, target_query="direct retrieval architectures vector")
    )
    # Low match
    resp_low = GeoOptimizerEngine.audit_content(
        GeoAuditRequest(content=content, target_query="ecommerce shopping cart checkout checkout payment")
    )
    assert resp_high.bluf_score > resp_low.bluf_score

    # Short query tokens (length <= 3) ignored
    resp_short_query = GeoOptimizerEngine.audit_content(
        GeoAuditRequest(content=content, target_query="is to of")
    )
    assert resp_short_query.bluf_score > 0.0


def test_audit_content_bluf_length_penalties():
    """Test penalties for extremely short or bloated opening paragraphs."""
    short_content = "Too short."
    resp_short = GeoOptimizerEngine.audit_content(GeoAuditRequest(content=short_content))
    assert resp_short.bluf_score < 75.0

    bloated_p = "Word " * 130 + ".\n\nSecond paragraph."
    resp_bloated = GeoOptimizerEngine.audit_content(GeoAuditRequest(content=bloated_p))
    assert resp_bloated.bluf_score < 75.0


def test_audit_content_rag_chunk_risks():
    """Test RAG chunk diagnostic boundary risk detection (unanchored pronouns, length anomalies)."""
    content = (
        "This is an unanchored pronoun at document start with no preceding heading.\n\n"
        "## Clean Section\n\n"
        "They also start with a pronoun under a heading with sufficient context and explanatory detail "
        "to satisfy the minimum length threshold of forty words in total length for this semantic unit "
        "test validation scenario and here are extra descriptive terms to exceed the minimum threshold.\n\n"
        "Standard semantic text without any pronoun issues, optimal length and clean entity nouns."
    )
    resp = GeoOptimizerEngine.audit_content(GeoAuditRequest(content=content))
    chunks = resp.chunks_diagnostics

    assert len(chunks) == 3
    # Chunk 0: No heading + starts with 'This' -> HIGH risk
    assert chunks[0].starts_with_unanchored_pronoun is True
    assert chunks[0].detected_pronoun == "This"
    assert chunks[0].boundary_risk == RagChunkBoundaryRisk.HIGH
    assert chunks[0].recommendation is not None

    # Chunk 1: Has heading + starts with 'They' and >=40 words -> MODERATE risk
    assert chunks[1].starts_with_unanchored_pronoun is True
    assert chunks[1].nearest_heading == "Clean Section"
    assert chunks[1].boundary_risk == RagChunkBoundaryRisk.MODERATE

    # Chunk 2: Clean -> SAFE risk
    assert chunks[2].starts_with_unanchored_pronoun is False


def test_audit_content_custom_platforms():
    """Test auditing with specific custom platform subset."""
    content = "Optimized content for test query."
    request = GeoAuditRequest(
        content=content,
        platforms=[GeoPlatform.PERPLEXITY_PRO, GeoPlatform.CLAUDE_SONNET],
    )
    response = GeoOptimizerEngine.audit_content(request)
    assert len(response.platform_scores) == 2
    platforms_in_resp = {p.platform for p in response.platform_scores}
    assert platforms_in_resp == {GeoPlatform.PERPLEXITY_PRO, GeoPlatform.CLAUDE_SONNET}


def test_score_platform_all_models_and_tiers():
    """Test platform score calculation and ranking tiers for each individual model."""
    for platform in [
        GeoPlatform.GOOGLE_AI_OVERVIEWS,
        GeoPlatform.PERPLEXITY_PRO,
        GeoPlatform.OPENAI_SEARCHGPT,
        GeoPlatform.CLAUDE_SONNET,
        GeoPlatform.GEMINI_PRO,
    ]:
        score_high = GeoOptimizerEngine._score_platform(
            platform=platform,
            bluf_score=95.0,
            density_per_1k=15.0,
            extractability_score=95.0,
            has_preamble_filler=False,
            total_words=300,
        )
        assert score_high.ranking_tier in ["High Propensity", "Moderate Propensity"]
        assert len(score_high.key_strengths) > 0
        assert len(score_high.improvement_areas) > 0

        score_low = GeoOptimizerEngine._score_platform(
            platform=platform,
            bluf_score=20.0,
            density_per_1k=0.0,
            extractability_score=20.0,
            has_preamble_filler=True,
            total_words=50,
        )
        assert score_low.ranking_tier in ["Moderate Propensity", "Low Propensity"]


def test_internal_bluf_score_empty_paragraphs():
    """Test _calculate_bluf_score when text has no non-empty paragraphs."""
    score = GeoOptimizerEngine._calculate_bluf_score(
        content="\n\n   \n\n",
        target_query="",
        has_preamble_filler=False,
        detected_fillers=[],
    )
    assert score == 0.0


def test_internal_bluf_headings_only():
    """Test _calculate_bluf_score when text contains only markdown headings."""
    score = GeoOptimizerEngine._calculate_bluf_score(
        content="# Primary Title\n\n## Secondary Subtitle",
        target_query="",
        has_preamble_filler=False,
        detected_fillers=[],
    )
    assert score > 0.0


def test_internal_rag_chunks_empty():
    """Test _analyze_rag_chunks when text is empty."""
    chunks = GeoOptimizerEngine._analyze_rag_chunks("")
    assert chunks == []


def test_internal_rag_chunks_tokens_exceeding_600():
    """Test _analyze_rag_chunks when a chunk exceeds 600 estimated tokens."""
    long_chunk = "Database " * 500 + "."
    chunks = GeoOptimizerEngine._analyze_rag_chunks(long_chunk)
    assert len(chunks) == 1
    assert chunks[0].estimated_tokens > 600
    assert chunks[0].boundary_risk == RagChunkBoundaryRisk.MODERATE
    assert "Chunk length is excessive" in (chunks[0].recommendation or "")


def test_internal_rag_chunks_tokens_below_30():
    """Test _analyze_rag_chunks when a chunk has fewer than 30 estimated tokens."""
    short_chunk = "Database query."
    chunks = GeoOptimizerEngine._analyze_rag_chunks(short_chunk)
    assert len(chunks) == 1
    assert chunks[0].estimated_tokens < 30
    assert chunks[0].boundary_risk == RagChunkBoundaryRisk.MODERATE
    assert "Chunk is very short" in (chunks[0].recommendation or "")


# =============================================================================
# Unit Tests: GeoOptimizerEngine.synthesize_bluf
# =============================================================================


def test_synthesize_bluf_success():
    """Test successful BLUF answer block synthesis."""
    req = BlufSynthesisRequest(
        query="What are the key benefits of headless CMS architecture?",
        key_facts=[
            "Omnichannel content distribution across web, mobile, and IoT",
            "50% faster API response times compared to monolithic architectures",
            "Enhanced developer agility with decoupled frontend frameworks",
        ],
        word_limit=60,
    )
    res = GeoOptimizerEngine.synthesize_bluf(req)

    assert "headless CMS architecture is characterized by" in res.synthesized_bluf
    assert res.word_count <= 60
    assert res.key_facts_included == 3
    assert res.bluf_quality_score >= 80.0
    assert len(res.recommendations) >= 3


def test_synthesize_bluf_empty_query():
    """Test validation error on empty query."""
    with pytest.raises(ValueError, match="Target query cannot be empty"):
        GeoOptimizerEngine.synthesize_bluf(
            BlufSynthesisRequest(query="   ", key_facts=["Some fact."])
        )


def test_synthesize_bluf_empty_facts():
    """Test validation error on empty facts."""
    with pytest.raises(ValueError, match="At least one key factual point must be provided"):
        GeoOptimizerEngine.synthesize_bluf(
            BlufSynthesisRequest.model_construct(query="Valid query?", key_facts=[])
        )


def test_synthesize_bluf_cliche_penalty():
    """Test quality score penalty if synthesized block contains a filler cliché."""
    req = BlufSynthesisRequest(
        query="In today's digital landscape what happens?",
        key_facts=["It is a paradigm shift."],
        word_limit=60,
    )
    res = GeoOptimizerEngine.synthesize_bluf(req)
    assert res.bluf_quality_score < 75.0


def test_synthesize_bluf_short_word_count_penalty():
    """Test quality penalty when synthesized text is under 25 words."""
    req = BlufSynthesisRequest(
        query="What is SEO?",
        key_facts=["Search optimization."],
        word_limit=60,
    )
    res = GeoOptimizerEngine.synthesize_bluf(req)
    assert res.word_count < 25
    assert res.bluf_quality_score <= 80.0


# =============================================================================
# Unit Tests: GeoOptimizerEngine.audit_rag_chunks
# =============================================================================


def test_audit_rag_chunks_success():
    """Test RAG chunk audit with multiple paragraphs and boundary diagnostics."""
    content = (
        "Semantic search relies on dense vector embeddings to calculate cosine similarity.\n\n"
        "## Retrieval Mechanics\n\n"
        "This system matches queries against document chunks in milliseconds.\n\n"
        "Hierarchical indexing enables rapid top-k pruning during approximate nearest neighbors (ANN) search."
    )
    req = RagChunkAuditRequest(content=content, chunk_size_words=150)
    res = GeoOptimizerEngine.audit_rag_chunks(req)

    assert res.total_chunks == 3
    assert res.flagged_chunks_count >= 1
    assert res.average_chunk_words > 0.0
    assert len(res.chunks) == 3
    assert res.rag_readiness_score > 0.0
    assert len(res.recommendations) > 0
    assert "RAG Chunk Audit evaluated" in res.summary


def test_audit_rag_chunks_empty_content():
    """Test error when auditing empty content for RAG chunks."""
    with pytest.raises(ValueError, match="Content for RAG chunk audit cannot be empty"):
        GeoOptimizerEngine.audit_rag_chunks(RagChunkAuditRequest(content="   "))


def test_audit_rag_chunks_all_safe():
    """Test RAG chunk audit where all chunks are clean and optimal."""
    content = (
        "Explicit nouns start the first section cleanly without any pronouns or ambiguous demonstratives "
        "so that this paragraph easily contains more than thirty estimated tokens for safe retrieval.\n\n"
        "Database administrators optimize dense vector indices for sub-second retrieval performance across multiple distributed "
        "clusters while maintaining robust transactional guarantees, high throughput, and complete contextual isolation for enterprise operations."
    )
    req = RagChunkAuditRequest(content=content)
    res = GeoOptimizerEngine.audit_rag_chunks(req)
    assert res.flagged_chunks_count == 0
    assert res.rag_readiness_score == 100.0
    assert any("clean entity anchoring" in rec for rec in res.recommendations)


def test_synthesize_bluf_word_limit_truncation():
    """Test that BLUF synthesis truncates properly when facts exceed word limit."""
    req = BlufSynthesisRequest(
        query="What is generative search optimization?",
        key_facts=[
            "First major point describing generative search optimization in great technical detail with many elaborate words",
            "Second point expanding on vector retrieval mechanisms and high-dimensional semantic search indexes across data pipelines",
            "Third point demonstrating algorithmic relevance tuning with empirical experiments and statistical benchmarks",
            "Fourth point highlighting enterprise architectural considerations and multi-region deployment topologies",
        ],
        word_limit=35,
    )
    res = GeoOptimizerEngine.synthesize_bluf(req)
    assert res.word_count <= 36
    assert res.bluf_quality_score > 0.0


def test_audit_rag_chunks_oversized_chunk():
    """Test RAG chunk audit recommendations when oversized chunk is present."""
    oversized_content = "Word " * 350 + ".\n\nClean chunk with sufficient context."
    req = RagChunkAuditRequest(content=oversized_content, chunk_size_words=100)
    res = GeoOptimizerEngine.audit_rag_chunks(req)
    assert any("Split oversized paragraphs" in rec for rec in res.recommendations)


# =============================================================================
# Unit Tests: GeoOptimizerEngine.get_benchmarks & Functional Aliases
# =============================================================================


def test_get_benchmarks():
    """Test retrieval of authoritative GEO standards catalog."""
    catalog = GeoOptimizerEngine.get_benchmarks()
    assert "google_ai_overviews" in catalog.model_benchmarks
    assert "perplexity_pro" in catalog.model_benchmarks
    assert "openai_searchgpt" in catalog.model_benchmarks
    assert len(catalog.filler_phrases) > 10
    assert "information_gain" in catalog.citation_ranking_factors
    assert len(catalog.best_practices) >= 5


def test_functional_aliases():
    """Test module-level functional aliases for pipeline interoperability."""
    content = "Direct answer for testing aliases. It works as expected."
    req_audit = GeoAuditRequest(content=content)
    res_audit = audit_geo_content(req_audit)
    assert res_audit.total_word_count > 0

    req_bluf = BlufSynthesisRequest(query="What is test?", key_facts=["Fact 1", "Fact 2"])
    res_bluf = synthesize_bluf_block(req_bluf)
    assert res_bluf.word_count > 0

    req_chunk = RagChunkAuditRequest(content=content)
    res_chunk = audit_rag_chunking(req_chunk)
    assert res_chunk.total_chunks > 0

    catalog = get_geo_benchmarks()
    assert catalog.filler_phrases is not None


# =============================================================================
# Route Tests: FastAPI Endpoints (/api/v1/geo-optimizer/*)
# =============================================================================


def test_route_audit_success(client: TestClient):
    """Test POST /api/v1/geo-optimizer/audit 200 OK."""
    payload = {
        "content": (
            "Enterprise search optimization delivers a 35% higher citation rate in generative models.\n\n"
            "## Empirical Findings\n\n"
            "In 2025, over 5,000 businesses adopted automated GEO evaluation systems."
        ),
        "target_query": "Enterprise search optimization benefits",
        "url": "https://example.com/geo",
        "platforms": ["google_ai_overviews", "perplexity_pro"],
    }
    response = client.post("/api/v1/geo-optimizer/audit", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["url"] == "https://example.com/geo"
    assert data["bluf_score"] > 0
    assert len(data["platform_scores"]) == 2


def test_route_audit_empty_content_400(client: TestClient):
    """Test POST /api/v1/geo-optimizer/audit returns 400 when content is whitespace."""
    response = client.post("/api/v1/geo-optimizer/audit", json={"content": "   "})
    assert response.status_code == 400
    assert "Audited content cannot be empty" in response.json()["detail"]


def test_route_audit_invalid_payload_422(client: TestClient):
    """Test POST /api/v1/geo-optimizer/audit returns 422 for missing required content."""
    response = client.post("/api/v1/geo-optimizer/audit", json={})
    assert response.status_code == 422


def test_route_audit_internal_error_500(client: TestClient):
    """Test POST /api/v1/geo-optimizer/audit returns 500 when engine throws unexpected error."""
    with patch.object(GeoOptimizerEngine, "audit_content", side_effect=RuntimeError("Database lock failure")):
        response = client.post(
            "/api/v1/geo-optimizer/audit",
            json={"content": "Valid content for testing internal error."},
        )
        assert response.status_code == 500
        assert "Failed to execute GEO audit" in response.json()["detail"]


def test_route_synthesize_bluf_success(client: TestClient):
    """Test POST /api/v1/geo-optimizer/synthesize-bluf 200 OK."""
    payload = {
        "query": "What is vector database indexing?",
        "key_facts": [
            "Converts unstructured text into high-dimensional numerical vectors",
            "Enables approximate nearest neighbors (ANN) search with sub-10ms latency",
        ],
        "word_limit": 50,
    }
    response = client.post("/api/v1/geo-optimizer/synthesize-bluf", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["query"] == "What is vector database indexing?"
    assert data["word_count"] > 0
    assert data["bluf_quality_score"] > 0


def test_route_synthesize_bluf_empty_query_400(client: TestClient):
    """Test POST /api/v1/geo-optimizer/synthesize-bluf returns 400 when query is empty."""
    payload = {
        "query": "   ",
        "key_facts": ["Some fact."],
    }
    response = client.post("/api/v1/geo-optimizer/synthesize-bluf", json=payload)
    assert response.status_code == 400
    assert "Target query cannot be empty" in response.json()["detail"]


def test_route_synthesize_bluf_empty_facts_422(client: TestClient):
    """Test POST /api/v1/geo-optimizer/synthesize-bluf returns 422 when key_facts is empty."""
    payload = {
        "query": "Valid query?",
        "key_facts": [],
    }
    response = client.post("/api/v1/geo-optimizer/synthesize-bluf", json=payload)
    assert response.status_code == 422


def test_route_synthesize_bluf_invalid_limit_422(client: TestClient):
    """Test POST /api/v1/geo-optimizer/synthesize-bluf returns 422 when word_limit is out of range."""
    payload = {
        "query": "Valid query?",
        "key_facts": ["Some fact."],
        "word_limit": 10,  # Below min 30
    }
    response = client.post("/api/v1/geo-optimizer/synthesize-bluf", json=payload)
    assert response.status_code == 422


def test_route_synthesize_bluf_internal_error_500(client: TestClient):
    """Test POST /api/v1/geo-optimizer/synthesize-bluf returns 500 on unexpected exception."""
    with patch.object(GeoOptimizerEngine, "synthesize_bluf", side_effect=RuntimeError("Synthesis failure")):
        payload = {
            "query": "Valid query?",
            "key_facts": ["Some fact."],
        }
        response = client.post("/api/v1/geo-optimizer/synthesize-bluf", json=payload)
        assert response.status_code == 500
        assert "Failed to synthesize BLUF block" in response.json()["detail"]


def test_route_chunk_audit_success(client: TestClient):
    """Test POST /api/v1/geo-optimizer/chunk-audit 200 OK."""
    payload = {
        "content": (
            "Section one defines initial premises.\n\n"
            "Section two details experimental methodology and dataset configuration."
        ),
        "chunk_size_words": 150,
    }
    response = client.post("/api/v1/geo-optimizer/chunk-audit", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["total_chunks"] == 2
    assert data["rag_readiness_score"] >= 0.0


def test_route_chunk_audit_empty_content_400(client: TestClient):
    """Test POST /api/v1/geo-optimizer/chunk-audit returns 400 when content is whitespace."""
    response = client.post("/api/v1/geo-optimizer/chunk-audit", json={"content": "   "})
    assert response.status_code == 400
    assert "Content for RAG chunk audit cannot be empty" in response.json()["detail"]


def test_route_chunk_audit_invalid_chunk_size_422(client: TestClient):
    """Test POST /api/v1/geo-optimizer/chunk-audit returns 422 when chunk_size_words < 50."""
    response = client.post(
        "/api/v1/geo-optimizer/chunk-audit",
        json={"content": "Valid content.", "chunk_size_words": 20},
    )
    assert response.status_code == 422


def test_route_chunk_audit_internal_error_500(client: TestClient):
    """Test POST /api/v1/geo-optimizer/chunk-audit returns 500 on unexpected exception."""
    with patch.object(GeoOptimizerEngine, "audit_rag_chunks", side_effect=RuntimeError("RAG audit failure")):
        response = client.post(
            "/api/v1/geo-optimizer/chunk-audit",
            json={"content": "Valid content for RAG audit."},
        )
        assert response.status_code == 500
        assert "Failed to audit RAG chunk boundaries" in response.json()["detail"]


def test_route_get_benchmarks_success(client: TestClient):
    """Test GET /api/v1/geo-optimizer/benchmarks 200 OK."""
    response = client.get("/api/v1/geo-optimizer/benchmarks")
    assert response.status_code == 200
    data = response.json()
    assert "google_ai_overviews" in data["model_benchmarks"]
    assert len(data["filler_phrases"]) > 0


def test_route_get_benchmarks_internal_error_500(client: TestClient):
    """Test GET /api/v1/geo-optimizer/benchmarks returns 500 on unexpected exception."""
    with patch.object(GeoOptimizerEngine, "get_benchmarks", side_effect=RuntimeError("Catalog lookup error")):
        response = client.get("/api/v1/geo-optimizer/benchmarks")
        assert response.status_code == 500
        assert "Failed to retrieve GEO benchmarks catalog" in response.json()["detail"]


@pytest.mark.asyncio
async def test_route_direct_coroutine_validation_branches():
    """Test route handler validation error handling directly to cover internal ValueErrors."""
    # audit_geo_content_endpoint empty content branch
    with pytest.raises(HTTPException) as exc_info:
        await audit_geo_content_endpoint(GeoAuditRequest.model_construct(content=""))
    assert exc_info.value.status_code == 400
    assert "Audited content cannot be empty" in exc_info.value.detail

    # synthesize_bluf_endpoint empty key_facts branch
    with pytest.raises(HTTPException) as exc_info:
        await synthesize_bluf_endpoint(
            BlufSynthesisRequest.model_construct(query="Valid query?", key_facts=[])
        )
    assert exc_info.value.status_code == 400
    assert "At least one key factual point" in exc_info.value.detail

    # audit_rag_chunks_endpoint empty content branch
    with pytest.raises(HTTPException) as exc_info:
        await audit_rag_chunks_endpoint(RagChunkAuditRequest.model_construct(content=""))
    assert exc_info.value.status_code == 400
    assert "Content for RAG chunk audit cannot be empty" in exc_info.value.detail


def test_bluf_score_headings_only():
    """Test BLUF scoring when content contains only markdown headings."""
    headings_content = "# Main Header\n\n## Sub Header"
    score = GeoOptimizerEngine._calculate_bluf_score(
        content=headings_content,
        target_query="",
        has_preamble_filler=False,
        detected_fillers=[],
    )
    assert score >= 0.0
