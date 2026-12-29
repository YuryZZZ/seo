"""Tests for Field Automators 181 to 185.

Covers:
- Field181Automator (x_frame_options: string)
- Field182Automator (x_xss_protection: string)
- Field183Automator (x_content_type_options: string)
- Field184Automator (referrer_policy: string)
- Field185Automator (content_security_policy: string)
"""

import pytest

from src.automation.field_automators.field_181_automator import Field181Automator
from src.automation.field_automators.field_182_automator import Field182Automator
from src.automation.field_automators.field_183_automator import Field183Automator
from src.automation.field_automators.field_184_automator import Field184Automator
from src.automation.field_automators.field_185_automator import Field185Automator


# ---------------------------------------------------------------------------
# Field 181: x_frame_options (string)
# ---------------------------------------------------------------------------


def test_field_181_standard_contract_and_provided():
    automator = Field181Automator()
    assert automator.field_id == 181
    assert automator.name == "Field 181 Automator"
    assert automator.field_name == "field_181"
    assert automator._key == "x_frame_options"
    assert automator._kind == "string"

    # Direct value provided
    assert automator.automate({"x_frame_options": "DENY"}) == "DENY"
    assert automator.automate({"x_frame_options": "SAMEORIGIN"}) == "SAMEORIGIN"


def test_field_181_context_fallbacks_and_defaults():
    automator = Field181Automator()

    # Context aliases
    assert automator.automate({"frame_options": "DENY"}) == "DENY"
    assert automator.automate({"xfo": "SAMEORIGIN"}) == "SAMEORIGIN"
    assert automator.automate({"x_frame_option": "ALLOW-FROM https://example.com"}) == "ALLOW-FROM https://example.com"

    # Header inspection
    assert automator.automate({"headers": {"X-Frame-Options": "DENY"}}) == "DENY"

    # Meta tag fallbacks in HTML
    html1 = '<html><head><meta http-equiv="X-Frame-Options" content="DENY"></head></html>'
    assert automator.automate({"content_html": html1}) == "DENY"

    html2 = "<html><head><meta content='SAMEORIGIN' http-equiv='x-frame-options'></head></html>"
    assert automator.automate({"content_html": html2}) == "SAMEORIGIN"

    # Default fallback
    assert automator.automate({}) == "SAMEORIGIN"
    assert automator.automate({"x_frame_options": None}) == "SAMEORIGIN"
    assert automator.automate({"x_frame_options": ""}) == "SAMEORIGIN"


