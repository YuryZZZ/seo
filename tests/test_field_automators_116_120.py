"""
Tests for Field Automators 116 through 120.
Validates standard automator contract, normalization, fallbacks, validation, and scoring.
"""

import pytest

from src.automation.field_automators.field_116_automator import Field116Automator
from src.automation.field_automators.field_117_automator import Field117Automator
from src.automation.field_automators.field_118_automator import Field118Automator
from src.automation.field_automators.field_119_automator import Field119Automator
from src.automation.field_automators.field_120_automator import Field120Automator


# ---------------------------------------------------------------------------
# Field 116: keyword_difficulty_prediction (float)
# ---------------------------------------------------------------------------


def test_field_116_standard_contract_and_provided():
    automator = Field116Automator()
    assert automator.field_id == 116
    assert automator.name == "Field 116 Automator"
    assert automator.field_name == "field_116"
    assert automator._key == "keyword_difficulty_prediction"
    assert automator._kind == "float"

    # Direct floats/ints/strings provided
    assert automator.automate({"keyword_difficulty_prediction": 65.5}) == 65.5
    assert automator.automate({"keyword_difficulty_prediction": 70}) == 70.0
    assert automator.automate({"keyword_difficulty_prediction": "48.2"}) == 48.2
    assert automator.automate({"keyword_difficulty_prediction": "invalid_float"}) == 0.0


def test_field_116_context_fallbacks_and_defaults():
    automator = Field116Automator()

    # Defaults to 54.0
    assert automator.automate({}) == 54.0
    assert automator.automate({"keyword_difficulty_prediction": None}) == 54.0
    assert automator.automate({"keyword_difficulty_prediction": ""}) == 54.0


