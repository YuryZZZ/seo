"""Tests for field automators 001-005: Core Metadata & Social Automators."""

import os
import sys
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from automation.field_automators.field_001_automator import Field001Automator, POWER_WORDS
from automation.field_automators.field_002_automator import Field002Automator, CTA_PHRASES
from automation.field_automators.field_003_automator import Field003Automator, STOP_WORDS
from automation.field_automators.field_004_automator import Field004Automator, STRIP_PARAMS
from automation.field_automators.field_005_automator import Field005Automator


BASE_CONTEXT = {
    "focus_keyword": "technical seo",
    "keyword": "technical seo",
    "brand_name": "Acme SEO",
    "page_url": "https://example.com/guides/technical-seo?utm_source=google&valid_param=1#section",
    "canonical_url": "https://example.com/guides/technical-seo",
    "title": "Complete Technical SEO Guide for 2026",
    "meta_title": "Technical SEO: The Ultimate Guide (2026)",
    "meta_description": "Comprehensive guide to technical seo. Learn expert strategies, best practices, and proven tips to improve your results. Learn more.",
    "featured_image": "https://example.com/images/seo-banner.jpg",
    "site_name": "Acme SEO",
    "content_type": "guide",
    "year": "2026",
    "locale": "en_US",
    "twitter_handle": "@acmeseo",
}


def _assert_standard_contract(automator, context):
    value = automator.automate(context)
    valid, error = automator.validate(value)
    assert isinstance(valid, bool)
    assert isinstance(error, str)
    assert valid, f"Validation failed: {error}"
    score = automator.score(value)
    assert 0.0 <= score <= 1.0
    return value, score


# ==============================================================================
# FIELD 001: Meta Title Generator
# ==============================================================================

def test_field_001_standard_contract():
    automator = Field001Automator()
    value, score = _assert_standard_contract(automator, BASE_CONTEXT)
    assert "Technical Seo" in value
    assert len(value) <= 60
    assert score >= 0.5


def test_field_001_empty_keyword():
    automator = Field001Automator()
    assert automator.automate({}) == ""
    assert automator.score("") == 0.0
    valid, error = automator.validate("")
    assert not valid
    assert "required" in error.lower()


def test_field_001_brand_appending():
    automator = Field001Automator()
    ctx = {"focus_keyword": "seo", "brand_name": "Acme", "year": "2026"}
    value = automator.automate(ctx)
    assert "| Acme" in value or len(value) <= 60


def test_field_001_long_keyword_truncation():
    automator = Field001Automator()
    ctx = {
        "focus_keyword": "international enterprise search engine optimization strategies and techniques",
        "brand_name": "SuperBrandNameThatIsExtremelyLong",
    }
    value = automator.automate(ctx)
    assert len(value) <= 60
    assert value.endswith("...")


def test_field_001_validation_errors():
    automator = Field001Automator()
    # Too short (<20)
    valid, err = automator.validate("Short Title")
    assert not valid and "too short" in err.lower()

    # Too long (>65)
    valid, err = automator.validate("A" * 66)
    assert not valid and "too long" in err.lower()

    # All lowercase
    valid, err = automator.validate("all lowercase title that is long enough to pass length")
    assert not valid and "title case" in err.lower()


def test_field_001_scoring_branches():
    automator = Field001Automator()
    # Sub-optimal length (40-49 chars)
    title_45 = "SEO Guide: Proven Tips for Modern Webmasters"
    assert len(title_45) == 44
    score = automator.score(title_45)
    assert 0.0 < score <= 1.0

    # Optimal length with year and power word
    title_optimal = "Technical SEO: The Ultimate Guide for 2026 | Acme"
    score_opt = automator.score(title_optimal)
    assert score_opt >= 0.8


# ==============================================================================
# FIELD 002: Meta Description Generator
# ==============================================================================

def test_field_002_standard_contract():
    automator = Field002Automator()
    value, score = _assert_standard_contract(automator, BASE_CONTEXT)
    assert "technical seo" in value.lower()
    assert 50 <= len(value) <= 165
    assert score >= 0.5


def test_field_002_empty_keyword():
    automator = Field002Automator()
    assert automator.automate({}) == ""
    assert automator.score("") == 0.0
    valid, error = automator.validate("")
    assert not valid
    assert "required" in error.lower()


def test_field_002_content_types():
    automator = Field002Automator()
    types = ["howto", "review", "list", "guide"]
    for ct in types:
        ctx = {"focus_keyword": "python testing", "content_type": ct}
        desc = automator.automate(ctx)
        valid, err = automator.validate(desc)
        assert valid, f"Failed for {ct}: {err}"


