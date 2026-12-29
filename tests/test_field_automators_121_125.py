"""
Tests for Field Automators 121 through 125.
Validates standard automator contract, normalization, fallbacks, validation, and scoring.
"""

import pytest

from src.automation.field_automators.field_121_automator import Field121Automator
from src.automation.field_automators.field_122_automator import Field122Automator
from src.automation.field_automators.field_123_automator import Field123Automator
from src.automation.field_automators.field_124_automator import Field124Automator
from src.automation.field_automators.field_125_automator import Field125Automator


# ---------------------------------------------------------------------------
# Field 121: twitter_shares (int)
# ---------------------------------------------------------------------------


def test_field_121_standard_contract_and_provided():
    automator = Field121Automator()
    assert automator.field_id == 121
    assert automator.name == "Field 121 Automator"
    assert automator.field_name == "field_121"
    assert automator._key == "twitter_shares"
    assert automator._kind == "int"

    # Direct provided
    assert automator.automate({"twitter_shares": 120}) == 120
    assert automator.automate({"twitter_shares": "85"}) == 85
    assert automator.automate({"twitter_shares": 45.6}) == 46


def test_field_121_context_fallbacks_and_defaults():
    automator = Field121Automator()

    # Context fallbacks: social_shares * 0.3
    assert automator.automate({}) == 0
    assert automator.automate({"social_shares": 100}) == 30
    assert automator.automate({"social_shares": 45}) == 14
    assert automator.automate({"twitter_shares": None, "social_shares": 50}) == 15
    assert automator.automate({"twitter_shares": "", "social_shares": 0}) == 0


