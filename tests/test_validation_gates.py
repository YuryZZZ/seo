"""
Tests for 12 Validation Gates and GateRegistry in src.validation_gates.
"""
import pytest
from src.validation_gates import (
    GateResult,
    ValidationGate,
    GateRegistry,
    AI_TELL_WORDS,
)


@pytest.fixture
def registry():
    return GateRegistry()


# ── Registry & General Runner Tests ──────────────────────────────


def test_registry_initialization(registry):
    assert len(registry.gates) == 12
    assert "Helpful Content Self-Assessment" in registry.gates
    assert "Rich Results Validator" in registry.gates


def test_register_custom_gate(registry):
    custom_gate = ValidationGate(
        name="Custom Test Gate",
        rule=lambda data: GateResult(passed=True, message="Custom check passed"),
        action_on_fail="Fix custom issue",
    )
    registry.register_gate(custom_gate)
    assert "Custom Test Gate" in registry.gates
    res = registry.run_gate("Custom Test Gate", {})
    assert res.passed is True
    assert res.message == "Custom check passed"


def test_run_gate_not_found(registry):
    res = registry.run_gate("Non-Existent Gate", {})
    assert res.passed is False
    assert "not found" in res.message


def test_run_gate_exception_handling(registry):
    def failing_rule(data):
        raise RuntimeError("Unexpected failure")

    gate = ValidationGate(
        name="Error Gate",
        rule=failing_rule,
        action_on_fail="Handle error",
    )
    registry.register_gate(gate)
    res = registry.run_gate("Error Gate", {})
    assert res.passed is False
    assert "Error running gate 'Error Gate': Unexpected failure" in res.message


def test_run_all_gates_and_summary(registry):
    # Construct natural paragraphs of >300 words without excessive keyword repetition
    p1 = (
        "Modern search architecture requires aligning website structure with algorithmic and human expectations. "
        "Every page should serve a well-defined purpose, answering visitor queries with factual precision and thorough depth. "
        "Early discovery depends on crawl efficiency, responsive rendering, and clear visual hierarchy across mobile and desktop viewports. "
        "Site owners must prioritize user intent above artificial tricks or obsolete ranking tactics that degrade browsing satisfaction."
    )
    p2 = (
        "In my experience as an engineering specialist, technical infrastructure forms the bedrock of sustainable organic growth. "
        "Research shows that structured markup, canonical links, and fast server responses significantly assist crawler comprehension. "
        "When bots parse semantic tags accurately, indexing pipelines can extract key entities without ambiguity or duplicate errors. "
        "Regular audits prevent broken routes, unoptimized redirects, and orphan documents from wasting valuable crawl budgets."
    )
    p3 = (
        "Editorial standards also play an indispensable role in maintaining reader engagement and topical authority. "
        "Articles written by verifiable contributors with authentic domain experience naturally foster trust and visitor loyalty. "
        "Clear headings, concise introductory overviews, and illustrative media help breakdown complex topics into accessible insights. "
        "Citing reputable sources and supplying actionable steps further differentiates premier publications from thin AI scrapers."
    )
    p4 = (
        "Continuous performance monitoring completes the operational lifecycle of modern content strategy. "
        "Real-time analytics tools reveal how audiences discover, navigate, and convert across varied digital touchpoints. "
        "Correlating user feedback with engagement metrics reveals emerging trends, allowing proactive adjustments to topical coverage. "
        "Ultimately, delivering consistent quality and reliable guidance produces durable organic growth over long horizons."
    )
    p5 = (
        "Building semantic context involves connecting internal resources with coherent contextual links. "
        "Each outbound reference should offer supplementary value, pointing readers toward specialized data or corroborating references. "
        "Maintaining updated internal taxonomies ensures search engines and readers can seamlessly traverse related domain subject matter. "
        "As content libraries expand over time, periodic reviews ensure structural cohesiveness remains intact throughout the website."
    )
    p6 = (
        "Finally, governance policies maintain content relevance as industry standards evolve across iterations. "
        "Establishing recurring review schedules ensures data points, screenshots, and regulatory citations remain accurate. "
        "Proactively pruning outdated pages or merging duplicate articles protects domain equity from content decay. "
        "Sustainable success in organic discovery stems from persistent refinement and steadfast commitment to high editorial value."
    )
    paragraphs = [p1, p2, p3, p4, p5, p6]
    data = {
        "content": "\n\n".join(paragraphs),
        "author": {"name": "SEO Expert", "bio": "Over 10 years experience", "url": "https://example.com/author"},
        "schema": {
            "@type": "Article",
            "headline": "Comprehensive Guide to Search Optimization",
            "author": {"name": "SEO Expert"},
            "datePublished": "2026-09-04",
        },
        "h2_headings": [
            "What is modern SEO?",
            "How does algorithmic search work?",
            "Why is schema fidelity important?",
            "Implementation Strategy",
        ],
        "bluf": "SEO is the practice of optimizing content to earn organic discoverability and engagement.",
        "canonical_url": "https://example.com/page",
        "page_url": "https://example.com/page",
        "images": [
            {"src": "https://example.com/hero.jpg", "width": 1400, "alt": "Detailed diagram of SEO hierarchy"}
        ],
    }
    results = registry.run_all_gates(data)
    assert len(results) == 12
    summary = registry.get_summary(results)
    assert summary["failed_gates"] == []
    assert summary["failed"] == 0
    assert summary["passed"] == 12