def test_field_002_bluf_integration():
    automator = Field002Automator()
    # BLUF with keyword present
    ctx1 = {
        "focus_keyword": "docker",
        "bluf": "Docker containers provide lightweight virtualization for applications across environments."
    }
    desc1 = automator.automate(ctx1)
    assert "docker" in desc1.lower()
    assert len(desc1) <= 160

    # BLUF without keyword present (should prepend)
    ctx2 = {
        "focus_keyword": "kubernetes",
        "bluf": "This guide explains cluster scaling and pod management for high availability architectures."
    }
    desc2 = automator.automate(ctx2)
    assert desc2.startswith("Kubernetes:")

    # Long BLUF truncation (>160)
    long_bluf = "This is a very comprehensive architectural overview that goes on and on " * 5
    ctx3 = {"focus_keyword": "cloud", "bluf": long_bluf}
    desc3 = automator.automate(ctx3)
    assert len(desc3) <= 160
    assert desc3.endswith("...")


def test_field_002_validation_errors():
    automator = Field002Automator()
    # Too short (<50)
    valid, err = automator.validate("Too short description.")
    assert not valid and "too short" in err.lower()

    # Too long (>165)
    valid, err = automator.validate("A" * 166)
    assert not valid and "too long" in err.lower()

    # Contains double quotes
    valid, err = automator.validate('A valid length description that unfortunately contains "quotes" which break HTML.')
    assert not valid and "double quotes" in err.lower()


def test_field_002_scoring_nuances():
    automator = Field002Automator()
    # Length between 120 and 149
    desc_mid = "Comprehensive guide to technical seo. Learn expert strategies and best practices to improve results today."
    score_mid = automator.score(desc_mid)
    assert 0.0 < score_mid <= 1.0


# ==============================================================================
# FIELD 003: URL Slug Generator
# ==============================================================================

def test_field_003_standard_contract():
    automator = Field003Automator()
    value, score = _assert_standard_contract(automator, BASE_CONTEXT)
    assert value == "technical-seo"
    assert score >= 0.6


def test_field_003_empty_input():
    automator = Field003Automator()
    assert automator.automate({}) == ""
    assert automator.score("") == 0.0
    valid, err = automator.validate("")
    assert not valid
    assert "required" in err.lower()


def test_field_003_stop_words_and_special_chars():
    automator = Field003Automator()
    ctx = {"title": "The Ultimate & Definitive Guide To Python 3.12 In 2026!"}
    slug = automator.automate(ctx)
    assert "the" not in slug.split("-")
    assert "&" not in slug
    assert "!" not in slug
    assert slug.islower()


def test_field_003_word_limiting_and_length():
    automator = Field003Automator()
    ctx = {
        "focus_keyword": "cloud computing",
        "title": "A Complete Comprehensive Enterprise Cloud Computing Architecture Blueprint For Scale"
    }
    slug = automator.automate(ctx)
    words = slug.split("-")
    assert len(words) <= 5
    assert len(slug) <= 75


def test_field_003_validation_errors():
    automator = Field003Automator()
    # Leading hyphen
    valid, err = automator.validate("-leading-hyphen")
    assert not valid

    # Trailing hyphen
    valid, err = automator.validate("trailing-hyphen-")
    assert not valid

    # Consecutive hyphens
    valid, err = automator.validate("double--hyphens")
    assert not valid and "consecutive" in err.lower()

    # Too short (<3)
    valid, err = automator.validate("ab")
    assert not valid and "too short" in err.lower()

    # Too long (>75)
    valid, err = automator.validate("a" * 76)
    assert not valid and "too long" in err.lower()

    # Too many segments (>7)
    valid, err = automator.validate("one-two-three-four-five-six-seven-eight")
    assert not valid and "too many segments" in err.lower()


def test_field_003_scoring():
    automator = Field003Automator()
    # 3-word slug without numbers or leading year
    slug = "best-seo-practices"
    score = automator.score(slug)
    assert score >= 0.8


# ==============================================================================
# FIELD 004: Canonical URL Generator
# ==============================================================================

def test_field_004_standard_contract():
    automator = Field004Automator()
    value, score = _assert_standard_contract(automator, BASE_CONTEXT)
    assert value.startswith("https://")
    assert "utm_source" not in value
    assert "valid_param=1" in value
    assert "#section" not in value
    assert score >= 0.6


def test_field_004_empty_url():
    automator = Field004Automator()
    assert automator.automate({}) == ""
    assert automator.score("") == 0.0
    valid, err = automator.validate("")
    assert not valid
    assert "required" in err.lower()


def test_field_004_normalization_options():
    automator = Field004Automator()
    # prefer_www=True
    ctx1 = {"page_url": "http://example.com/blog//post/", "prefer_www": True}
    res1 = automator.automate(ctx1)
    assert res1.startswith("https://www.example.com/blog/post")

    # prefer_www=False, force_https=False
    ctx2 = {"page_url": "http://www.example.com/about/", "prefer_www": False, "force_https": False}
    res2 = automator.automate(ctx2)
    assert res2 == "http://example.com/about"

    # Non-standard port
    ctx3 = {"page_url": "https://example.com:8443/app"}
    res3 = automator.automate(ctx3)
    assert ":8443" in res3


