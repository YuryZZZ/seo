"""Unit and integration tests for Content Creation, Programmatic Brief-to-Draft & Readability Engine.

Satisfies docs/PROJECT_SPEC.md Section 5 Phase 8.
"""

from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from src.api.app import app
from src.api.content_creator_engine import ContentCreatorEngine
from src.api.schemas import (
    ArticleBriefRequest,
    ArticleSectionPrompt,
    ContentTone,
    MetadataGenerationRequest,
    ReadabilityAuditRequest,
)

client = TestClient(app)


# ============================================================================
# Unit Tests: Syllable Counting & Phonetic Heuristics
# ============================================================================

def test_count_syllables_edge_cases():
    """Verify syllable counting across edge cases and phonetic patterns."""
    assert ContentCreatorEngine.count_syllables("") == 0
    assert ContentCreatorEngine.count_syllables("1234") == 0
    assert ContentCreatorEngine.count_syllables("---") == 0
    assert ContentCreatorEngine.count_syllables("the") == 1
    assert ContentCreatorEngine.count_syllables("cat") == 1
    assert ContentCreatorEngine.count_syllables("make") == 1  # silent 'e'
    assert ContentCreatorEngine.count_syllables("apple") == 2  # ends in 'le'
    assert ContentCreatorEngine.count_syllables("walked") == 1  # trailing 'ed'
    assert ContentCreatorEngine.count_syllables("started") == 2  # 'ted' preserves syllable
    assert ContentCreatorEngine.count_syllables("optimization") >= 4


# ============================================================================
# Unit Tests: Readability Metrics Calculation
# ============================================================================

def test_calculate_readability_empty():
    """Empty or non-text input yields zeroed metrics without crashing."""
    score = ContentCreatorEngine.calculate_readability("")
    assert score.word_count == 0
    assert score.sentence_count == 0
    assert score.flesch_reading_ease == 0.0
    assert score.reading_ease_band == "Very Confusing"


def test_calculate_readability_standard_text():
    """Standard English text produces valid FRE and FKGL metrics."""
    text = (
        "Good web content helps people learn new skills quickly. "
        "You should always write with clear words and simple ideas. "
        "However, you must also provide real value on every page you publish."
    )
    score = ContentCreatorEngine.calculate_readability(text)
    assert score.word_count > 20
    assert score.sentence_count == 3
    assert score.paragraph_count == 1
    assert 60.0 <= score.flesch_reading_ease <= 85.0
    assert score.reading_ease_band in ["Standard", "Fairly Easy"]
    assert score.transition_word_pct > 0.0  # Contains "However"


def test_calculate_readability_all_bands_and_long_sentences():
    """Verify all ease band thresholds and long sentence detection."""
    # Band >= 90: Very Easy
    s_very_easy = ContentCreatorEngine.calculate_readability("The cat sat on the rug. The dog had a red ball. We like to run in the sun.")
    assert s_very_easy.reading_ease_band == "Very Easy"

    # Band 80-89: Easy
    s_easy = ContentCreatorEngine.calculate_readability("The friendly puppy was happy to see his good friend in the park today.")
    assert s_easy.reading_ease_band in ["Easy", "Very Easy"]

    # Band 70-79: Fairly Easy
    s_fairly_easy = ContentCreatorEngine.calculate_readability(
        "She wrote a short story about her daily journey to the market and shared it with her family."
    )
    assert s_fairly_easy.reading_ease_band in ["Fairly Easy", "Easy"]

    # Band 60-69: Standard
    s_standard = ContentCreatorEngine.calculate_readability(
        "You should read this helpful article about how people learn to manage their money."
    )
    assert s_standard.reading_ease_band in ["Standard", "Fairly Easy", "Fairly Difficult"]

    # Band 50-59: Fairly Difficult
    s_fairly_diff = ContentCreatorEngine.calculate_readability(
        "Professional publications necessitate thoughtful organizational strategies and disciplined editorial governance."
    )
    assert s_fairly_diff.reading_ease_band in ["Fairly Difficult", "Difficult", "Very Confusing"]

    # Band 30-49: Difficult
    s_diff = ContentCreatorEngine.calculate_readability(
        "Implementing sophisticated architectural infrastructure requires comprehensive multifaceted engineering oversight."
    )
    assert s_diff.reading_ease_band in ["Difficult", "Very Confusing"]

    # Band < 30: Very Confusing
    s_confusing = ContentCreatorEngine.calculate_readability(
        "Search engine optimization encompasses algorithmic conceptualization, multi-dimensional categorization, "
        "and computational linguistics across distributed enterprise infrastructure."
    )
    assert s_confusing.reading_ease_band == "Very Confusing"

    # Long run-on sentence (>25 words)
    long_sentence = (
        "When implementing an enterprise content governance protocol across multiple digital marketing divisions, "
        "it is critically necessary to establish rigorous cross-functional alignment between search engine optimization "
        "specialists, copywriters, software engineers, and executive stakeholders to guarantee continuous performance growth."
    )
    long_score = ContentCreatorEngine.calculate_readability(long_sentence)
    assert long_score.long_sentences_count == 1
    assert long_score.avg_words_per_sentence > 25.0


