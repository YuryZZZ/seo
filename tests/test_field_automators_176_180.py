"""Tests for Field Automators 176 to 180.

Covers:
- Field176Automator (interstitials: bool)
- Field177Automator (safe_browsing: bool)
- Field178Automator (https_status: bool)
- Field179Automator (mixed_content: bool)
- Field180Automator (hsts_status: bool)
"""

import pytest

from src.automation.field_automators.field_176_automator import Field176Automator
from src.automation.field_automators.field_177_automator import Field177Automator
from src.automation.field_automators.field_178_automator import Field178Automator
from src.automation.field_automators.field_179_automator import Field179Automator
from src.automation.field_automators.field_180_automator import Field180Automator


# ---------------------------------------------------------------------------
# Field 176: interstitials (bool)
# ---------------------------------------------------------------------------


def test_field_176_standard_contract_and_provided():
    automator = Field176Automator()
    assert automator.field_id == 176
    assert automator.name == "Field 176 Automator"
    assert automator.field_name == "field_176"
    assert automator._key == "interstitials"
    assert automator._kind == "bool"

    # Direct value provided
    assert automator.automate({"interstitials": True}) is True
    assert automator.automate({"interstitials": False}) is False
    assert automator.automate({"interstitials": "yes"}) is True
    assert automator.automate({"interstitials": "0"}) is False


def test_field_176_context_fallbacks_and_defaults():
    automator = Field176Automator()

    # Context fallbacks: no_interstitials, interstitial_compliant, clean_interstitials
    assert automator.automate({"no_interstitials": True}) is True
    assert automator.automate({"interstitial_compliant": False}) is False
    assert automator.automate({"clean_interstitials": "yes"}) is True

    # Intrusive interstitials flags (inverse)
    assert automator.automate({"has_intrusive_interstitials": True}) is False
    assert automator.automate({"has_intrusive_interstitials": False}) is True
    assert automator.automate({"intrusive_interstitials": "1"}) is False

    # Default fallback: True (compliant)
    assert automator.automate({}) is True
    assert automator.automate({"interstitials": None}) is True
    assert automator.automate({"interstitials": ""}) is True


