"""Tests for Field Automators 136 to 140.

Covers:
- Field136Automator (nofollow_links: int)
- Field137Automator (dofollow_links: int)
- Field138Automator (sponsored_links: int)
- Field139Automator (ugc_links: int)
- Field140Automator (sitewide_links: int)
"""

import pytest

from src.automation.field_automators.field_136_automator import Field136Automator
from src.automation.field_automators.field_137_automator import Field137Automator
from src.automation.field_automators.field_138_automator import Field138Automator
from src.automation.field_automators.field_139_automator import Field139Automator
from src.automation.field_automators.field_140_automator import Field140Automator


# ---------------------------------------------------------------------------
# Field 136: nofollow_links (int)
# ---------------------------------------------------------------------------


def test_field_136_standard_contract_and_provided():
    automator = Field136Automator()
    assert automator.field_id == 136
    assert automator.name == "Field 136 Automator"
    assert automator.field_name == "field_136"
    assert automator._key == "nofollow_links"

    # Direct value provided
    assert automator.automate({"nofollow_links": 15}) == 15
    assert automator.automate({"nofollow_links": "42"}) == 42
    assert automator.automate({"nofollow_links": 0}) == 0


def test_field_136_context_fallbacks_and_defaults():
    automator = Field136Automator()

    # Context fallbacks: backlinks * 0.30
    assert automator.automate({}) == 0
    assert automator.automate({"backlinks": 100}) == 30
    assert automator.automate({"total_backlinks": 50}) == 15
    assert (
        automator.automate(
            {"inbound_links": [f"http://example.com/{i}" for i in range(20)]}
        )
        == 6
    )
    assert automator.automate({"nofollow_links": None, "backlinks": 40}) == 12
    assert automator.automate({"nofollow_links": "", "backlinks": 0}) == 0


def test_field_136_validation_and_scoring():
    automator = Field136Automator()

    # Valid integers
    valid, msg = automator.validate(18)
    assert valid and msg == ""

    valid, msg = automator.validate(0)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, 18.5, "18", None, [18], {"links": 18}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg or "int" in msg.lower()

    # Scoring
    assert automator.score(25) == 0.8
    assert automator.score(1) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 137: dofollow_links (int)
# ---------------------------------------------------------------------------


def test_field_137_standard_contract_and_provided():
    automator = Field137Automator()
    assert automator.field_id == 137
    assert automator.name == "Field 137 Automator"
    assert automator.field_name == "field_137"
    assert automator._key == "dofollow_links"

    # Direct value provided
    assert automator.automate({"dofollow_links": 35}) == 35
    assert automator.automate({"dofollow_links": "80"}) == 80
    assert automator.automate({"dofollow_links": 0}) == 0


def test_field_137_context_fallbacks_and_defaults():
    automator = Field137Automator()

    # Context fallbacks: backlinks * 0.70
    assert automator.automate({}) == 0
    assert automator.automate({"backlinks": 100}) == 70
    assert automator.automate({"total_backlinks": 50}) == 35
    assert (
        automator.automate(
            {"inbound_links": [f"http://example.com/{i}" for i in range(20)]}
        )
        == 14
    )
    assert automator.automate({"dofollow_links": None, "backlinks": 60}) == 42
    assert automator.automate({"dofollow_links": "", "backlinks": 0}) == 0


def test_field_137_validation_and_scoring():
    automator = Field137Automator()

    # Valid integers
    valid, msg = automator.validate(45)
    assert valid and msg == ""

    valid, msg = automator.validate(0)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, 45.2, "45", None, [45], {"links": 45}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg or "int" in msg.lower()

    # Scoring
    assert automator.score(50) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 138: sponsored_links (int)
# ---------------------------------------------------------------------------


def test_field_138_standard_contract_and_provided():
    automator = Field138Automator()
    assert automator.field_id == 138
    assert automator.name == "Field 138 Automator"
    assert automator.field_name == "field_138"
    assert automator._key == "sponsored_links"

    # Direct value provided
    assert automator.automate({"sponsored_links": 3}) == 3
    assert automator.automate({"sponsored_links": "9"}) == 9
    assert automator.automate({"sponsored_links": 0}) == 0


