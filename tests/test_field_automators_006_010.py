"""Tests for field automators 006-010: Headings, Keywords, Directives & Internationalization."""

import os
import sys
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from automation.field_automators.field_006_automator import Field006Automator
from automation.field_automators.field_007_automator import Field007Automator, STOP_WORDS
from automation.field_automators.field_008_automator import Field008Automator
from automation.field_automators.field_009_automator import Field009Automator, VALID_DIRECTIVES
from automation.field_automators.field_010_automator import Field010Automator


BASE_CONTEXT = {
    "focus_keyword": "technical seo",
    "keyword": "technical seo",
    "post_title": "Complete Technical SEO Guide for 2026",
    "title": "Complete Technical SEO Guide for 2026",
    "h1_tag": "Complete Technical SEO Guide for 2026",
    "canonical_url": "https://example.com/technical-seo",
    "page_url": "https://example.com/technical-seo",
    "target_url": "https://example.com/technical-seo",
    "language": "en",
    "country": "us",
    "robots_meta": "index, follow",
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
# FIELD 006: H1 Generator
# ==============================================================================

def test_field_006_standard_contract():
    automator = Field006Automator()
    value, score = _assert_standard_contract(automator, BASE_CONTEXT)
    assert value == "Complete Technical SEO Guide for 2026"
    assert score >= 0.8


def test_field_006_h1_tag_priority():
    automator = Field006Automator()
    ctx = {
        "h1_tag": "  Direct Custom H1 Heading  ",
        "post_title": "Ignored Post Title",
        "title": "Ignored Title",
        "focus_keyword": "ignored keyword",
    }
    value = automator.automate(ctx)
    assert value == "Direct Custom H1 Heading"


def test_field_006_post_title_and_title_fallbacks():
    automator = Field006Automator()
    # post_title over title
    val1 = automator.automate({"post_title": "Post Title Heading", "title": "Other Title"})
    assert val1 == "Post Title Heading"

    # title fallback
    val2 = automator.automate({"title": "Regular Title Heading"})
    assert val2 == "Regular Title Heading"


def test_field_006_keyword_and_empty_fallbacks():
    automator = Field006Automator()
    # focus_keyword fallback
    val1 = automator.automate({"focus_keyword": "core web vitals"})
    assert val1 == "Core Web Vitals"

    # keyword fallback
    val2 = automator.automate({"keyword": "schema markup"})
    assert val2 == "Schema Markup"

    # completely empty context
    val3 = automator.automate({})
    assert val3 == "Untitled Page"


def test_field_006_validation():
    automator = Field006Automator()
    # Empty
    valid, err = automator.validate("")
    assert not valid and "required" in err.lower()

    valid, err = automator.validate(None)
    assert not valid and "required" in err.lower()

    # Too short (< 8 chars)
    valid, err = automator.validate("Short")
    assert not valid and "too short" in err.lower()

    # Too long (> 90 chars)
    valid, err = automator.validate("A" * 91)
    assert not valid and "too long" in err.lower()

    # HTML tags
    valid, err = automator.validate("<h1>Invalid Heading</h1>")
    assert not valid and "raw html" in err.lower()

    valid, err = automator.validate("Valid Length Heading with > symbol")
    assert not valid and "raw html" in err.lower()

    # Valid
    valid, err = automator.validate("SEO Guide: 10 Proven Tips - 2026")
    assert valid and err == ""


def test_field_006_scoring():
    automator = Field006Automator()
    assert automator.score("") == 0.0
    assert automator.score(None) == 0.0

    # 20 <= len <= 70 (+0.4) + uppercase (+0.1) + digit (+0.1) + sep (+0.1) = 1.0
    s1 = automator.score("SEO: Top 10 Optimization Guides")
    assert s1 == pytest.approx(1.0)

    # 8 <= len <= 90 but outside 20-70: length 12 (+0.2) + uppercase (+0.1) = 0.6
    s2 = automator.score("Short title!")
    assert s2 == pytest.approx(0.6)

    # len < 8: no length bonus, lowercase, no digits, no separator = 0.3
    s3 = automator.score("tiny")
    assert s3 == pytest.approx(0.3)

    # Separator variants: colon, hyphen, pipe
    assert automator.score("Title - With Hyphen 2026") >= 0.9
    assert automator.score("Title | With Pipe 2026") >= 0.9


# ==============================================================================
# FIELD 007: Focus Keyword Extractor
# ==============================================================================

def test_field_007_standard_contract():
    automator = Field007Automator()
    value, score = _assert_standard_contract(automator, BASE_CONTEXT)
    assert value == "technical seo"
    assert score >= 0.8


def test_field_007_existing_keyword_variants():
    automator = Field007Automator()
    # focus_keyword normalized to lowercase
    assert automator.automate({"focus_keyword": "Technical SEO"}) == "technical seo"

    # keyword fallback normalized to lowercase
    assert automator.automate({"keyword": "Link Building"}) == "link building"


def test_field_007_extraction_from_title():
    automator = Field007Automator()
    ctx = {"post_title": "How to Do Advanced On-Page Optimization for Your Site"}
    # STOP_WORDS "how", "to", "do" (if in stop words), "for", "your" are filtered
    val = automator.automate(ctx)
    words = val.split()
    assert len(words) <= 3
    assert not any(w in STOP_WORDS for w in words)


def test_field_007_empty_and_stop_words_only():
    automator = Field007Automator()
    # Only stop words
    ctx = {"title": "How and why to be with your"}
    assert automator.automate(ctx) == "seo optimization"

    # Empty context
    assert automator.automate({}) == "seo optimization"


def test_field_007_validation():
    automator = Field007Automator()
    # Required
    valid, err = automator.validate("")
    assert not valid and "required" in err.lower()

    valid, err = automator.validate(None)
    assert not valid and "required" in err.lower()

    # Too short (< 3 chars)
    valid, err = automator.validate("ab")
    assert not valid and "too short" in err.lower()

    # Too many words (> 4)
    valid, err = automator.validate("one two three four five")
    assert not valid and "<= 4 words" in err.lower()

    # Invalid characters
    valid, err = automator.validate("technical seo @ 2026!")
    assert not valid and "invalid characters" in err.lower()

    # Valid
    valid, err = automator.validate("technical-seo guide")
    assert valid and err == ""


def test_field_007_scoring():
    automator = Field007Automator()
    assert automator.score("") == 0.0
    assert automator.score(None) == 0.0

    # 2-3 words (+0.4) + all lowercase (+0.1) + all words >= 3 (+0.15) = 1.0
    s1 = automator.score("technical seo guide")
    assert s1 == pytest.approx(1.0)

    # 1 word (+0.2) + all lower (+0.1) + len >= 3 (+0.15) = 0.8
    s2 = automator.score("backlinks")
    assert s2 == pytest.approx(0.8)

    # 4 words (+0.2) + all lower (+0.1) + len >= 3 (+0.15) = 0.8
    s3 = automator.score("core web vitals audit")
    assert s3 == pytest.approx(0.8)

    # uppercase word (no lower bonus) and short word (<3 chars, no length bonus)
    s4 = automator.score("SEO in IT")
    # words: ["SEO", "in", "IT"] -> len 3 (+0.4); not islower; len of "in" is 2 (<3) -> base 0.35 + 0.4 = 0.75
    assert s4 == pytest.approx(0.75)


# ==============================================================================
# FIELD 008: Secondary Keywords
# ==============================================================================

def test_field_008_standard_contract():
    automator = Field008Automator()
    value, score = _assert_standard_contract(automator, BASE_CONTEXT)
    assert isinstance(value, list)
    assert len(value) == 5
    assert "best technical seo" in value
    assert score >= 0.8


def test_field_008_provided_keywords_deduping():
    automator = Field008Automator()
    ctx = {
        "secondary_keywords": [
            "  technical audit ",
            "crawl budget",
            "TECHNICAL AUDIT",  # duplicate case
            "",  # empty string
            "   ",  # whitespace
            "canonical tags",
        ]
    }
    value = automator.automate(ctx)
    assert value == ["technical audit", "crawl budget", "canonical tags"]


def test_field_008_fallback_variants():
    automator = Field008Automator()
    # keyword fallback
    val1 = automator.automate({"keyword": "schema"})
    assert val1 == ["best schema", "schema guide", "schema tips", "schema checklist", "schema strategy"]

    # empty string keyword falls back to 'seo'
    val2 = automator.automate({"focus_keyword": "   "})
    assert val2 == ["best seo", "seo guide", "seo tips", "seo checklist", "seo strategy"]


def test_field_008_validation():
    automator = Field008Automator()
    # Not a list
    valid, err = automator.validate("not a list")
    assert not valid and "must be a list" in err.lower()

    # Empty list
    valid, err = automator.validate([])
    assert not valid and "empty" in err.lower()

    # Too large (> 12)
    valid, err = automator.validate([f"kw {i}" for i in range(13)])
    assert not valid and "too large" in err.lower()

    # Empty values in list
    valid, err = automator.validate(["valid", "   ", "another"])
    assert not valid and "empty values" in err.lower()

    # Valid
    valid, err = automator.validate(["keyword 1", "keyword 2", "keyword 3"])
    assert valid and err == ""


def test_field_008_scoring():
    automator = Field008Automator()
    assert automator.score([]) == 0.0
    assert automator.score(None) == 0.0
    assert automator.score("not list") == 0.0

    # 4 <= len <= 8 (+0.35) + 100% unique (diversity 1.0 -> +0.35) = 1.0
    s1 = automator.score(["kw1", "kw2", "kw3", "kw4", "kw5"])
    assert s1 == pytest.approx(1.0)

    # 2 <= len <= 3 (+0.2) + 100% unique (+0.35) = 0.85
    s2 = automator.score(["kw1", "kw2"])
    assert s2 == pytest.approx(0.85)

    # len 1 (no length bonus) + 1 unique (+0.35) = 0.65
    s3 = automator.score(["single kw"])
    assert s3 == pytest.approx(0.65)

    # Duplicates in list (diversity < 1.0)
    s4 = automator.score(["kw1", "kw1", "kw1", "kw1"])
    assert s4 < 1.0


# ==============================================================================
# FIELD 009: Robots Meta
# ==============================================================================

def test_field_009_standard_contract():
    automator = Field009Automator()
    value, score = _assert_standard_contract(automator, BASE_CONTEXT)
    assert value == "index, follow"
    assert score == pytest.approx(1.0)


def test_field_009_existing_directives():
    automator = Field009Automator()
    assert automator.automate({"robots_meta": "noindex, follow"}) == "noindex, follow"
    assert automator.automate({"robots_directives": "noindex, nofollow"}) == "noindex, nofollow"


def test_field_009_draft_and_private_modes():
    automator = Field009Automator()
    assert automator.automate({"is_draft": True}) == "noindex, nofollow"
    assert automator.automate({"is_private": True}) == "noindex, nofollow"
    assert automator.automate({"is_draft": False, "is_private": False}) == "index, follow"


def test_field_009_validation():
    automator = Field009Automator()
    # Required
    valid, err = automator.validate("")
    assert not valid and "required" in err.lower()

    valid, err = automator.validate(None)
    assert not valid and "required" in err.lower()

    # Empty directives
    valid, err = automator.validate(" , , ")
    assert not valid and "empty" in err.lower()

    # Conflicting index and noindex
    valid, err = automator.validate("index, noindex, follow")
    assert not valid and "index + noindex" in err.lower()

    # Conflicting follow and nofollow
    valid, err = automator.validate("index, follow, nofollow")
    assert not valid and "follow + nofollow" in err.lower()

    # Unknown directives
    valid, err = automator.validate("index, follow, disallow")
    assert not valid and "unknown robots directives" in err.lower()

    # Valid combinations
    for valid_dir in [
        "index, follow",
        "noindex, nofollow",
        "index, nofollow, noarchive",
        "noindex, follow, max-snippet:50",
    ]:
        valid, err = automator.validate(valid_dir)
        assert valid and err == ""


def test_field_009_scoring():
    automator = Field009Automator()
    assert automator.score("") == 0.0
    assert automator.score(None) == 0.0

    # len in (2, 3) (+0.2) + index/noindex (+0.2) + follow/nofollow (+0.2) = 1.0
    assert automator.score("index, follow") == pytest.approx(1.0)
    assert automator.score("noindex, nofollow") == pytest.approx(1.0)
    assert automator.score("index, follow, noarchive") == pytest.approx(1.0)

    # len 1: only 'noarchive' (no length, no index, no follow bonus) = 0.4
    assert automator.score("noarchive") == pytest.approx(0.4)

    # len 1: only 'index' (no length bonus, index +0.2, no follow bonus) = 0.6
    assert automator.score("index") == pytest.approx(0.6)


# ==============================================================================
# FIELD 010: Hreflang Tags
# ==============================================================================

def test_field_010_standard_contract():
    automator = Field010Automator()
    value, score = _assert_standard_contract(automator, BASE_CONTEXT)
    assert isinstance(value, dict)
    assert value["en-us"] == "https://example.com/technical-seo"
    assert value["x-default"] == "https://example.com/technical-seo"
    assert score == pytest.approx(1.0)


def test_field_010_provided_dictionary():
    automator = Field010Automator()
    custom = {
        "en-gb": "https://example.com/en-gb",
        "fr-fr": "https://example.com/fr-fr",
        "x-default": "https://example.com/",
    }
    assert automator.automate({"hreflang_tags": custom}) == custom


def test_field_010_fallback_urls_and_locales():
    automator = Field010Automator()
    # page_url fallback
    val1 = automator.automate({"page_url": "https://example.com/page"})
    assert val1["en-gb"] == "https://example.com/page"

    # target_url fallback
    val2 = automator.automate({"target_url": "https://example.com/target", "language": "de", "country": "de"})
    assert val2["de-de"] == "https://example.com/target"

    # all URLs missing fallback to https://example.com
    val3 = automator.automate({})
    assert val3["en-gb"] == "https://example.com"
    assert val3["x-default"] == "https://example.com"


def test_field_010_validation():
    automator = Field010Automator()
    # Not a dict
    valid, err = automator.validate("not a dict")
    assert not valid and "must be a dictionary" in err.lower()

    # Empty dict
    valid, err = automator.validate({})
    assert not valid and "cannot be empty" in err.lower()

    # Missing x-default
    valid, err = automator.validate({"en-us": "https://example.com"})
    assert not valid and "must include x-default" in err.lower()

    # Invalid locale format (missing hyphen)
    valid, err = automator.validate({"en": "https://example.com", "x-default": "https://example.com"})
    assert not valid and "invalid locale format" in err.lower()

    # Invalid URL scheme
    valid, err = automator.validate({"en-us": "ftp://example.com", "x-default": "https://example.com"})
    assert not valid and "invalid hreflang url" in err.lower()

    # Valid
    valid, err = automator.validate({
        "en-us": "https://example.com/us",
        "en-gb": "http://example.com/uk",
        "x-default": "https://example.com/",
    })
    assert valid and err == ""


def test_field_010_scoring():
    automator = Field010Automator()
    assert automator.score({}) == 0.0
    assert automator.score(None) == 0.0
    assert automator.score("not dict") == 0.0

    # x-default (+0.25) + len >= 2 (+0.2) + all https (+0.2) = 1.0
    s1 = automator.score({"en-us": "https://example.com/us", "x-default": "https://example.com"})
    assert s1 == pytest.approx(1.0)

    # Without x-default, len 1, http URL: 0.35
    s2 = automator.score({"en-us": "http://example.com/us"})
    assert s2 == pytest.approx(0.35)

    # len 2 with http URL (no https bonus): 0.35 + 0.25 (x-default) + 0.2 (len 2) = 0.8
    s3 = automator.score({"en-us": "http://example.com/us", "x-default": "http://example.com"})
    assert s3 == pytest.approx(0.8)