def test_passive_voice_detection():
    """Verify detection of passive voice constructions with and without adverbs."""
    active_text = "The engineer wrote the clean code yesterday. The team deployed the update smoothly."
    active_score = ContentCreatorEngine.calculate_readability(active_text)
    assert active_score.passive_voice_pct == 0.0

    passive_text = (
        "The report was written by the technical analyst. "
        "The new feature was quickly completed by the development squad."
    )
    passive_score = ContentCreatorEngine.calculate_readability(passive_text)
    assert passive_score.passive_voice_pct == 100.0


# ============================================================================
# Unit Tests: Readability Audit Recommendations
# ============================================================================

def test_audit_readability_recommendations():
    """Audit generates targeted recommendations for suboptimal readability."""
    # Dense, passive, transition-poor text
    problematic_text = (
        "The complex architectural infrastructure specification documentation was systematically analyzed "
        "and comprehensively synthesized by senior engineering leadership in order to facilitate organizational cross-functional "
        "alignment across multiple disparate operational business units without proper transitional mechanisms."
    )
    req = ReadabilityAuditRequest(content=problematic_text)
    resp = ContentCreatorEngine.audit_readability(req)

    assert resp.readability.word_count > 20
    assert len(resp.recommendations) > 0
    rec_str = " ".join(resp.recommendations)
    assert "Flesch Reading Ease is low" in rec_str or "Detected" in rec_str or "Passive voice" in rec_str


def test_audit_readability_dense_paragraphs():
    """Dense single paragraph with >4.5 sentences triggers paragraph length warning."""
    dense_text = (
        "First, we analyze user query patterns. "
        "Second, we map intent to clear structural outlines. "
        "Third, we write engaging and concise paragraphs. "
        "Fourth, we verify quantitative readability scores. "
        "Fifth, we publish the finalized draft to production."
    )
    req = ReadabilityAuditRequest(content=dense_text)
    resp = ContentCreatorEngine.audit_readability(req)
    assert any("Average paragraph length" in r for r in resp.recommendations)


def test_audit_readability_clean_benchmark():
    """Well-balanced content receives positive benchmark confirmation."""
    clean_text = (
        "First, you should read this helpful article about how people learn to manage their money. "
        "Furthermore, you can find simple tips to improve your daily financial habits."
    )
    req = ReadabilityAuditRequest(content=clean_text)
    resp = ContentCreatorEngine.audit_readability(req)
    assert any("meet all enterprise publishing benchmarks" in r for r in resp.recommendations)


def test_audit_readability_high_fre_notice():
    """Very high FRE triggers notice regarding technical depth."""
    elementary_text = (
        "See Spot run. Run Spot run. Look at the dog. The dog is big. "
        "The dog is brown. We see the dog."
    )
    req = ReadabilityAuditRequest(content=elementary_text)
    resp = ContentCreatorEngine.audit_readability(req)
    assert any("Flesch Reading Ease is very high" in r for r in resp.recommendations)


# ============================================================================
# Unit Tests: Metadata Generation
# ============================================================================

