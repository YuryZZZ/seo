"""Comprehensive Tests for Field Automators 016 through 020."""

import os
import sys
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from automation.field_automators.field_016_automator import Field016Automator
from automation.field_automators.field_017_automator import Field017Automator
from automation.field_automators.field_018_automator import Field018Automator
from automation.field_automators.field_019_automator import Field019Automator
from automation.field_automators.field_020_automator import Field020Automator


# ==============================================================================
# FIELD 016: Image Optimization Status
# ==============================================================================

def test_field_016_standard_contract():
    automator = Field016Automator()
    assert automator.field_id == 16
    assert automator.name == "Field 016 Automator"

    ctx = {
        "featured_image_width": 1920,
        "featured_image_alt": "Hero banner image",
        "image_compressed": True,
    }
    res = automator.automate(ctx)
    assert res["is_optimized"] is True
    assert res["width"] == 1920
    assert res["has_alt_text"] is True
    assert res["compressed"] is True

    valid, err = automator.validate(res)
    assert valid is True
    assert err == ""

    score = automator.score(res)
    assert score == 1.0


def test_field_016_fallback_alt_and_unoptimized():
    automator = Field016Automator()

    # Using image_alt_text fallback and width below 1200
    ctx1 = {
        "featured_image_width": 800,
        "image_alt_text": "Secondary alt",
        "image_compressed": False,
    }
    res1 = automator.automate(ctx1)
    assert res1["is_optimized"] is False
    assert res1["width"] == 800
    assert res1["has_alt_text"] is True
    assert res1["compressed"] is False
    # score: 0.25 (base) + 0.25 (alt) = 0.5
    assert automator.score(res1) == 0.5

    # Missing alt text completely
    ctx2 = {
        "featured_image_width": 1200,
        "featured_image_alt": "",
        "image_alt_text": None,
        "image_compressed": True,
    }
    res2 = automator.automate(ctx2)
    assert res2["is_optimized"] is False
    assert res2["has_alt_text"] is False
    # score: 0.25 + 0.25 (width) + 0.25 (compressed) = 0.75
    assert automator.score(res2) == 0.75


def test_field_016_validation_and_scoring_errors():
    automator = Field016Automator()

    # Non-dict validation
    valid, err = automator.validate("string")
    assert not valid and "must be a dictionary" in err

    # Missing required keys
    valid, err = automator.validate({"is_optimized": True, "width": 1200})
    assert not valid and "missing key: has_alt_text" in err

    # Scoring non-dict
    assert automator.score("invalid") == 0.0


# ==============================================================================
# FIELD 017: Breadcrumb Schema
# ==============================================================================

def test_field_017_standard_contract():
    automator = Field017Automator()
    assert automator.field_id == 17

    ctx = {
        "canonical_url": "https://example.com/blog/seo-tips",
        "post_title": "SEO Tips 2026",
        "site_name": "TechBlog",
        "site_url": "https://example.com",
    }
    res = automator.automate(ctx)
    assert res["@context"] == "https://schema.org"
    assert res["@type"] == "BreadcrumbList"
    assert len(res["itemListElement"]) == 2
    assert res["itemListElement"][0]["name"] == "TechBlog"
    assert res["itemListElement"][0]["item"] == "https://example.com"
    assert res["itemListElement"][1]["name"] == "SEO Tips 2026"
    assert res["itemListElement"][1]["item"] == "https://example.com/blog/seo-tips"

    valid, err = automator.validate(res)
    assert valid is True
    assert err == ""

    score = automator.score(res)
    assert score == 1.0


def test_field_017_fallbacks_and_defaults():
    automator = Field017Automator()

    # Defaults without site_url (auto derived from url split)
    ctx = {
        "page_url": "https://company.org/services/auditing",
        "title": "Audit Services",
    }
    res = automator.automate(ctx)
    assert res["itemListElement"][0]["name"] == "Home"
    assert res["itemListElement"][0]["item"] == "https://company.org"
    assert res["itemListElement"][1]["name"] == "Audit Services"

    # Minimal empty context fallback
    res_empty = automator.automate({})
    assert res_empty["itemListElement"][0]["item"] == "https://example.com"
    assert res_empty["itemListElement"][1]["name"] == "Page"


def test_field_017_validation_and_scoring_errors():
    automator = Field017Automator()

    # Non-dict validation
    valid, err = automator.validate([])
    assert not valid and "must be a dictionary" in err

    # Wrong @type
    valid, err = automator.validate({"@type": "Article"})
    assert not valid and "@type must be BreadcrumbList" in err

    # Non-list or insufficient items
    valid, err = automator.validate({"@type": "BreadcrumbList", "itemListElement": "not-a-list"})
    assert not valid and "needs at least two list items" in err

    valid, err = automator.validate({"@type": "BreadcrumbList", "itemListElement": [{"position": 1}]})
    assert not valid and "needs at least two list items" in err

    # Scoring edge cases
    assert automator.score("not-a-dict") == 0.0

    # Partial valid schema missing schema.org context
    partial = {
        "@context": "https://other.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"position": 1, "item": "https://a.com"},
            {"position": 2, "item": "https://a.com/b"},
        ],
    }
    assert automator.score(partial) == 0.8


