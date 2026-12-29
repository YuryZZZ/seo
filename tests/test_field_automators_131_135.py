"""Tests for Field Automators 131 to 135.

Covers:
- Field131Automator (guest_post_links: int)
- Field132Automator (editorial_links: int)
- Field133Automator (directory_links: int)
- Field134Automator (profile_links: int)
- Field135Automator (comment_links: int)
"""

import pytest

from src.automation.field_automators.field_131_automator import Field131Automator
from src.automation.field_automators.field_132_automator import Field132Automator
from src.automation.field_automators.field_133_automator import Field133Automator
from src.automation.field_automators.field_134_automator import Field134Automator
from src.automation.field_automators.field_135_automator import Field135Automator


# ---------------------------------------------------------------------------
# Field 131: guest_post_links (int)
# ---------------------------------------------------------------------------


def test_field_131_standard_contract_and_provided():
    automator = Field131Automator()
    assert automator.field_id == 131
    assert automator.name == "Field 131 Automator"
    assert automator.field_name == "field_131"
    assert automator._key == "guest_post_links"

    # Direct value provided
    assert automator.automate({"guest_post_links": 12}) == 12
    assert automator.automate({"guest_post_links": "25"}) == 25
    assert automator.automate({"guest_post_links": 0}) == 0


def test_field_131_context_fallbacks_and_defaults():
    automator = Field131Automator()

    # Context fallbacks: backlinks * 0.20
    assert automator.automate({}) == 0
    assert automator.automate({"backlinks": 100}) == 20
    assert automator.automate({"total_backlinks": 50}) == 10
    assert (
        automator.automate(
            {
                "inbound_links": [
                    "http://a.com",
                    "http://b.com",
                    "http://c.com",
                    "http://d.com",
                    "http://e.com",
                ]
            }
        )
        == 1
    )
    assert automator.automate({"guest_post_links": None, "backlinks": 40}) == 8
    assert automator.automate({"guest_post_links": "", "backlinks": 0}) == 0


def test_field_131_validation_and_scoring():
    automator = Field131Automator()

    # Valid integers
    valid, msg = automator.validate(10)
    assert valid and msg == ""

    valid, msg = automator.validate(0)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, 12.5, "10", None, [10], {"links": 10}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg or "int" in msg.lower()

    # Scoring
    assert automator.score(15) == 0.8
    assert automator.score(1) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 132: editorial_links (int)
# ---------------------------------------------------------------------------


def test_field_132_standard_contract_and_provided():
    automator = Field132Automator()
    assert automator.field_id == 132
    assert automator.name == "Field 132 Automator"
    assert automator.field_name == "field_132"
    assert automator._key == "editorial_links"

    # Direct value provided
    assert automator.automate({"editorial_links": 8}) == 8
    assert automator.automate({"editorial_links": "14"}) == 14
    assert automator.automate({"editorial_links": 0}) == 0


def test_field_132_context_fallbacks_and_defaults():
    automator = Field132Automator()

    # Context fallbacks: backlinks * 0.35
    assert automator.automate({}) == 0
    assert automator.automate({"backlinks": 100}) == 35
    assert automator.automate({"total_backlinks": 40}) == 14
    assert (
        automator.automate(
            {"inbound_links": [f"http://example.com/{i}" for i in range(20)]}
        )
        == 7
    )
    assert automator.automate({"editorial_links": None, "backlinks": 60}) == 21
    assert automator.automate({"editorial_links": "", "backlinks": 0}) == 0


def test_field_132_validation_and_scoring():
    automator = Field132Automator()

    # Valid integers
    valid, msg = automator.validate(5)
    assert valid and msg == ""

    valid, msg = automator.validate(0)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, 14.2, "5", None, [5], {"links": 5}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg or "int" in msg.lower()

    # Scoring
    assert automator.score(8) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 133: directory_links (int)
# ---------------------------------------------------------------------------