# ── Gate 1: Helpful Content Self-Assessment ──────────────────────


def test_helpful_content_empty_and_fallback(registry):
    # No direct content, but phase_4 word count targets provided
    data = {"results": {"phase_4": {"word_count_targets": {"min_page_words": 1500}}}}
    res = registry.run_gate("Helpful Content Self-Assessment", data)
    assert res.passed is True
    assert res.details["word_count"] == 1500


def test_helpful_content_thin_and_unstructured(registry):
    data = {"content": "Too short single line without paragraphs"}
    res = registry.run_gate("Helpful Content Self-Assessment", data)
    assert res.passed is False
    assert any("thin" in issue for issue in res.details["issues"])
    assert any("structural paragraphs" in issue for issue in res.details["issues"])


def test_helpful_content_keyword_stuffing(registry):
    # Word repetition over 5% density
    stuffed_word = "optimization"
    words = [stuffed_word] * 30 + [f"otherword{i}" for i in range(70)]
    content = " ".join(words) + "\n\nParagraph 2\n\nParagraph 3\n\nParagraph 4"
    res = registry.run_gate("Helpful Content Self-Assessment", {"content": content})
    assert res.passed is False
    assert any("keyword stuffing" in issue for issue in res.details["issues"])


# ── Gate 2: Visible Schema Fidelity ──────────────────────────────


def test_visible_schema_missing(registry):
    res = registry.run_gate("Visible Schema Fidelity", {})
    assert res.passed is False
    assert "No schema markup found" in res.message


def test_visible_schema_dict_and_phase6(registry):
    res1 = registry.run_gate("Visible Schema Fidelity", {"schema": {"@type": "FAQPage"}})
    assert res1.passed is True
    assert res1.details["schema_types"] == ["FAQPage"]

    res2 = registry.run_gate(
        "Visible Schema Fidelity",
        {"results": {"phase_6": {"schema_types_generated": ["Article", "BreadcrumbList"]}}},
    )
    assert res2.passed is True
    assert "Article" in res2.details["schema_types"]


# ── Gate 3: Pinterest API V5 Payload ─────────────────────────────


def test_pinterest_payload_skipped_when_empty(registry):
    res = registry.run_gate("Pinterest API V5 Payload", {})
    assert res.passed is True
    assert res.details["skipped"] is True


def test_pinterest_payload_missing_required_fields(registry):
    res = registry.run_gate("Pinterest API V5 Payload", {"pinterest_payload": {"title": "Test Pin"}})
    assert res.passed is False
    assert "missing" in res.message.lower()


def test_pinterest_payload_length_limits(registry):
    long_pin = {
        "title": "A" * 105,
        "description": "B" * 505,
        "link": "https://example.com",
        "media_source": {"source_type": "image_url"},
    }
    res = registry.run_gate("Pinterest API V5 Payload", {"pinterest_payload": long_pin})
    assert res.passed is False
    assert len(res.details["issues"]) == 2


def test_pinterest_payload_valid(registry):
    valid_pin = {
        "title": "Valid Pin Title",
        "description": "Engaging description under 500 chars.",
        "link": "https://example.com/guide",
        "media_source": {"source_type": "image_url", "url": "https://example.com/img.jpg"},
    }
    res = registry.run_gate("Pinterest API V5 Payload", {"pinterest_payload": valid_pin})
    assert res.passed is True


# ── Gate 4: YouTube Captions Snippet ─────────────────────────────


def test_youtube_captions_skipped_no_video(registry):
    res = registry.run_gate("YouTube Captions Snippet", {"has_video": False})
    assert res.passed is True
    assert res.details["skipped"] is True


def test_youtube_captions_missing(registry):
    res = registry.run_gate("YouTube Captions Snippet", {"has_video": True, "youtube_captions": ""})
    assert res.passed is False
    assert "no captions" in res.message.lower()