def test_field_121_validation_and_scoring():
    automator = Field121Automator()

    # Valid ints
    valid_i, err = automator.validate(120)
    assert valid_i is True
    assert err == ""

    valid_zero, err = automator.validate(0)
    assert valid_zero is True
    assert err == ""

    # Invalid types (booleans, floats, strings, lists, dicts, None)
    for invalid in [True, False, 12.5, "120", [120], {"shares": 120}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected int" in err

    # Scoring: non-zero -> 0.8, zero -> 0.3
    assert automator.score(120) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 122: linkedin_shares (int)
# ---------------------------------------------------------------------------


def test_field_122_standard_contract_and_provided():
    automator = Field122Automator()
    assert automator.field_id == 122
    assert automator.name == "Field 122 Automator"
    assert automator.field_name == "field_122"
    assert automator._key == "linkedin_shares"
    assert automator._kind == "int"

    # Direct provided
    assert automator.automate({"linkedin_shares": 75}) == 75
    assert automator.automate({"linkedin_shares": "60"}) == 60
    assert automator.automate({"linkedin_shares": 29.4}) == 29


def test_field_122_context_fallbacks_and_defaults():
    automator = Field122Automator()

    # Context fallbacks: social_shares * 0.2
    assert automator.automate({}) == 0
    assert automator.automate({"social_shares": 100}) == 20
    assert automator.automate({"social_shares": 35}) == 7
    assert automator.automate({"linkedin_shares": None, "social_shares": 80}) == 16
    assert automator.automate({"linkedin_shares": "", "social_shares": 0}) == 0


def test_field_122_validation_and_scoring():
    automator = Field122Automator()

    # Valid ints
    valid_i, err = automator.validate(75)
    assert valid_i is True
    assert err == ""

    valid_zero, err = automator.validate(0)
    assert valid_zero is True
    assert err == ""

    # Invalid types
    for invalid in [True, False, 75.5, "75", [75], {"shares": 75}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected int" in err

    # Scoring: non-zero -> 0.8, zero -> 0.3
    assert automator.score(75) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 123: pinterest_shares (int)
# ---------------------------------------------------------------------------


def test_field_123_standard_contract_and_provided():
    automator = Field123Automator()
    assert automator.field_id == 123
    assert automator.name == "Field 123 Automator"
    assert automator.field_name == "field_123"
    assert automator._key == "pinterest_shares"
    assert automator._kind == "int"

    # Direct provided
    assert automator.automate({"pinterest_shares": 40}) == 40
    assert automator.automate({"pinterest_shares": "35"}) == 35
    assert automator.automate({"pinterest_shares": 18.7}) == 19


def test_field_123_context_fallbacks_and_defaults():
    automator = Field123Automator()

    # Context fallbacks: social_shares * 0.1
    assert automator.automate({}) == 0
    assert automator.automate({"social_shares": 100}) == 10
    assert automator.automate({"social_shares": 50}) == 5
    assert automator.automate({"social_shares": 45}) == 4
    assert automator.automate({"pinterest_shares": None, "social_shares": 90}) == 9
    assert automator.automate({"pinterest_shares": "", "social_shares": 0}) == 0


def test_field_123_validation_and_scoring():
    automator = Field123Automator()

    # Valid ints
    valid_i, err = automator.validate(40)
    assert valid_i is True
    assert err == ""

    valid_zero, err = automator.validate(0)
    assert valid_zero is True
    assert err == ""

    # Invalid types
    for invalid in [True, False, 40.2, "40", [40], {"shares": 40}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected int" in err

    # Scoring: non-zero -> 0.8, zero -> 0.3
    assert automator.score(40) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 124: reddit_mentions (int)
# ---------------------------------------------------------------------------


def test_field_124_standard_contract_and_provided():
    automator = Field124Automator()
    assert automator.field_id == 124
    assert automator.name == "Field 124 Automator"
    assert automator.field_name == "field_124"
    assert automator._key == "reddit_mentions"
    assert automator._kind == "int"

    # Direct provided
    assert automator.automate({"reddit_mentions": 18}) == 18
    assert automator.automate({"reddit_mentions": "24"}) == 24
    assert automator.automate({"reddit_mentions": 11.2}) == 11


def test_field_124_context_fallbacks_and_defaults():
    automator = Field124Automator()

    # Context fallbacks: brand_mentions * 0.3
    assert automator.automate({}) == 0
    assert automator.automate({"brand_mentions": 100}) == 30
    assert automator.automate({"brand_mentions": 25}) == 8
    assert automator.automate({"reddit_mentions": None, "brand_mentions": 40}) == 12
    assert automator.automate({"reddit_mentions": "", "brand_mentions": 0}) == 0


def test_field_124_validation_and_scoring():
    automator = Field124Automator()

    # Valid ints
    valid_i, err = automator.validate(18)
    assert valid_i is True
    assert err == ""

    valid_zero, err = automator.validate(0)
    assert valid_zero is True
    assert err == ""

    # Invalid types
    for invalid in [True, False, 18.5, "18", [18], {"mentions": 18}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected int" in err

    # Scoring: non-zero -> 0.8, zero -> 0.3
    assert automator.score(18) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 125: quora_mentions (int)
# ---------------------------------------------------------------------------


def test_field_125_standard_contract_and_provided():
    automator = Field125Automator()
    assert automator.field_id == 125
    assert automator.name == "Field 125 Automator"
    assert automator.field_name == "field_125"
    assert automator._key == "quora_mentions"
    assert automator._kind == "int"

    # Direct provided
    assert automator.automate({"quora_mentions": 14}) == 14
    assert automator.automate({"quora_mentions": "30"}) == 30
    assert automator.automate({"quora_mentions": 9.8}) == 10


def test_field_125_context_fallbacks_and_defaults():
    automator = Field125Automator()

    # Context fallbacks: brand_mentions * 0.2
    assert automator.automate({}) == 0
    assert automator.automate({"brand_mentions": 100}) == 20
    assert automator.automate({"brand_mentions": 35}) == 7
    assert automator.automate({"quora_mentions": None, "brand_mentions": 50}) == 10
    assert automator.automate({"quora_mentions": "", "brand_mentions": 0}) == 0


def test_field_125_validation_and_scoring():
    automator = Field125Automator()

    # Valid ints
    valid_i, err = automator.validate(14)
    assert valid_i is True
    assert err == ""

    valid_zero, err = automator.validate(0)
    assert valid_zero is True
    assert err == ""

    # Invalid types
    for invalid in [True, False, 14.5, "14", [14], {"mentions": 14}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected int" in err

    # Scoring: non-zero -> 0.8, zero -> 0.3
    assert automator.score(14) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3