def test_field_176_validation_and_scoring():
    automator = Field176Automator()

    # Valid bools
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    # Invalid types
    for invalid in [0, 1, "true", 1.0, None, [True], {"interstitials": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg

    # Scoring: 1.0 if True, else 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 177: safe_browsing (bool)
# ---------------------------------------------------------------------------


def test_field_177_standard_contract_and_provided():
    automator = Field177Automator()
    assert automator.field_id == 177
    assert automator.name == "Field 177 Automator"
    assert automator.field_name == "field_177"
    assert automator._key == "safe_browsing"
    assert automator._kind == "bool"

    # Direct value provided
    assert automator.automate({"safe_browsing": True}) is True
    assert automator.automate({"safe_browsing": False}) is False
    assert automator.automate({"safe_browsing": "true"}) is True
    assert automator.automate({"safe_browsing": "false"}) is False


def test_field_177_context_fallbacks_and_defaults():
    automator = Field177Automator()

    # Context fallbacks: google_safe_browsing, is_safe_browsing, malware_free, safe_browsing_compliant
    assert automator.automate({"google_safe_browsing": True}) is True
    assert automator.automate({"is_safe_browsing": False}) is False
    assert automator.automate({"malware_free": True}) is True
    assert automator.automate({"safe_browsing_compliant": "yes"}) is True

    # Threat detections (inverse)
    assert automator.automate({"malware_detected": True}) is False
    assert automator.automate({"phishing_detected": "1"}) is False
    assert automator.automate({"malware_detected": False}) is True

    # Default fallback: True (safe)
    assert automator.automate({}) is True
    assert automator.automate({"safe_browsing": None}) is True
    assert automator.automate({"safe_browsing": ""}) is True


def test_field_177_validation_and_scoring():
    automator = Field177Automator()

    # Valid bools
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    # Invalid types
    for invalid in [0, 1, "true", 1.0, None, [True], {"safe": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg

    # Scoring: 1.0 if True, else 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 178: https_status (bool)
# ---------------------------------------------------------------------------


def test_field_178_standard_contract_and_provided():
    automator = Field178Automator()
    assert automator.field_id == 178
    assert automator.name == "Field 178 Automator"
    assert automator.field_name == "field_178"
    assert automator._key == "https_status"
    assert automator._kind == "bool"

    # Direct value provided
    assert automator.automate({"https_status": True}) is True
    assert automator.automate({"https_status": False}) is False
    assert automator.automate({"https_status": "yes"}) is True
    assert automator.automate({"https_status": "no"}) is False


def test_field_178_context_fallbacks_and_defaults():
    automator = Field178Automator()

    # Context fallbacks: https_enabled, is_https, uses_https, ssl_enabled
    assert automator.automate({"https_enabled": True}) is True
    assert automator.automate({"is_https": False}) is False
    assert automator.automate({"uses_https": True}) is True
    assert automator.automate({"ssl_enabled": "1"}) is True

    # URL inspection fallback
    assert automator.automate({"url": "https://example.com/page"}) is True
    assert automator.automate({"url": "http://insecure.example.com"}) is False

    # Default fallback: True
    assert automator.automate({}) is True
    assert automator.automate({"https_status": None}) is True
    assert automator.automate({"https_status": ""}) is True


def test_field_178_validation_and_scoring():
    automator = Field178Automator()

    # Valid bools
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    # Invalid types
    for invalid in [0, 1, "https", 1.0, None, [True], {"https": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg

    # Scoring: 1.0 if True, else 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 179: mixed_content (bool)
# ---------------------------------------------------------------------------


def test_field_179_standard_contract_and_provided():
    automator = Field179Automator()
    assert automator.field_id == 179
    assert automator.name == "Field 179 Automator"
    assert automator.field_name == "field_179"
    assert automator._key == "mixed_content"
    assert automator._kind == "bool"

    # Direct value provided
    assert automator.automate({"mixed_content": True}) is True
    assert automator.automate({"mixed_content": False}) is False
    assert automator.automate({"mixed_content": "1"}) is True
    assert automator.automate({"mixed_content": "0"}) is False


def test_field_179_context_fallbacks_and_defaults():
    automator = Field179Automator()

    # Context fallbacks: has_mixed_content, mixed_content_detected
    assert automator.automate({"has_mixed_content": True}) is True
    assert automator.automate({"mixed_content_detected": False}) is False

    # Negative aliases: no_mixed_content, mixed_content_free (inverse)
    assert automator.automate({"no_mixed_content": True}) is False
    assert automator.automate({"mixed_content_free": True}) is False
    assert automator.automate({"no_mixed_content": False}) is True

    # HTML content check with https url
    assert automator.automate({
        "url": "https://secure.example.com",
        "html": "<div><img src='http://insecure.example.com/pic.jpg'></div>"
    }) is True

    # Default fallback: False (no mixed content)
    assert automator.automate({}) is False
    assert automator.automate({"mixed_content": None}) is False
    assert automator.automate({"mixed_content": ""}) is False


def test_field_179_validation_and_scoring():
    automator = Field179Automator()

    # Valid bools
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    # Invalid types
    for invalid in [0, 1, "mixed", 1.0, None, [False], {"mixed": False}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg

    # Scoring: 1.0 if True, else 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 180: hsts_status (bool)
# ---------------------------------------------------------------------------


def test_field_180_standard_contract_and_provided():
    automator = Field180Automator()
    assert automator.field_id == 180
    assert automator.name == "Field 180 Automator"
    assert automator.field_name == "field_180"
    assert automator._key == "hsts_status"
    assert automator._kind == "bool"

    # Direct value provided
    assert automator.automate({"hsts_status": True}) is True
    assert automator.automate({"hsts_status": False}) is False
    assert automator.automate({"hsts_status": "yes"}) is True
    assert automator.automate({"hsts_status": "no"}) is False


def test_field_180_context_fallbacks_and_defaults():
    automator = Field180Automator()

    # Context fallbacks: hsts_enabled, has_hsts, strict_transport_security, hsts_header
    assert automator.automate({"hsts_enabled": True}) is True
    assert automator.automate({"has_hsts": False}) is False
    assert automator.automate({"strict_transport_security": True}) is True
    assert automator.automate({"hsts_header": "max-age=31536000"}) is True

    # Headers dict check
    assert automator.automate({"headers": {"Strict-Transport-Security": "max-age=31536000; includeSubDomains"}}) is True
    assert automator.automate({"headers": {"Content-Type": "text/html"}}) is False

    # Default fallback: True
    assert automator.automate({}) is True
    assert automator.automate({"hsts_status": None}) is True
    assert automator.automate({"hsts_status": ""}) is True


def test_field_180_validation_and_scoring():
    automator = Field180Automator()

    # Valid bools
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    # Invalid types
    for invalid in [0, 1, "hsts", 1.0, None, [True], {"hsts": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg

    # Scoring: 1.0 if True, else 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4