def test_youtube_captions_present(registry):
    res = registry.run_gate(
        "YouTube Captions Snippet",
        {"has_video": True, "video_transcript": "0:01 Introduction to modern web search..."},
    )
    assert res.passed is True


# ── Gate 5: AI Signature Detection ───────────────────────────────


def test_ai_signature_empty(registry):
    res = registry.run_gate("AI Signature Detection", {})
    assert res.passed is True


def test_ai_signature_high_density(registry):
    content = "Let's dive into this realm and delve into the tapestry of the ever-evolving landscape."
    res = registry.run_gate("AI Signature Detection", {"content": content})
    assert res.passed is False
    assert "High AI signature density" in res.message
    assert len(res.details["tells_found"]) >= 3


def test_ai_signature_low_density_or_phase4(registry):
    content = "A clean and direct technical summary explaining how search indexes work."
    res = registry.run_gate("AI Signature Detection", {"content": content})
    assert res.passed is True

    res2 = registry.run_gate(
        "AI Signature Detection",
        {"results": {"phase_4": {"ai_tells_detected": ["delve", "realm", "tapestry"]}}},
    )
    assert res2.passed is False


# ── Gate 6: Image Size Policy (Google Discover) ──────────────────


def test_image_size_skipped_no_images(registry):
    res = registry.run_gate("Image Size Policy (Discover)", {})
    assert res.passed is True
    assert res.details["skipped"] is True


def test_image_size_undersized(registry):
    data = {
        "images": [
            {"src": "banner.jpg", "width": 800},
            {"src": "hero.jpg", "width": 1400},
        ]
    }
    res = registry.run_gate("Image Size Policy (Discover)", data)
    assert res.passed is False
    assert "1 images below 1200px" in res.message


def test_image_size_all_valid(registry):
    data = {
        "images": [
            {"src": "img1.jpg", "width": 1200},
            {"src": "img2.jpg", "width": 1920},
        ]
    }
    res = registry.run_gate("Image Size Policy (Discover)", data)
    assert res.passed is True


# ── Gate 7: Author E-E-A-T Credential ────────────────────────────


def test_author_eeat_no_signals(registry):
    res = registry.run_gate("Author E-E-A-T Credential", {})
    assert res.passed is False
    assert "No author or E-E-A-T signals found" in res.message


def test_author_eeat_direct_author_and_content_signals(registry):
    data = {
        "author": {"name": "Dr. Smith", "description": "SEO Researcher", "url": "https://example.com/drsmith"},
        "content": "According to research shows and data from clinical trials, I've worked as a certified specialist.",
    }
    res = registry.run_gate("Author E-E-A-T Credential", data)
    assert res.passed is True
    assert res.details["has_author_name"] is True
    assert len(res.details["eeat_signals"]) >= 3


def test_author_eeat_phase_signals(registry):
    data = {
        "results": {
            "phase_5": {"local_business_schema": True},
            "phase_6": {
                "schemas": [
                    {"type": "Organization"},
                    {"schema": {"author": {"name": "Editor In Chief", "url": "https://example.com/editor"}}},
                ]
            },
        }
    }
    res = registry.run_gate("Author E-E-A-T Credential", data)
    assert res.passed is True
    assert "organization_schema" in res.details["eeat_signals"]
    assert "local_business_schema" in res.details["eeat_signals"]


def test_author_eeat_author_string_schema(registry):
    data = {
        "results": {
            "phase_6": {
                "schemas": [
                    {"schema": {"author": "Jane Doe"}},
                ]
            }
        }
    }
    res = registry.run_gate("Author E-E-A-T Credential", data)
    assert res.passed is True


# ── Gate 8: H2 Question Ratio ────────────────────────────────────


def test_h2_ratio_skipped_no_data(registry):
    res = registry.run_gate("H2 Question Ratio", {})
    assert res.passed is True
    assert res.details["skipped"] is True


def test_h2_ratio_below_threshold(registry):
    data = {
        "h2_headings": [
            "Overview",
            "Technical Features",
            "Why Choose Us?",
            "Pricing Details",
        ]
    }
    res = registry.run_gate("H2 Question Ratio", data)
    assert res.passed is False
    assert res.details["ratio"] == 0.25


def test_h2_ratio_optimal_and_phase3_fallback(registry):
    data = {
        "results": {
            "phase_3": {
                "h2_questions": [
                    "What is search engine optimization?",
                    "How to optimize meta tags?",
                    "Implementation Steps",
                ]
            }
        }
    }
    res = registry.run_gate("H2 Question Ratio", data)
    assert res.passed is True
    assert res.details["ratio"] == pytest.approx(0.6666, 0.01)