def test_field_004_validation_errors():
    automator = Field004Automator()
    # Missing scheme
    valid, err = automator.validate("example.com/page")
    assert not valid and "scheme" in err.lower()

    # Invalid scheme
    valid, err = automator.validate("ftp://example.com/file")
    assert not valid and "scheme" in err.lower()

    # Missing domain
    valid, err = automator.validate("https://")
    assert not valid and "domain" in err.lower()

    # Fragment
    valid, err = automator.validate("https://example.com/page#anchor")
    assert not valid and "fragment" in err.lower()

    # Leftover tracking param
    valid, err = automator.validate("https://example.com/page?utm_medium=email")
    assert not valid and "tracking params" in err.lower()


# ==============================================================================
# FIELD 005: Open Graph & Social Meta Generator
# ==============================================================================

def test_field_005_standard_contract():
    automator = Field005Automator()
    value, score = _assert_standard_contract(automator, BASE_CONTEXT)
    assert isinstance(value, dict)
    assert "og" in value and "twitter" in value and "html" in value
    assert value["twitter"]["twitter:card"] == "summary_large_image"
    assert value["twitter"]["twitter:site"] == "@acmeseo"
    assert '<meta property="og:title"' in value["html"]
    assert score >= 0.7


def test_field_005_summary_without_image():
    automator = Field005Automator()
    ctx = {
        "title": "Minimal Title",
        "description": "Minimal description",
        "canonical_url": "https://example.com/minimal",
    }
    value = automator.automate(ctx)
    assert value["twitter"]["twitter:card"] == "summary"


def test_field_005_html_escaping():
    automator = Field005Automator()
    ctx = {
        "title": 'SEO & "Search" <Engines>',
        "description": 'Test "escaping" <tags>',
        "canonical_url": "https://example.com/test",
    }
    value = automator.automate(ctx)
    assert "&quot;" in value["html"]
    assert "&lt;" in value["html"]
    assert "&gt;" in value["html"]


def test_field_005_validation_errors():
    automator = Field005Automator()
    # Empty
    valid, err = automator.validate({})
    assert not valid

    # Not dict
    valid, err = automator.validate("string-value")
    assert not valid and "dict" in err.lower()

    # Missing required OG fields
    bad_dict = {"og": {"og:title": "Test"}, "twitter": {"twitter:card": "summary"}}
    valid, err = automator.validate(bad_dict)
    assert not valid
    assert "missing og:description" in err.lower()
    assert "missing og:url" in err.lower()

    # OG title too long (>95)
    long_title_dict = {
        "og": {"og:title": "T" * 96, "og:description": "Valid desc", "og:url": "https://example.com"},
        "twitter": {"twitter:card": "summary"}
    }
    valid, err = automator.validate(long_title_dict)
    assert not valid and "og:title too long" in err.lower()

    # Invalid twitter:card
    bad_card_dict = {
        "og": {"og:title": "Title", "og:description": "Valid desc", "og:url": "https://example.com"},
        "twitter": {"twitter:card": "unsupported_card_type"}
    }
    valid, err = automator.validate(bad_card_dict)
    assert not valid and "invalid twitter:card" in err.lower()


def test_field_005_scoring_empty():
    automator = Field005Automator()
    assert automator.score(None) == 0.0
    assert automator.score("not-a-dict") == 0.0


def test_field_002_long_template_and_exact_length_score():
    automator = Field002Automator()
    ctx = {
        "focus_keyword": "enterprise multi-region distributed cloud infrastructure operations and reliability engineering",
        "content_type": "guide",
    }
    desc = automator.automate(ctx)
    assert len(desc) <= 160
    assert desc.endswith("...")

    # Exact score branch for 150-160 chars
    exact_desc = "Learn expert strategies, best practices, and proven tips to improve your results. " * 2
    exact_desc = exact_desc[:155]
    score = automator.score(exact_desc)
    assert score >= 0.5


def test_field_003_long_slug_truncation():
    automator = Field003Automator()
    ctx = {
        "keyword": "supercalifragilisticexpialidociousantidisestablishmentarianism pseudopseudohypoparathyroidism floccinaucinihilipilification honorificabilitudinitatibus"
    }
    slug = automator.automate(ctx)
    assert len(slug) <= 75


def test_field_004_score_no_query():
    automator = Field004Automator()
    url = "https://example.com/clean/path"
    score = automator.score(url)
    assert score >= 0.8


def test_field_005_missing_og_title_and_long_desc():
    automator = Field005Automator()
    bad_dict = {
        "og": {
            "og:description": "D" * 305,
            "og:url": "https://example.com",
        },
        "twitter": {"twitter:card": "summary"}
    }
    valid, err = automator.validate(bad_dict)
    assert not valid
    assert "missing og:title" in err.lower()
    assert "og:description too long" in err.lower()

