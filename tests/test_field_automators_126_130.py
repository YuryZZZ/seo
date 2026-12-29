"""
Tests for Field Automators 126 through 130.
Validates standard automator contract, normalization, fallbacks, validation, and scoring.
"""

import pytest

from src.automation.field_automators.field_126_automator import Field126Automator
from src.automation.field_automators.field_127_automator import Field127Automator
from src.automation.field_automators.field_128_automator import Field128Automator
from src.automation.field_automators.field_129_automator import Field129Automator
from src.automation.field_automators.field_130_automator import Field130Automator


# ---------------------------------------------------------------------------
# Field 126: forum_mentions (int)
# ---------------------------------------------------------------------------


def test_field_126_standard_contract_and_provided():
    automator = Field126Automator()
    assert automator.field_id == 126
    assert automator.name == "Field 126 Automator"
    assert automator.field_name == "field_126"
    assert automator._key == "forum_mentions"
    assert automator._kind == "int"

    # Direct provided
    assert automator.automate({"forum_mentions": 25}) == 25
    assert automator.automate({"forum_mentions": "40"}) == 40
    assert automator.automate({"forum_mentions": 14.6}) == 15


def test_field_126_context_fallbacks_and_defaults():
    automator = Field126Automator()

    # Context fallbacks: brand_mentions * 0.15
    assert automator.automate({}) == 0
    assert automator.automate({"brand_mentions": 100}) == 15
    assert automator.automate({"brand_mentions": 50}) == 8
    assert automator.automate({"forum_mentions": None, "brand_mentions": 60}) == 9
    assert automator.automate({"forum_mentions": "", "brand_mentions": 0}) == 0