# ==============================================================================
# FIELD 018: Internal Links Count
# ==============================================================================

def test_field_018_from_list():
    automator = Field018Automator()
    assert automator.field_id == 18

    ctx = {"internal_links": ["/about", "/contact", "https://example.com/blog", "   ", ""]}
    count = automator.automate(ctx)
    assert count == 3

    valid, err = automator.validate(count)
    assert valid is True
    assert automator.score(count) == 0.6


def test_field_018_from_html_content():
    automator = Field018Automator()

    html = """
    <p>Read our <a href="/blog/post-1">first post</a> and our <a href="/guide">guide</a>.</p>
    <p>Also see <a href="https://example.com/pricing">Pricing</a> and <a href="https://other.com/ext">Out</a>.</p>
    """
    ctx = {"post_content": html}
    count = automator.automate(ctx)
    # 2 relative links + 2 absolute links (same-domain regex matches https?://[^/"\']+/[^"\']*)
    assert count >= 3

    assert automator.automate({"post_content": ""}) == 0
    assert automator.automate({}) == 0


def test_field_018_scoring_thresholds():
    automator = Field018Automator()
    assert automator.score(10) == 1.0
    assert automator.score(8) == 1.0
    assert automator.score(5) == 0.8
    assert automator.score(4) == 0.8
    assert automator.score(3) == 0.6
    assert automator.score(2) == 0.6
    assert automator.score(1) == 0.4
    assert automator.score(0) == 0.1
    assert automator.score(-1) == 0.0
    assert automator.score("string") == 0.0


def test_field_018_validation_errors():
    automator = Field018Automator()
    valid, err = automator.validate("5")
    assert not valid and "must be an integer" in err

    valid, err = automator.validate(-2)
    assert not valid and "cannot be negative" in err


# ==============================================================================
# FIELD 019: External Links Count
# ==============================================================================

def test_field_019_from_list():
    automator = Field019Automator()
    assert automator.field_id == 19

    ctx = {"external_links": ["https://wikipedia.org", "https://github.com", " "]}
    count = automator.automate(ctx)
    assert count == 2

    valid, err = automator.validate(count)
    assert valid is True
    assert automator.score(count) == 1.0


def test_field_019_from_html_content():
    automator = Field019Automator()

    html = """
    <p>External resource <a href="https://w3.org/spec">W3C</a> and <a href="http://schema.org">Schema</a>.</p>
    <a href="/local-page">Local</a>
    """
    ctx = {"post_content": html}
    count = automator.automate(ctx)
    assert count == 2

    assert automator.automate({"post_content": ""}) == 0
    assert automator.automate({}) == 0


def test_field_019_scoring_thresholds():
    automator = Field019Automator()
    assert automator.score(5) == 1.0
    assert automator.score(2) == 1.0
    assert automator.score(10) == 1.0
    assert automator.score(1) == 0.7
    assert automator.score(12) == 0.7
    assert automator.score(15) == 0.7
    assert automator.score(0) == 0.2
    assert automator.score(20) == 0.5
    assert automator.score(-1) == 0.0
    assert automator.score("not-int") == 0.0


def test_field_019_validation_errors():
    automator = Field019Automator()
    valid, err = automator.validate(3.14)
    assert not valid and "must be an integer" in err

    valid, err = automator.validate(-5)
    assert not valid and "cannot be negative" in err


# ==============================================================================
# FIELD 020: Technical SEO Summary
# ==============================================================================

def test_field_020_ready_summary():
    automator = Field020Automator()
    assert automator.field_id == 20

    ctx = {
        "canonical_url": "https://example.com/post",
        "robots_meta": "index, follow",
        "xml_sitemap_inclusion": True,
        "mobile_friendly": True,
        "schema_markup": {"@context": "https://schema.org", "@type": "Article"},
    }
    summary = automator.automate(ctx)
    assert "Technical SEO ready" in summary
    assert "all core checks passed" in summary

    valid, err = automator.validate(summary)
    assert valid is True
    assert err == ""

    score = automator.score(summary)
    assert score == 0.6  # base 0.3 + 0.3 ("ready")


def test_field_020_partial_summary():
    automator = Field020Automator()

    ctx = {
        "page_url": "http://insecure.example.com",
        "robots_directives": "noindex",
        "xml_sitemap_inclusion": False,
        "mobile_friendly": False,
        "schema_markup": None,
    }
    summary = automator.automate(ctx)
    assert "Technical SEO partial:" in summary
    assert "passed=" in summary
    assert "failed=" in summary

    valid, err = automator.validate(summary)
    assert valid is True

    score = automator.score(summary)
    assert score == 0.7  # base 0.3 + 0.2 ("passed=") + 0.2 ("failed=")


def test_field_020_validation_and_scoring_errors():
    automator = Field020Automator()

    valid, err = automator.validate("")
    assert not valid and "summary is required" in err

    valid, err = automator.validate("Short")
    assert not valid and "too short" in err

    valid, err = automator.validate("A" * 300)
    assert not valid and "too long" in err

    assert automator.score("") == 0.0
    assert automator.score(None) == 0.0
