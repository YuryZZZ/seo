"""Tests for field automators 011-015: Structured Data, Speed, Mobile, SSL, & Sitemap."""

import os
import sys
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from automation.field_automators.field_011_automator import Field011Automator
from automation.field_automators.field_012_automator import Field012Automator
from automation.field_automators.field_013_automator import Field013Automator
from automation.field_automators.field_014_automator import Field014Automator
from automation.field_automators.field_015_automator import Field015Automator


BASE_CONTEXT = {
    "post_title": "Complete Technical SEO Guide for 2026",
    "focus_keyword": "technical seo",
    "canonical_url": "https://example.com/technical-seo-guide",
    "page_url": "https://example.com/technical-seo-guide",
    "target_url": "https://example.com/technical-seo-guide",
    "schema_markup": {"@context": "https://schema.org", "@type": "Article"},
    "page_speed_score": 92,
    "lcp_ms": 1800,
    "ttfb_ms": 250,
    "cls": 0.05,
    "mobile_friendly": True,
    "has_viewport_tag": True,
    "is_responsive": True,
    "font_size_mobile_ok": True,
    "ssl_cert_valid": True,
    "tls_version": "TLS 1.3",
    "robots_meta": "index, follow",
    "is_draft": False,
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
# FIELD 011: Structured Data Validation
# ==============================================================================

def test_field_011_standard_contract():
    automator = Field011Automator()
    value, score = _assert_standard_contract(automator, BASE_CONTEXT)
    assert value["is_valid"] is True
    assert value["missing"] == []
    assert value["schema_type"] == "Article"
    assert score == 1.0


def test_field_011_missing_context_or_type():
    automator = Field011Automator()

    # Missing @context only
    ctx_no_context = {"schema_markup": {"@type": "FAQPage"}}
    val1 = automator.automate(ctx_no_context)
    assert val1["is_valid"] is False
    assert val1["missing"] == ["@context"]
    assert val1["schema_type"] == "FAQPage"
    assert automator.score(val1) == 0.6

    # Missing @type only
    ctx_no_type = {"schema_markup": {"@context": "https://schema.org"}}
    val2 = automator.automate(ctx_no_type)
    assert val2["is_valid"] is False
    assert val2["missing"] == ["@type"]
    assert val2["schema_type"] == ""
    assert automator.score(val2) == 0.6


def test_field_011_empty_or_non_dict_schema():
    automator = Field011Automator()

    # Empty dict
    val_empty = automator.automate({"schema_markup": {}})
    assert val_empty["is_valid"] is False
    assert val_empty["missing"] == ["@context", "@type"]
    assert automator.score(val_empty) == 0.2

    # None / absent
    val_none = automator.automate({})
    assert val_none["is_valid"] is False
    assert val_none["missing"] == ["@context", "@type"]
    assert automator.score(val_none) == 0.2

    # String / invalid type
    val_str = automator.automate({"schema_markup": "not a dict"})
    assert val_str["is_valid"] is False
    assert val_str["missing"] == ["@context", "@type"]


def test_field_011_validation_suite():
    automator = Field011Automator()

    # Non-dict value
    valid, err = automator.validate("string value")
    assert valid is False
    assert "must be a dictionary" in err

    # Missing 'is_valid' key
    valid, err = automator.validate({"missing": []})
    assert valid is False
    assert "missing is_valid" in err

    # Missing 'missing' key
    valid, err = automator.validate({"is_valid": True})
    assert valid is False
    assert "missing missing" in err

    # 'missing' key is not a list
    valid, err = automator.validate({"is_valid": False, "missing": "invalid"})
    assert valid is False
    assert "must be a list" in err

    # Valid dictionary
    valid, err = automator.validate({"is_valid": True, "missing": [], "schema_type": "Article"})
    assert valid is True
    assert err == ""


def test_field_011_scoring_suite():
    automator = Field011Automator()

    # Non-dict
    assert automator.score("not dict") == 0.0

    # missing not list
    assert automator.score({"missing": "string"}) == 0.0

    # Complete schema (missing is empty list)
    assert automator.score({"missing": []}) == 1.0

    # 1 missing key
    assert automator.score({"missing": ["@context"]}) == 0.6

    # 2 missing keys
    assert automator.score({"missing": ["@context", "@type"]}) == 0.2


# ==============================================================================
# FIELD 012: Page Speed Score
# ==============================================================================

def test_field_012_standard_contract():
    automator = Field012Automator()
    value, score = _assert_standard_contract(automator, BASE_CONTEXT)
    assert value == 92
    assert score == 0.92


def test_field_012_provided_page_speed_score():
    automator = Field012Automator()

    # Float rounding
    assert automator.automate({"page_speed_score": 85.6}) == 86
    assert automator.automate({"page_speed_score": "78.2"}) == 78

    # Invalid string fallback to metrics calculation
    ctx = {"page_speed_score": "invalid_score", "lcp_ms": 1500, "ttfb_ms": 200, "cls": 0.0}
    assert automator.automate(ctx) == 100

    # None fallback
    ctx_none = {"page_speed_score": None, "lcp_ms": 1500, "ttfb_ms": 200, "cls": 0.0}
    assert automator.automate(ctx_none) == 100


def test_field_012_metrics_calculation_and_fallbacks():
    automator = Field012Automator()

    # Perfect performance metrics -> 100
    perfect_ctx = {"lcp_ms": 1200, "ttfb_ms": 150, "cls": 0.0}
    assert automator.automate(perfect_ctx) == 100

    # Default fallback metrics: lcp=2600, ttfb=500, cls=0.12
    # 100 - min(45, (2600-1500)/100=11) - min(30, (500-200)/30=10) - min(25, int(0.12*100=12)) = 100 - 11 - 10 - 12 = 67
    default_val = automator.automate({})
    assert default_val == 67

    # Alternative metric keys
    alt_keys_ctx = {
        "largest_contentful_paint_ms": 2500,
        "server_response_time_ms": 400,
        "cls": 0.05,
    }
    # 100 - 10 - 6 - 5 = 79
    assert automator.automate(alt_keys_ctx) == 79

    # Floor at 0 with poor metrics
    terrible_ctx = {"lcp_ms": 15000, "ttfb_ms": 8000, "cls": 0.9}
    assert automator.automate(terrible_ctx) == 0


def test_field_012_validation_suite():
    automator = Field012Automator()

    # Valid scores
    assert automator.validate(85)[0] is True
    assert automator.validate("95.5")[0] is True
    assert automator.validate(0)[0] is True
    assert automator.validate(100)[0] is True

    # Non-numeric
    valid, err = automator.validate("bad_number")
    assert valid is False
    assert "must be numeric" in err

    # Out of range
    valid_neg, err_neg = automator.validate(-1)
    assert valid_neg is False
    assert "between 0 and 100" in err_neg

    valid_over, err_over = automator.validate(101)
    assert valid_over is False
    assert "between 0 and 100" in err_over


def test_field_012_scoring_suite():
    automator = Field012Automator()

    # Non-numeric
    assert automator.score("invalid") == 0.0

    # Normalization
    assert automator.score(0) == 0.0
    assert automator.score(50) == 0.5
    assert automator.score(100) == 1.0
    assert automator.score("75") == 0.75

    # Bounds check
    assert automator.score(-10) == 0.0
    assert automator.score(150) == 1.0


# ==============================================================================
# FIELD 013: Mobile Friendly Status
# ==============================================================================

def test_field_013_standard_contract():
    automator = Field013Automator()
    value, score = _assert_standard_contract(automator, BASE_CONTEXT)
    assert value["mobile_friendly"] is True
    assert value["reason"] == "provided"
    assert score == 1.0


def test_field_013_provided_boolean():
    automator = Field013Automator()

    res_true = automator.automate({"mobile_friendly": True})
    assert res_true == {"mobile_friendly": True, "reason": "provided"}
    assert automator.score(res_true) == 1.0

    res_false = automator.automate({"mobile_friendly": False})
    assert res_false == {"mobile_friendly": False, "reason": "provided"}
    assert automator.score(res_false) == 0.2


def test_field_013_inferred_checks():
    automator = Field013Automator()

    # All checks passing by default
    res_default = automator.automate({})
    assert res_default["mobile_friendly"] is True
    assert res_default["reason"] == "checks passed"

    # Missing viewport tag
    res_no_vp = automator.automate({"has_viewport_tag": False})
    assert res_no_vp["mobile_friendly"] is False
    assert "missing viewport tag" in res_no_vp["reason"]

    # Not responsive
    res_no_resp = automator.automate({"is_responsive": False})
    assert res_no_resp["mobile_friendly"] is False
    assert "layout not responsive" in res_no_resp["reason"]

    # Mobile font size issues
    res_font_bad = automator.automate({"font_size_mobile_ok": False})
    assert res_font_bad["mobile_friendly"] is False
    assert "mobile font sizing issues" in res_font_bad["reason"]

    # Multiple failures
    res_multi = automator.automate({
        "has_viewport_tag": False,
        "is_responsive": False,
        "font_size_mobile_ok": False,
    })
    assert res_multi["mobile_friendly"] is False
    assert "missing viewport tag" in res_multi["reason"]
    assert "layout not responsive" in res_multi["reason"]
    assert "mobile font sizing issues" in res_multi["reason"]


def test_field_013_validation_suite():
    automator = Field013Automator()

    # Non-dict
    valid, err = automator.validate("not a dict")
    assert valid is False
    assert "must be a dictionary" in err

    # Missing mobile_friendly key
    valid, err = automator.validate({"reason": "checks passed"})
    assert valid is False
    assert "mobile_friendly key is required" in err

    # Non-boolean mobile_friendly value
    valid, err = automator.validate({"mobile_friendly": "true"})
    assert valid is False
    assert "must be boolean" in err

    # Valid
    valid, err = automator.validate({"mobile_friendly": True, "reason": "checks passed"})
    assert valid is True
    assert err == ""


def test_field_013_scoring_suite():
    automator = Field013Automator()

    assert automator.score("invalid") == 0.0
    assert automator.score({"mobile_friendly": True}) == 1.0
    assert automator.score({"mobile_friendly": False}) == 0.2


# ==============================================================================
# FIELD 014: SSL Status
# ==============================================================================

def test_field_014_standard_contract():
    automator = Field014Automator()
    value, score = _assert_standard_contract(automator, BASE_CONTEXT)
    assert value["ssl_enabled"] is True
    assert value["certificate_valid"] is True
    assert value["tls_version"] == "TLS 1.3"
    assert score == 1.0


def test_field_014_url_and_cert_combinations():
    automator = Field014Automator()

    # Canonical URL https://
    val_https = automator.automate({"canonical_url": "https://example.com"})
    assert val_https["ssl_enabled"] is True

    # Page URL http://
    val_http = automator.automate({"page_url": "http://example.com"})
    assert val_http["ssl_enabled"] is False

    # Target URL fallback
    val_target = automator.automate({"target_url": "https://example.com/target"})
    assert val_target["ssl_enabled"] is True

    # No URL provided -> falls back to cert_valid
    val_no_url_cert_true = automator.automate({"ssl_cert_valid": True})
    assert val_no_url_cert_true["ssl_enabled"] is True

    val_no_url_cert_false = automator.automate({"ssl_cert_valid": False})
    assert val_no_url_cert_false["ssl_enabled"] is False

    # Custom TLS version
    val_custom_tls = automator.automate({"tls_version": "TLS 1.2"})
    assert val_custom_tls["tls_version"] == "TLS 1.2"


def test_field_014_validation_suite():
    automator = Field014Automator()

    # Non-dict
    valid, err = automator.validate(["not a dict"])
    assert valid is False
    assert "must be a dictionary" in err

    # Missing keys
    valid, err = automator.validate({"ssl_enabled": True, "certificate_valid": True})
    assert valid is False
    assert "missing key: tls_version" in err

    valid, err = automator.validate({"certificate_valid": True, "tls_version": "TLS 1.3"})
    assert valid is False
    assert "missing key: ssl_enabled" in err

    # Non-boolean values
    valid, err = automator.validate({
        "ssl_enabled": "yes",
        "certificate_valid": True,
        "tls_version": "TLS 1.3",
    })
    assert valid is False
    assert "must be boolean" in err

    valid, err = automator.validate({
        "ssl_enabled": True,
        "certificate_valid": "yes",
        "tls_version": "TLS 1.3",
    })
    assert valid is False
    assert "must be boolean" in err

    # Valid
    valid, err = automator.validate({
        "ssl_enabled": True,
        "certificate_valid": True,
        "tls_version": "TLS 1.3",
    })
    assert valid is True
    assert err == ""


def test_field_014_scoring_suite():
    automator = Field014Automator()

    # Non-dict
    assert automator.score(123) == 0.0

    # Base score only (ssl disabled, cert invalid, tls 1.0)
    # base 0.2
    assert automator.score({
        "ssl_enabled": False,
        "certificate_valid": False,
        "tls_version": "TLS 1.0",
    }) == pytest.approx(0.2)

    # SSL enabled only -> 0.2 + 0.4 = 0.6
    assert automator.score({
        "ssl_enabled": True,
        "certificate_valid": False,
        "tls_version": "TLS 1.2",
    }) == pytest.approx(0.6)

    # Certificate valid only -> 0.2 + 0.3 = 0.5
    assert automator.score({
        "ssl_enabled": False,
        "certificate_valid": True,
        "tls_version": "TLS 1.2",
    }) == pytest.approx(0.5)

    # Full marks (SSL + cert + TLS 1.3) -> 0.2 + 0.4 + 0.3 + 0.1 = 1.0
    assert automator.score({
        "ssl_enabled": True,
        "certificate_valid": True,
        "tls_version": "TLS 1.3",
    }) == 1.0


# ==============================================================================
# FIELD 015: XML Sitemap Inclusion
# ==============================================================================

def test_field_015_standard_contract():
    automator = Field015Automator()
    value, score = _assert_standard_contract(automator, BASE_CONTEXT)
    assert value is True
    assert score == 1.0


def test_field_015_direct_context_inclusion():
    automator = Field015Automator()

    assert automator.automate({"xml_sitemap_inclusion": True}) is True
    assert automator.automate({"xml_sitemap_inclusion": False}) is False


def test_field_015_robots_and_draft_rules():
    automator = Field015Automator()

    # robots_meta with noindex
    assert automator.automate({"robots_meta": "noindex, follow"}) is False
    assert automator.automate({"robots_meta": "NOINDEX, NOFOLLOW"}) is False

    # is_draft True
    assert automator.automate({"is_draft": True}) is False

    # Both clean -> True
    assert automator.automate({"robots_meta": "index, follow", "is_draft": False}) is True
    assert automator.automate({}) is True


def test_field_015_validation_suite():
    automator = Field015Automator()

    # Non-boolean
    valid, err = automator.validate("true")
    assert valid is False
    assert "must be boolean" in err

    valid, err = automator.validate(1)
    assert valid is False
    assert "must be boolean" in err

    # Valid
    assert automator.validate(True)[0] is True
    assert automator.validate(False)[0] is True


def test_field_015_scoring_suite():
    automator = Field015Automator()

    assert automator.score("not bool") == 0.0
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4