def test_generate_metadata_with_brand():
    """Metadata generator creates ranked title and meta description candidates."""
    req = MetadataGenerationRequest(
        primary_keyword="semantic search",
        content_summary="Learn vector embeddings, knowledge graphs, and neural retrieval.",
        brand_name="SearchEngineRank",
    )
    resp = ContentCreatorEngine.generate_metadata(req)

    assert resp.primary_keyword == "semantic search"
    assert len(resp.title_candidates) == 4
    for tc in resp.title_candidates:
        assert "SearchEngineRank" in tc.title
        assert tc.char_count > 0
        assert tc.estimated_pixel_width > 0
        assert len(tc.power_words) > 0

    assert len(resp.meta_description_candidates) == 3
    for mc in resp.meta_description_candidates:
        assert mc.contains_keyword is True
        assert mc.contains_cta is True
        assert 100 <= mc.char_count <= 220


def test_generate_metadata_without_summary():
    """Metadata generator provides sensible fallback summary when empty."""
    req = MetadataGenerationRequest(primary_keyword="technical seo")
    resp = ContentCreatorEngine.generate_metadata(req)
    assert len(resp.title_candidates) == 4
    assert len(resp.meta_description_candidates) == 3
    assert all(mc.contains_keyword for mc in resp.meta_description_candidates)


# ============================================================================
# Unit Tests: Programmatic Draft Synthesis
# ============================================================================

def test_synthesize_draft_default_sections():
    """Synthesizing draft without explicit sections creates high-authority default structure."""
    req = ArticleBriefRequest(
        primary_keyword="programmatic seo",
        secondary_keywords=["page templates", "database automation", "keyword clusters"],
        search_intent="Informational",
        target_audience="SEO Engineers & Growth Leads",
        tone=ContentTone.AUTHORITATIVE,
        target_word_count=1000,
        include_faq=True,
        include_key_takeaways=True,
    )
    draft = ContentCreatorEngine.synthesize_draft(req)

    assert draft.word_count >= 400
    assert draft.reading_time_minutes > 1.0
    assert "# " in draft.markdown_content
    assert "## Key Takeaways" in draft.markdown_content
    assert "## Frequently Asked Questions" in draft.markdown_content
    assert len(draft.faqs) == 3
    assert draft.keyword_usage["programmatic seo"] >= 5
    assert "page templates" in draft.keyword_usage
    assert draft.readability.sentence_count > 10


def test_synthesize_draft_custom_sections_and_faqs():
    """Synthesizing draft with custom outline sections and targeted FAQs."""
    req = ArticleBriefRequest(
        primary_keyword="cloud run deployment",
        secondary_keywords=["docker container", "serverless scaling"],
        tone=ContentTone.TECHNICAL,
        sections=[
            ArticleSectionPrompt(
                heading="Containerizing the FastAPI Application",
                level=2,
                key_points=["Multi-stage Dockerfile", "Non-root user security"],
                target_keywords=["docker container"],
            ),
            ArticleSectionPrompt(
                heading="Configuring Cloud Run Auto-scaling and Concurrency",
                level=3,
                key_points=["Setting min and max instances", "Request timeout limits"],
                target_keywords=["serverless scaling"],
            ),
        ],
        include_faq=True,
        include_key_takeaways=False,
        faq_questions=["How much does Cloud Run cost per invocation?"],
    )
    draft = ContentCreatorEngine.synthesize_draft(req)

    assert "## Containerizing the FastAPI Application" in draft.markdown_content
    assert "### Configuring Cloud Run Auto-scaling and Concurrency" in draft.markdown_content
    assert "## Key Takeaways" not in draft.markdown_content
    assert len(draft.faqs) == 1
    assert draft.faqs[0]["question"] == "How much does Cloud Run cost per invocation?"


def test_synthesize_draft_no_faqs():
    """Draft synthesis gracefully respects include_faq=False."""
    req = ArticleBriefRequest(
        primary_keyword="core web vitals",
        include_faq=False,
        include_key_takeaways=True,
    )
    draft = ContentCreatorEngine.synthesize_draft(req)
    assert "## Frequently Asked Questions" not in draft.markdown_content
    assert len(draft.faqs) == 0


# ============================================================================
# Unit Tests: Authoritative Standards Catalog
# ============================================================================