# ── Gate 9: BLUF Presence ────────────────────────────────────────


def test_bluf_missing(registry):
    res = registry.run_gate("BLUF Presence", {})
    assert res.passed is False
    assert "No BLUF paragraph found" in res.message


def test_bluf_too_short(registry):
    res = registry.run_gate("BLUF Presence", {"bluf": "Short summary"})
    assert res.passed is False
    assert "BLUF too short" in res.message


def test_bluf_valid_and_phase4_and_first_paragraph_fallback(registry):
    # Direct valid
    res1 = registry.run_gate(
        "BLUF Presence",
        {"bluf": "Bottom line up front: technical SEO drives organic user discovery reliably."},
    )
    assert res1.passed is True

    # Phase 4 fallback
    res2 = registry.run_gate(
        "BLUF Presence",
        {"results": {"phase_4": {"bluf_paragraph": "Bottom line up front: high quality content wins."}}},
    )
    assert res2.passed is True

    # First paragraph fallback (>= 50 chars)
    res3 = registry.run_gate(
        "BLUF Presence",
        {"content": "This is a detailed lead paragraph introducing the topic with sufficient detail for readers.\n\nBody content."},
    )
    assert res3.passed is True
    assert res3.details["source"] == "first_paragraph"


# ── Gate 10: Alt Text Accessibility ──────────────────────────────


def test_alt_text_skipped_no_images(registry):
    res = registry.run_gate("Alt Text Accessibility", {})
    assert res.passed is True
    assert res.details["skipped"] is True


def test_alt_text_too_many_missing_or_generic(registry):
    data = {
        "images": [
            {"src": "img1.jpg", "alt": ""},
            {"src": "img2.jpg", "alt": "image"},
            {"src": "img3.jpg", "alt": "photo"},
            {"src": "img4.jpg", "alt": "Descriptive diagram"},
        ]
    }
    res = registry.run_gate("Alt Text Accessibility", data)
    assert res.passed is False
    assert "Alt text issues" in res.message


def test_alt_text_all_valid(registry):
    data = {
        "images": [
            {"src": "img1.jpg", "alt": "Architecture diagram illustrating data flow"},
            {"src": "img2.jpg", "alt": "Chart depicting search market share in 2026"},
        ]
    }
    res = registry.run_gate("Alt Text Accessibility", data)
    assert res.passed is True


# ── Gate 11: Canonical Integrity ─────────────────────────────────


def test_canonical_skipped_no_urls(registry):
    res = registry.run_gate("Canonical Integrity", {})
    assert res.passed is True
    assert res.details["skipped"] is True


def test_canonical_match_and_difference(registry):
    # Match with trailing slash difference
    res1 = registry.run_gate(
        "Canonical Integrity",
        {"canonical_url": "https://example.com/guide/", "page_url": "https://example.com/guide"},
    )
    assert res1.passed is True

    # Differing URL
    res2 = registry.run_gate(
        "Canonical Integrity",
        {"canonical_url": "https://example.com/canonical", "page_url": "https://example.com/page"},
    )
    assert res2.passed is True
    assert res2.details["match"] is False


# ── Gate 12: Rich Results Validator ──────────────────────────────


def test_rich_results_missing_schema(registry):
    res = registry.run_gate("Rich Results Validator", {})
    assert res.passed is False
    assert "No schema types found" in res.message


def test_rich_results_non_eligible_type(registry):
    res = registry.run_gate("Rich Results Validator", {"schema": {"@type": "Thing"}})
    assert res.passed is True
    assert "not rich-result eligible" in res.message


def test_rich_results_article_missing_fields(registry):
    res = registry.run_gate("Rich Results Validator", {"schema": {"@type": "Article", "headline": "Title"}})
    assert res.passed is False
    assert any("Article schema missing" in issue for issue in res.details["issues"])


def test_rich_results_faq_missing_fields(registry):
    res = registry.run_gate("Rich Results Validator", {"schema": {"@type": "FAQPage"}})
    assert res.passed is False
    assert any("FAQPage schema missing" in issue for issue in res.details["issues"])


def test_rich_results_valid(registry):
    schema = {
        "@type": "Article",
        "headline": "Full Guide to Search Optimization",
        "author": {"name": "Author"},
        "datePublished": "2026-09-04",
    }
    res = registry.run_gate("Rich Results Validator", {"schema": schema})
    assert res.passed is True
    assert "Article" in res.details["eligible_types"]