def test_field_133_standard_contract_and_provided():
    automator = Field133Automator()
    assert automator.field_id == 133
    assert automator.name == "Field 133 Automator"
    assert automator.field_name == "field_133"
    assert automator._key == "directory_links"

    # Direct value provided
    assert automator.automate({"directory_links": 5}) == 5
    assert automator.automate({"directory_links": "18"}) == 18
    assert automator.automate({"directory_links": 0}) == 0


def test_field_133_context_fallbacks_and_defaults():
    automator = Field133Automator()

    # Context fallbacks: backlinks * 0.15
    assert automator.automate({}) == 0
    assert automator.automate({"backlinks": 100}) == 15
    assert automator.automate({"total_backlinks": 40}) == 6
    assert (
        automator.automate(
            {"inbound_links": [f"http://dir.com/{i}" for i in range(20)]}
        )
        == 3
    )
    assert automator.automate({"directory_links": None, "backlinks": 60}) == 9
    assert automator.automate({"directory_links": "", "backlinks": 0}) == 0


def test_field_133_validation_and_scoring():
    automator = Field133Automator()

    # Valid integers
    valid, msg = automator.validate(12)
    assert valid and msg == ""

    valid, msg = automator.validate(0)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, 3.14, "12", None, [12], {"links": 12}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg or "int" in msg.lower()

    # Scoring
    assert automator.score(5) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 134: profile_links (int)
# ---------------------------------------------------------------------------


def test_field_134_standard_contract_and_provided():
    automator = Field134Automator()
    assert automator.field_id == 134
    assert automator.name == "Field 134 Automator"
    assert automator.field_name == "field_134"
    assert automator._key == "profile_links"

    # Direct value provided
    assert automator.automate({"profile_links": 6}) == 6
    assert automator.automate({"profile_links": "22"}) == 22
    assert automator.automate({"profile_links": 0}) == 0


def test_field_134_context_fallbacks_and_defaults():
    automator = Field134Automator()

    # Context fallbacks: backlinks * 0.10
    assert automator.automate({}) == 0
    assert automator.automate({"backlinks": 100}) == 10
    assert automator.automate({"total_backlinks": 50}) == 5
    assert (
        automator.automate(
            {"inbound_links": [f"http://profile.com/{i}" for i in range(20)]}
        )
        == 2
    )
    assert automator.automate({"profile_links": None, "backlinks": 70}) == 7
    assert automator.automate({"profile_links": "", "backlinks": 0}) == 0


def test_field_134_validation_and_scoring():
    automator = Field134Automator()

    # Valid integers
    valid, msg = automator.validate(15)
    assert valid and msg == ""

    valid, msg = automator.validate(0)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, 6.7, "15", None, [15], {"links": 15}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg or "int" in msg.lower()

    # Scoring
    assert automator.score(20) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 135: comment_links (int)
# ---------------------------------------------------------------------------


def test_field_135_standard_contract_and_provided():
    automator = Field135Automator()
    assert automator.field_id == 135
    assert automator.name == "Field 135 Automator"
    assert automator.field_name == "field_135"
    assert automator._key == "comment_links"

    # Direct value provided
    assert automator.automate({"comment_links": 4}) == 4
    assert automator.automate({"comment_links": "16"}) == 16
    assert automator.automate({"comment_links": 0}) == 0


def test_field_135_context_fallbacks_and_defaults():
    automator = Field135Automator()

    # Context fallbacks: backlinks * 0.05
    assert automator.automate({}) == 0
    assert automator.automate({"backlinks": 100}) == 5
    assert automator.automate({"total_backlinks": 60}) == 3
    assert (
        automator.automate(
            {"inbound_links": [f"http://blog.com/{i}" for i in range(20)]}
        )
        == 1
    )
    assert automator.automate({"comment_links": None, "backlinks": 80}) == 4
    assert automator.automate({"comment_links": "", "backlinks": 0}) == 0


def test_field_135_validation_and_scoring():
    automator = Field135Automator()

    # Valid integers
    valid, msg = automator.validate(7)
    assert valid and msg == ""

    valid, msg = automator.validate(0)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, 8.9, "7", None, [7], {"links": 7}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg or "int" in msg.lower()

    # Scoring
    assert automator.score(4) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3