def test_get_standards():
    """Ensure authoritative standards catalog returns structured benchmarks."""
    standards = ContentCreatorEngine.get_standards()
    assert "flesch_reading_ease" in standards.readability_benchmarks
    assert "h1_title" in standards.heading_guidelines
    assert "title_tag" in standards.seo_title_meta_rules
    assert len(standards.geo_bluf_principles) >= 4


# ============================================================================
# Integration Tests: FastAPI REST Endpoints
# ============================================================================

def test_api_synthesize_draft_endpoint():
    """POST /api/v1/content-creator/synthesize returns 200 OK and valid draft response."""
    payload = {
        "primary_keyword": "internal link graph",
        "secondary_keywords": ["pagerank", "crawl depth"],
        "search_intent": "Informational",
        "target_audience": "Technical SEOs",
        "tone": "authoritative",
        "target_word_count": 1200,
        "include_faq": True,
        "include_key_takeaways": True,
        "faq_questions": ["What is crawl depth?"],
    }
    response = client.post("/api/v1/content-creator/synthesize", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["selected_title"] != ""
    assert data["word_count"] > 0
    assert "internal link graph" in data["keyword_usage"]
    assert len(data["faqs"]) == 1


def test_api_audit_readability_endpoint():
    """POST /api/v1/content-creator/audit-readability returns 200 OK and metrics."""
    payload = {
        "content": "This is a clean and concise guide. It helps users understand key concepts quickly."
    }
    response = client.post("/api/v1/content-creator/audit-readability", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["readability"]["word_count"] > 10
    assert len(data["recommendations"]) > 0


def test_api_generate_metadata_endpoint():
    """POST /api/v1/content-creator/generate-metadata returns 200 OK and ranked candidates."""
    payload = {
        "primary_keyword": "vector search",
        "content_summary": "Guide to dense embeddings and cosine similarity.",
        "brand_name": "TechBrand",
    }
    response = client.post("/api/v1/content-creator/generate-metadata", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert len(data["title_candidates"]) == 4
    assert len(data["meta_description_candidates"]) == 3


def test_api_get_standards_endpoint():
    """GET /api/v1/content-creator/standards returns 200 OK with standards."""
    response = client.get("/api/v1/content-creator/standards")
    assert response.status_code == 200
    data = response.json()
    assert "readability_benchmarks" in data
    assert "geo_bluf_principles" in data


# ============================================================================
# Error Handling & Validation Tests
# ============================================================================

def test_api_validation_error_empty_keyword():
    """POST /synthesize with empty primary_keyword triggers 422 validation error."""
    payload = {
        "primary_keyword": "",
    }
    response = client.post("/api/v1/content-creator/synthesize", json=payload)
    assert response.status_code == 422


def test_api_500_error_handling():
    """API endpoints convert unexpected internal exceptions to sanitized HTTP 500 responses."""
    with patch.object(ContentCreatorEngine, "synthesize_draft", side_effect=RuntimeError("Synthesis crashed")):
        payload = {"primary_keyword": "test keyword"}
        response = client.post("/api/v1/content-creator/synthesize", json=payload)
        assert response.status_code == 500
        assert response.json()["detail"] == "Content synthesis error."
        assert "Synthesis crashed" not in response.text

    with patch.object(ContentCreatorEngine, "audit_readability", side_effect=RuntimeError("Audit crashed")):
        payload = {"content": "Sample content"}
        response = client.post("/api/v1/content-creator/audit-readability", json=payload)
        assert response.status_code == 500
        assert response.json()["detail"] == "Readability audit error."
        assert "Audit crashed" not in response.text

    with patch.object(ContentCreatorEngine, "generate_metadata", side_effect=RuntimeError("Meta crashed")):
        payload = {"primary_keyword": "test keyword"}
        response = client.post("/api/v1/content-creator/generate-metadata", json=payload)
        assert response.status_code == 500
        assert response.json()["detail"] == "Metadata generation error."
        assert "Meta crashed" not in response.text

    with patch.object(ContentCreatorEngine, "get_standards", side_effect=RuntimeError("Standards crashed")):
        response = client.get("/api/v1/content-creator/standards")
        assert response.status_code == 500
        assert response.json()["detail"] == "Standards retrieval error."
        assert "Standards crashed" not in response.text