def test_field_126_validation_and_scoring():
    automator = Field126Automator()

    # Valid ints
    valid_i, err = automator.validate(25)
    assert valid_i is True
    assert err == ""

    valid_zero, err = automator.validate(0)
    assert valid_zero is True
    assert err == ""

    # Invalid types (booleans, floats, strings, lists, dicts, None)
    for invalid in [True, False, 12.5, "25", [25], {"mentions": 25}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected int" in err

    # Scoring: non-zero -> 0.8, zero -> 0.3
    assert automator.score(25) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 127: news_mentions (int)
# ---------------------------------------------------------------------------


def test_field_127_standard_contract_and_provided():
    automator = Field127Automator()
    assert automator.field_id == 127
    assert automator.name == "Field 127 Automator"
    assert automator.field_name == "field_127"
    assert automator._key == "news_mentions"
    assert automator._kind == "int"

    # Direct provided
    assert automator.automate({"news_mentions": 18}) == 18
    assert automator.automate({"news_mentions": "35"}) == 35
    assert automator.automate({"news_mentions": 8.4}) == 8


def test_field_127_context_fallbacks_and_defaults():
    automator = Field127Automator()

    # Context fallbacks: brand_mentions * 0.1
    assert automator.automate({}) == 0
    assert automator.automate({"brand_mentions": 100}) == 10
    assert automator.automate({"brand_mentions": 50}) == 5
    assert automator.automate({"news_mentions": None, "brand_mentions": 70}) == 7
    assert automator.automate({"news_mentions": "", "brand_mentions": 0}) == 0


def test_field_127_validation_and_scoring():
    automator = Field127Automator()

    # Valid ints
    valid_i, err = automator.validate(18)
    assert valid_i is True
    assert err == ""

    valid_zero, err = automator.validate(0)
    assert valid_zero is True
    assert err == ""

    # Invalid types
    for invalid in [True, False, 18.2, "18", [18], {"mentions": 18}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected int" in err

    # Scoring: non-zero -> 0.8, zero -> 0.3
    assert automator.score(18) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 128: podcast_mentions (int)
# ---------------------------------------------------------------------------


def test_field_128_standard_contract_and_provided():
    automator = Field128Automator()
    assert automator.field_id == 128
    assert automator.name == "Field 128 Automator"
    assert automator.field_name == "field_128"
    assert automator._key == "podcast_mentions"
    assert automator._kind == "int"

    # Direct provided
    assert automator.automate({"podcast_mentions": 12}) == 12
    assert automator.automate({"podcast_mentions": "20"}) == 20
    assert automator.automate({"podcast_mentions": 6.7}) == 7


def test_field_128_context_fallbacks_and_defaults():
    automator = Field128Automator()

    # Context fallbacks: brand_mentions * 0.05
    assert automator.automate({}) == 0
    assert automator.automate({"brand_mentions": 100}) == 5
    assert automator.automate({"brand_mentions": 80}) == 4
    assert automator.automate({"podcast_mentions": None, "brand_mentions": 40}) == 2
    assert automator.automate({"podcast_mentions": "", "brand_mentions": 0}) == 0


def test_field_128_validation_and_scoring():
    automator = Field128Automator()

    # Valid ints
    valid_i, err = automator.validate(12)
    assert valid_i is True
    assert err == ""

    valid_zero, err = automator.validate(0)
    assert valid_zero is True
    assert err == ""

    # Invalid types
    for invalid in [True, False, 12.3, "12", [12], {"mentions": 12}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected int" in err

    # Scoring: non-zero -> 0.8, zero -> 0.3
    assert automator.score(12) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 129: video_mentions (int)
# ---------------------------------------------------------------------------


def test_field_129_standard_contract_and_provided():
    automator = Field129Automator()
    assert automator.field_id == 129
    assert automator.name == "Field 129 Automator"
    assert automator.field_name == "field_129"
    assert automator._key == "video_mentions"
    assert automator._kind == "int"

    # Direct provided
    assert automator.automate({"video_mentions": 30}) == 30
    assert automator.automate({"video_mentions": "45"}) == 45
    assert automator.automate({"video_mentions": 15.2}) == 15


def test_field_129_context_fallbacks_and_defaults():
    automator = Field129Automator()

    # Context fallbacks: brand_mentions * 0.2
    assert automator.automate({}) == 0
    assert automator.automate({"brand_mentions": 100}) == 20
    assert automator.automate({"brand_mentions": 35}) == 7
    assert automator.automate({"video_mentions": None, "brand_mentions": 55}) == 11
    assert automator.automate({"video_mentions": "", "brand_mentions": 0}) == 0


def test_field_129_validation_and_scoring():
    automator = Field129Automator()

    # Valid ints
    valid_i, err = automator.validate(30)
    assert valid_i is True
    assert err == ""

    valid_zero, err = automator.validate(0)
    assert valid_zero is True
    assert err == ""

    # Invalid types
    for invalid in [True, False, 30.1, "30", [30], {"mentions": 30}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected int" in err

    # Scoring: non-zero -> 0.8, zero -> 0.3
    assert automator.score(30) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 130: infographic_embeds (int)
# ---------------------------------------------------------------------------


def test_field_130_standard_contract_and_provided():
    automator = Field130Automator()
    assert automator.field_id == 130
    assert automator.name == "Field 130 Automator"
    assert automator.field_name == "field_130"
    assert automator._key == "infographic_embeds"
    assert automator._kind == "int"

    # Direct provided
    assert automator.automate({"infographic_embeds": 10}) == 10
    assert automator.automate({"infographic_embeds": "22"}) == 22
    assert automator.automate({"infographic_embeds": 5.6}) == 6


def test_field_130_context_fallbacks_and_defaults():
    automator = Field130Automator()

    # Context fallbacks: brand_mentions * 0.1
    assert automator.automate({}) == 0
    assert automator.automate({"brand_mentions": 100}) == 10
    assert automator.automate({"brand_mentions": 50}) == 5
    assert automator.automate({"infographic_embeds": None, "brand_mentions": 60}) == 6
    assert automator.automate({"infographic_embeds": "", "brand_mentions": 0}) == 0


def test_field_130_validation_and_scoring():
    automator = Field130Automator()

    # Valid ints
    valid_i, err = automator.validate(10)
    assert valid_i is True
    assert err == ""

    valid_zero, err = automator.validate(0)
    assert valid_zero is True
    assert err == ""

    # Invalid types
    for invalid in [True, False, 10.4, "10", [10], {"embeds": 10}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected int" in err

    # Scoring: non-zero -> 0.8, zero -> 0.3
    assert automator.score(10) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3