def test_field_116_validation_and_scoring():
    automator = Field116Automator()

    # Valid floats/ints
    valid_f, err = automator.validate(54.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(50)
    assert valid_i is True
    assert err == ""

    # Invalid types (booleans, strings, lists, dicts, None)
    for invalid in [True, False, "54.0", [54.0], {"score": 54.0}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in err

    # Scoring: non-zero -> 0.8, zero -> 0.3
    assert automator.score(54.0) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 117: content_gap_analysis (object)
# ---------------------------------------------------------------------------


def test_field_117_standard_contract_and_provided():
    automator = Field117Automator()
    assert automator.field_id == 117
    assert automator.name == "Field 117 Automator"
    assert automator.field_name == "field_117"
    assert automator._key == "content_gap_analysis"
    assert automator._kind == "object"

    # Direct dict provided
    custom_gap = {"missing_topics": ["semantic search", "vector embeddings"], "missing_count": 2}
    assert automator.automate({"content_gap_analysis": custom_gap}) == custom_gap

    # Scalar wrapped in {"value": ...}
    assert automator.automate({"content_gap_analysis": "gap_found"}) == {"value": "gap_found"}
    assert automator.automate({"content_gap_analysis": 12}) == {"value": 12}


def test_field_117_context_fallbacks_and_defaults():
    automator = Field117Automator()

    # Empty context defaults to {"missing_topics": [], "missing_count": 0}
    expected_default = {"missing_topics": [], "missing_count": 0}
    assert automator.automate({}) == expected_default
    assert automator.automate({"content_gap_analysis": None}) == expected_default
    assert automator.automate({"content_gap_analysis": ""}) == expected_default


def test_field_117_validation_and_scoring():
    automator = Field117Automator()

    # Valid dict
    valid_dict, err = automator.validate({"missing_topics": [], "missing_count": 0})
    assert valid_dict is True
    assert err == ""

    valid_empty, err = automator.validate({})
    assert valid_empty is True
    assert err == ""

    # Invalid types
    for invalid in ["not_a_dict", 123, 45.6, True, False, ["topics"], None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected dict" in err

    # Scoring: min(1.0, 0.3 + size * 0.2)
    assert automator.score({}) == 0.3
    assert automator.score({"k1": 1}) == pytest.approx(0.5)
    assert automator.score({"missing_topics": [], "missing_count": 0}) == pytest.approx(0.7)
    assert automator.score({"k1": 1, "k2": 2, "k3": 3}) == pytest.approx(0.9)
    assert automator.score({"k1": 1, "k2": 2, "k3": 3, "k4": 4}) == pytest.approx(1.0)
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 118: backlink_opportunities (array)
# ---------------------------------------------------------------------------


def test_field_118_standard_contract_and_provided():
    automator = Field118Automator()
    assert automator.field_id == 118
    assert automator.name == "Field 118 Automator"
    assert automator.field_name == "field_118"
    assert automator._key == "backlink_opportunities"
    assert automator._kind == "array"

    # Direct list provided
    custom_links = ["siteA.com/resource", "siteB.com/guide"]
    assert automator.automate({"backlink_opportunities": custom_links}) == custom_links

    # Comma-delimited string splitting
    assert automator.automate({"backlink_opportunities": "siteA.com, siteB.com"}) == ["siteA.com", "siteB.com"]

    # Scalar value wrapped in list
    assert automator.automate({"backlink_opportunities": 42}) == [42]


def test_field_118_context_fallbacks_and_defaults():
    automator = Field118Automator()

    # Defaults to ["Acquire links from topical industry publications"]
    expected_default = ["Acquire links from topical industry publications"]
    assert automator.automate({}) == expected_default
    assert automator.automate({"backlink_opportunities": None}) == expected_default
    assert automator.automate({"backlink_opportunities": ""}) == expected_default


def test_field_118_validation_and_scoring():
    automator = Field118Automator()

    # Valid list
    valid_list, err = automator.validate(["siteA.com", "siteB.com"])
    assert valid_list is True
    assert err == ""

    valid_empty, err = automator.validate([])
    assert valid_empty is True
    assert err == ""

    # Invalid types
    for invalid in ["not_a_list", 123, 45.6, True, False, {"site": "A"}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected list" in err

    # Scoring: len >= 3 -> 1.0, len >= 1 -> 0.6, len == 0 -> 0.2
    assert automator.score(["a", "b", "c"]) == 1.0
    assert automator.score(["a", "b", "c", "d"]) == 1.0
    assert automator.score(["a", "b"]) == 0.6
    assert automator.score(["a"]) == 0.6
    assert automator.score([]) == 0.2
    assert automator.score(None) == 0.2


# ---------------------------------------------------------------------------
# Field 119: rank_tracking_ai (object)
# ---------------------------------------------------------------------------


def test_field_119_standard_contract_and_provided():
    automator = Field119Automator()
    assert automator.field_id == 119
    assert automator.name == "Field 119 Automator"
    assert automator.field_name == "field_119"
    assert automator._key == "rank_tracking_ai"
    assert automator._kind == "object"

    # Direct dict provided
    custom_rank = {"current_rank": 5, "predicted_30d_rank": 3, "confidence": 0.85}
    assert automator.automate({"rank_tracking_ai": custom_rank}) == custom_rank

    # Scalar wrapped in {"value": ...}
    assert automator.automate({"rank_tracking_ai": "ranking_improved"}) == {"value": "ranking_improved"}


def test_field_119_context_fallbacks_and_defaults():
    automator = Field119Automator()

    # Empty context defaults to current_rank=20, predicted_30d_rank=18, confidence=0.61
    assert automator.automate({}) == {"current_rank": 20, "predicted_30d_rank": 18, "confidence": 0.61}

    # Context with rank_position_current
    assert automator.automate({"rank_position_current": 12}) == {
        "current_rank": 12,
        "predicted_30d_rank": 18,
        "confidence": 0.61,
    }
    assert automator.automate({"rank_tracking_ai": None, "rank_position_current": 8}) == {
        "current_rank": 8,
        "predicted_30d_rank": 18,
        "confidence": 0.61,
    }
    assert automator.automate({"rank_tracking_ai": ""}) == {
        "current_rank": 20,
        "predicted_30d_rank": 18,
        "confidence": 0.61,
    }


def test_field_119_validation_and_scoring():
    automator = Field119Automator()

    # Valid dict
    valid_dict, err = automator.validate({"current_rank": 20, "predicted_30d_rank": 18, "confidence": 0.61})
    assert valid_dict is True
    assert err == ""

    valid_empty, err = automator.validate({})
    assert valid_empty is True
    assert err == ""

    # Invalid types
    for invalid in ["not_a_dict", 123, 45.6, True, False, [20], None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected dict" in err

    # Scoring: min(1.0, 0.3 + size * 0.2)
    assert automator.score({}) == 0.3
    assert automator.score({"k1": 1}) == pytest.approx(0.5)
    assert automator.score({"current_rank": 20, "predicted_30d_rank": 18, "confidence": 0.61}) == pytest.approx(0.9)
    assert automator.score({"k1": 1, "k2": 2, "k3": 3, "k4": 4}) == pytest.approx(1.0)
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 120: facebook_shares (int)
# ---------------------------------------------------------------------------


def test_field_120_standard_contract_and_provided():
    automator = Field120Automator()
    assert automator.field_id == 120
    assert automator.name == "Field 120 Automator"
    assert automator.field_name == "field_120"
    assert automator._key == "facebook_shares"
    assert automator._kind == "int"

    # Direct provided
    assert automator.automate({"facebook_shares": 150}) == 150
    assert automator.automate({"facebook_shares": "250"}) == 250
    assert automator.automate({"facebook_shares": 120.6}) == 121


def test_field_120_context_fallbacks_and_defaults():
    automator = Field120Automator()

    # Context fallbacks: social_shares * 0.4
    assert automator.automate({}) == 0
    assert automator.automate({"social_shares": 100}) == 40
    assert automator.automate({"social_shares": 25}) == 10
    assert automator.automate({"facebook_shares": None, "social_shares": 50}) == 20
    assert automator.automate({"facebook_shares": "", "social_shares": 0}) == 0


def test_field_120_validation_and_scoring():
    automator = Field120Automator()

    # Valid ints
    valid_i, err = automator.validate(150)
    assert valid_i is True
    assert err == ""

    valid_zero, err = automator.validate(0)
    assert valid_zero is True
    assert err == ""

    # Invalid types (booleans, floats, strings, lists, dicts, None)
    for invalid in [True, False, 150.5, "150", [150], {"shares": 150}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected int" in err

    # Scoring: non-zero -> 0.8, zero -> 0.3
    assert automator.score(150) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3