def test_field_138_context_fallbacks_and_defaults():
    automator = Field138Automator()

    # Context fallbacks: backlinks * 0.05
    assert automator.automate({}) == 0
    assert automator.automate({"backlinks": 100}) == 5
    assert automator.automate({"total_backlinks": 60}) == 3
    assert (
        automator.automate(
            {"inbound_links": [f"http://sponsored.com/{i}" for i in range(20)]}
        )
        == 1
    )
    assert automator.automate({"sponsored_links": None, "backlinks": 80}) == 4
    assert automator.automate({"sponsored_links": "", "backlinks": 0}) == 0


def test_field_138_validation_and_scoring():
    automator = Field138Automator()

    # Valid integers
    valid, msg = automator.validate(6)
    assert valid and msg == ""

    valid, msg = automator.validate(0)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, 6.1, "6", None, [6], {"links": 6}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg or "int" in msg.lower()

    # Scoring
    assert automator.score(3) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 139: ugc_links (int)
# ---------------------------------------------------------------------------


def test_field_139_standard_contract_and_provided():
    automator = Field139Automator()
    assert automator.field_id == 139
    assert automator.name == "Field 139 Automator"
    assert automator.field_name == "field_139"
    assert automator._key == "ugc_links"

    # Direct value provided
    assert automator.automate({"ugc_links": 7}) == 7
    assert automator.automate({"ugc_links": "19"}) == 19
    assert automator.automate({"ugc_links": 0}) == 0


def test_field_139_context_fallbacks_and_defaults():
    automator = Field139Automator()

    # Context fallbacks: backlinks * 0.05
    assert automator.automate({}) == 0
    assert automator.automate({"backlinks": 100}) == 5
    assert automator.automate({"total_backlinks": 60}) == 3
    assert (
        automator.automate(
            {"inbound_links": [f"http://ugc.com/{i}" for i in range(20)]}
        )
        == 1
    )
    assert automator.automate({"ugc_links": None, "backlinks": 80}) == 4
    assert automator.automate({"ugc_links": "", "backlinks": 0}) == 0


def test_field_139_validation_and_scoring():
    automator = Field139Automator()

    # Valid integers
    valid, msg = automator.validate(8)
    assert valid and msg == ""

    valid, msg = automator.validate(0)
    assert valid and msg == ""

    # Invalid types
    for invalid in [False, True, 4.4, "8", None, [8], {"links": 8}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg or "int" in msg.lower()

    # Scoring
    assert automator.score(12) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 140: sitewide_links (int)
# ---------------------------------------------------------------------------


def test_field_140_standard_contract_and_provided():
    automator = Field140Automator()
    assert automator.field_id == 140
    assert automator.name == "Field 140 Automator"
    assert automator.field_name == "field_140"
    assert automator._key == "sitewide_links"

    # Direct value provided
    assert automator.automate({"sitewide_links": 2}) == 2
    assert automator.automate({"sitewide_links": "6"}) == 6
    assert automator.automate({"sitewide_links": 0}) == 0


def test_field_140_context_fallbacks_and_defaults():
    automator = Field140Automator()

    # Context fallbacks: backlinks * 0.02
    assert automator.automate({}) == 0
    assert automator.automate({"backlinks": 100}) == 2
    assert automator.automate({"total_backlinks": 50}) == 1
    assert (
        automator.automate(
            {"inbound_links": [f"http://sitewide.com/{i}" for i in range(100)]}
        )
        == 2
    )
    assert automator.automate({"sitewide_links": None, "backlinks": 200}) == 4
    assert automator.automate({"sitewide_links": "", "backlinks": 0}) == 0


def test_field_140_validation_and_scoring():
    automator = Field140Automator()

    # Valid integers
    valid, msg = automator.validate(3)
    assert valid and msg == ""

    valid, msg = automator.validate(0)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, 2.5, "3", None, [3], {"links": 3}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg or "int" in msg.lower()

    # Scoring
    assert automator.score(5) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3