def test_field_181_validation_and_scoring():
    automator = Field181Automator()

    # Valid string
    valid, msg = automator.validate("SAMEORIGIN")
    assert valid and msg == ""

    # Invalid types
    for invalid in [123, True, False, 1.5, None, ["DENY"], {"xfo": "DENY"}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected string" in msg

    # Scoring
    assert automator.score("DENY") == 1.0
    assert automator.score("SAMEORIGIN") == 1.0
    assert automator.score("ALLOW-FROM https://example.com") == 1.0
    assert automator.score("INVALID_VALUE") == 0.4


# ---------------------------------------------------------------------------
# Field 182: x_xss_protection (string)
# ---------------------------------------------------------------------------


def test_field_182_standard_contract_and_provided():
    automator = Field182Automator()
    assert automator.field_id == 182
    assert automator.name == "Field 182 Automator"
    assert automator.field_name == "field_182"
    assert automator._key == "x_xss_protection"
    assert automator._kind == "string"

    # Direct value provided
    assert automator.automate({"x_xss_protection": "1; mode=block"}) == "1; mode=block"
    assert automator.automate({"x_xss_protection": "0"}) == "0"


def test_field_182_context_fallbacks_and_defaults():
    automator = Field182Automator()

    # Context aliases
    assert automator.automate({"xss_protection": "1; mode=block"}) == "1; mode=block"
    assert automator.automate({"x_xss": "0"}) == "0"
    assert automator.automate({"x_xss_protection_header": "1"}) == "1"

    # Header inspection
    assert automator.automate({"headers": {"X-XSS-Protection": "1; mode=block"}}) == "1; mode=block"

    # Meta tag fallbacks in HTML
    html1 = '<html><head><meta http-equiv="X-XSS-Protection" content="1; mode=block"></head></html>'
    assert automator.automate({"content_html": html1}) == "1; mode=block"

    html2 = "<html><head><meta content='0' http-equiv='x-xss-protection'></head></html>"
    assert automator.automate({"content_html": html2}) == "0"

    # Default fallback
    assert automator.automate({}) == "1; mode=block"
    assert automator.automate({"x_xss_protection": None}) == "1; mode=block"
    assert automator.automate({"x_xss_protection": ""}) == "1; mode=block"


def test_field_182_validation_and_scoring():
    automator = Field182Automator()

    # Valid string
    valid, msg = automator.validate("1; mode=block")
    assert valid and msg == ""

    # Invalid types
    for invalid in [1, True, False, 1.0, None, ["1; mode=block"], {"val": "1"}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected string" in msg

    # Scoring
    assert automator.score("1; mode=block") == 1.0
    assert automator.score("0") == 1.0
    assert automator.score("1") == 1.0
    assert automator.score("invalid") == 0.4


# ---------------------------------------------------------------------------
# Field 183: x_content_type_options (string)
# ---------------------------------------------------------------------------


def test_field_183_standard_contract_and_provided():
    automator = Field183Automator()
    assert automator.field_id == 183
    assert automator.name == "Field 183 Automator"
    assert automator.field_name == "field_183"
    assert automator._key == "x_content_type_options"
    assert automator._kind == "string"

    # Direct value provided
    assert automator.automate({"x_content_type_options": "nosniff"}) == "nosniff"


def test_field_183_context_fallbacks_and_defaults():
    automator = Field183Automator()

    # Context aliases
    assert automator.automate({"content_type_options": "nosniff"}) == "nosniff"
    assert automator.automate({"nosniff_header": "nosniff"}) == "nosniff"
    assert automator.automate({"content_type_option": "nosniff"}) == "nosniff"

    # Header inspection
    assert automator.automate({"headers": {"X-Content-Type-Options": "nosniff"}}) == "nosniff"

    # Meta tag fallbacks in HTML
    html1 = '<html><head><meta http-equiv="X-Content-Type-Options" content="nosniff"></head></html>'
    assert automator.automate({"content_html": html1}) == "nosniff"

    html2 = "<html><head><meta content='nosniff' http-equiv='x-content-type-options'></head></html>"
    assert automator.automate({"content_html": html2}) == "nosniff"

    # Default fallback
    assert automator.automate({}) == "nosniff"
    assert automator.automate({"x_content_type_options": None}) == "nosniff"
    assert automator.automate({"x_content_type_options": ""}) == "nosniff"


def test_field_183_validation_and_scoring():
    automator = Field183Automator()

    # Valid string
    valid, msg = automator.validate("nosniff")
    assert valid and msg == ""

    # Invalid types
    for invalid in [10, True, False, 2.5, None, ["nosniff"], {"opt": "nosniff"}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected string" in msg

    # Scoring
    assert automator.score("nosniff") == 1.0
    assert automator.score("other") == 0.4


# ---------------------------------------------------------------------------
# Field 184: referrer_policy (string)
# ---------------------------------------------------------------------------


def test_field_184_standard_contract_and_provided():
    automator = Field184Automator()
    assert automator.field_id == 184
    assert automator.name == "Field 184 Automator"
    assert automator.field_name == "field_184"
    assert automator._key == "referrer_policy"
    assert automator._kind == "string"

    # Direct value provided
    assert automator.automate({"referrer_policy": "strict-origin-when-cross-origin"}) == "strict-origin-when-cross-origin"
    assert automator.automate({"referrer_policy": "no-referrer"}) == "no-referrer"


def test_field_184_context_fallbacks_and_defaults():
    automator = Field184Automator()

    # Context aliases
    assert automator.automate({"referrer": "no-referrer"}) == "no-referrer"
    assert automator.automate({"referrer_policy_header": "same-origin"}) == "same-origin"

    # Header inspection
    assert automator.automate({"headers": {"Referrer-Policy": "origin-when-cross-origin"}}) == "origin-when-cross-origin"

    # Meta tag fallbacks in HTML
    html1 = '<html><head><meta name="referrer" content="strict-origin"></head></html>'
    assert automator.automate({"content_html": html1}) == "strict-origin"

    html2 = "<html><head><meta content='no-referrer' name='referrer'></head></html>"
    assert automator.automate({"content_html": html2}) == "no-referrer"

    # Default fallback
    assert automator.automate({}) == "strict-origin-when-cross-origin"
    assert automator.automate({"referrer_policy": None}) == "strict-origin-when-cross-origin"
    assert automator.automate({"referrer_policy": ""}) == "strict-origin-when-cross-origin"


def test_field_184_validation_and_scoring():
    automator = Field184Automator()

    # Valid string
    valid, msg = automator.validate("strict-origin-when-cross-origin")
    assert valid and msg == ""

    # Invalid types
    for invalid in [100, True, False, 3.14, None, ["no-referrer"], {"ref": "none"}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected string" in msg

    # Scoring
    assert automator.score("strict-origin-when-cross-origin") == 1.0
    assert automator.score("no-referrer") == 1.0
    assert automator.score("same-origin") == 1.0
    assert automator.score("unsafe-url") == 0.8
    assert automator.score("") == 0.4


# ---------------------------------------------------------------------------
# Field 185: content_security_policy (string)
# ---------------------------------------------------------------------------


def test_field_185_standard_contract_and_provided():
    automator = Field185Automator()
    assert automator.field_id == 185
    assert automator.name == "Field 185 Automator"
    assert automator.field_name == "field_185"
    assert automator._key == "content_security_policy"
    assert automator._kind == "string"

    # Direct value provided
    assert automator.automate({"content_security_policy": "default-src 'self'"}) == "default-src 'self'"


def test_field_185_context_fallbacks_and_defaults():
    automator = Field185Automator()

    # Context aliases
    assert automator.automate({"csp": "default-src 'self'; script-src https:"}) == "default-src 'self'; script-src https:"
    assert automator.automate({"csp_header": "default-src 'self'"}) == "default-src 'self'"
    assert automator.automate({"security_policy": "default-src 'none'"}) == "default-src 'none'"

    # Header inspection
    assert automator.automate({"headers": {"Content-Security-Policy": "default-src 'self'"}}) == "default-src 'self'"

    # Meta tag fallbacks in HTML
    html1 = '<html><head><meta http-equiv="Content-Security-Policy" content="default-src \'self\'"></head></html>'
    assert automator.automate({"content_html": html1}) == "default-src 'self'"

    html2 = "<html><head><meta content=\"default-src 'self'\" http-equiv='content-security-policy'></head></html>"
    assert automator.automate({"content_html": html2}) == "default-src 'self'"

    # Default fallback
    assert automator.automate({}) == "default-src 'self'"
    assert automator.automate({"content_security_policy": None}) == "default-src 'self'"
    assert automator.automate({"content_security_policy": ""}) == "default-src 'self'"


def test_field_185_validation_and_scoring():
    automator = Field185Automator()

    # Valid string
    valid, msg = automator.validate("default-src 'self'")
    assert valid and msg == ""

    # Invalid types
    for invalid in [50, True, False, 4.2, None, ["default-src 'self'"], {"csp": "'self'"}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected string" in msg

    # Scoring
    assert automator.score("default-src 'self'") == 1.0
    assert automator.score("script-src 'self'") == 1.0
    assert automator.score("https://example.com") == 0.8
    assert automator.score("") == 0.4
