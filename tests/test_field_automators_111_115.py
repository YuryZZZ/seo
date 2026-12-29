"""
Tests for Field Automators 111 through 115.
Validates standard automator contract, normalization, fallbacks, validation, and scoring.
"""

import pytest

from src.automation.field_automators.field_111_automator import Field111Automator
from src.automation.field_automators.field_112_automator import Field112Automator
from src.automation.field_automators.field_113_automator import Field113Automator
from src.automation.field_automators.field_114_automator import Field114Automator
from src.automation.field_automators.field_115_automator import Field115Automator


# ---------------------------------------------------------------------------
# Field 111: majestic_integration (bool)
# ---------------------------------------------------------------------------


def test_field_111_standard_contract_and_provided():
    automator = Field111Automator()
    assert automator.field_id == 111
    assert automator.name == "Field 111 Automator"
    assert automator.field_name == "field_111"
    assert automator._key == "majestic_integration"
    assert automator._kind == "bool"

    # Direct booleans
    assert automator.automate({"majestic_integration": True}) is True
    assert automator.automate({"majestic_integration": False}) is False

    # Normalization from string/int
    assert automator.automate({"majestic_integration": "true"}) is True
    assert automator.automate({"majestic_integration": "1"}) is True
    assert automator.automate({"majestic_integration": "yes"}) is True
    assert automator.automate({"majestic_integration": 1}) is True

    assert automator.automate({"majestic_integration": "false"}) is False
    assert automator.automate({"majestic_integration": "0"}) is False
    assert automator.automate({"majestic_integration": "no"}) is False
    assert automator.automate({"majestic_integration": 0}) is False


def test_field_111_context_fallbacks_and_defaults():
    automator = Field111Automator()

    # Defaults to False
    assert automator.automate({}) is False
    assert automator.automate({"majestic_integration": None}) is False
    assert automator.automate({"majestic_integration": ""}) is False


def test_field_111_validation_and_scoring():
    automator = Field111Automator()

    # Valid booleans
    valid_t, err = automator.validate(True)
    assert valid_t is True
    assert err == ""

    valid_f, err = automator.validate(False)
    assert valid_f is True
    assert err == ""

    # Invalid types
    for invalid in ["True", "False", 1, 0, [True], {"val": True}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected bool" in err

    # Scoring
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4
    assert automator.score(None) == 0.4


# ---------------------------------------------------------------------------
# Field 112: ai_content_score (float)
# ---------------------------------------------------------------------------


def test_field_112_standard_contract_and_provided():
    automator = Field112Automator()
    assert automator.field_id == 112
    assert automator.name == "Field 112 Automator"
    assert automator.field_name == "field_112"
    assert automator._key == "ai_content_score"
    assert automator._kind == "float"

    # Direct floats/ints/strings provided
    assert automator.automate({"ai_content_score": 85.5}) == 85.5
    assert automator.automate({"ai_content_score": 90}) == 90.0
    assert automator.automate({"ai_content_score": "88.2"}) == 88.2
    assert automator.automate({"ai_content_score": "invalid_float"}) == 0.0


def test_field_112_context_fallbacks_and_defaults():
    automator = Field112Automator()

    # Defaults to 72.0
    assert automator.automate({}) == 72.0
    assert automator.automate({"ai_content_score": None}) == 72.0
    assert automator.automate({"ai_content_score": ""}) == 72.0


def test_field_112_validation_and_scoring():
    automator = Field112Automator()

    # Valid floats/ints
    valid_f, err = automator.validate(82.5)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(80)
    assert valid_i is True
    assert err == ""

    # Invalid types (booleans, strings, lists, dicts, None)
    for invalid in [True, False, "82.5", [82.5], {"score": 82.5}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in err

    # Scoring: non-zero -> 0.8, zero -> 0.3
    assert automator.score(75.0) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 113: seo_prediction_score (float)
# ---------------------------------------------------------------------------


def test_field_113_standard_contract_and_provided():
    automator = Field113Automator()
    assert automator.field_id == 113
    assert automator.name == "Field 113 Automator"
    assert automator.field_name == "field_113"
    assert automator._key == "seo_prediction_score"
    assert automator._kind == "float"

    # Direct values
    assert automator.automate({"seo_prediction_score": 91.0}) == 91.0
    assert automator.automate({"seo_prediction_score": 84}) == 84.0
    assert automator.automate({"seo_prediction_score": "78.4"}) == 78.4
    assert automator.automate({"seo_prediction_score": "not_float"}) == 0.0


def test_field_113_context_fallbacks_and_defaults():
    automator = Field113Automator()

    # Defaults to 76.0
    assert automator.automate({}) == 76.0
    assert automator.automate({"seo_prediction_score": None}) == 76.0
    assert automator.automate({"seo_prediction_score": ""}) == 76.0


def test_field_113_validation_and_scoring():
    automator = Field113Automator()

    # Valid floats/ints
    valid_f, err = automator.validate(76.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(70)
    assert valid_i is True
    assert err == ""

    # Invalid types
    for invalid in [True, False, "76.0", [76.0], {"score": 76.0}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in err

    # Scoring
    assert automator.score(80.0) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 114: trend_analysis (object)
# ---------------------------------------------------------------------------


def test_field_114_standard_contract_and_provided():
    automator = Field114Automator()
    assert automator.field_id == 114
    assert automator.name == "Field 114 Automator"
    assert automator.field_name == "field_114"
    assert automator._key == "trend_analysis"
    assert automator._kind == "object"

    # Direct dict provided
    custom_trend = {"trend": "upward", "confidence": 0.82, "velocity": 1.4}
    assert automator.automate({"trend_analysis": custom_trend}) == custom_trend

    # Scalar wrapped in {"value": ...}
    assert automator.automate({"trend_analysis": "upward_trend"}) == {"value": "upward_trend"}
    assert automator.automate({"trend_analysis": 100}) == {"value": 100}


def test_field_114_context_fallbacks_and_defaults():
    automator = Field114Automator()

    # Empty context defaults to {"trend": "stable", "confidence": 0.65}
    expected_default = {"trend": "stable", "confidence": 0.65}
    assert automator.automate({}) == expected_default
    assert automator.automate({"trend_analysis": None}) == expected_default
    assert automator.automate({"trend_analysis": ""}) == expected_default


def test_field_114_validation_and_scoring():
    automator = Field114Automator()

    # Valid dict
    valid_dict, err = automator.validate({"trend": "stable", "confidence": 0.65})
    assert valid_dict is True
    assert err == ""

    valid_empty, err = automator.validate({})
    assert valid_empty is True
    assert err == ""

    # Invalid types
    for invalid in ["not_a_dict", 123, 45.6, True, False, ["trend"], None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected dict" in err

    # Scoring: min(1.0, 0.3 + size * 0.2)
    assert automator.score({}) == 0.3
    assert automator.score({"k1": 1}) == pytest.approx(0.5)
    assert automator.score({"trend": "stable", "confidence": 0.65}) == pytest.approx(0.7)
    assert automator.score({"k1": 1, "k2": 2, "k3": 3}) == pytest.approx(0.9)
    assert automator.score({"k1": 1, "k2": 2, "k3": 3, "k4": 4}) == pytest.approx(1.0)
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 115: competitor_forecasting (object)
# ---------------------------------------------------------------------------


def test_field_115_standard_contract_and_provided():
    automator = Field115Automator()
    assert automator.field_id == 115
    assert automator.name == "Field 115 Automator"
    assert automator.field_name == "field_115"
    assert automator._key == "competitor_forecasting"
    assert automator._kind == "object"

    # Direct dict provided
    custom_fc = {"predicted_rank_change_30d": -4, "confidence": 0.75, "competitor": "example.com"}
    assert automator.automate({"competitor_forecasting": custom_fc}) == custom_fc

    # Scalar wrapped in {"value": ...}
    assert automator.automate({"competitor_forecasting": "fc_result"}) == {"value": "fc_result"}
    assert automator.automate({"competitor_forecasting": 25}) == {"value": 25}


def test_field_115_context_fallbacks_and_defaults():
    automator = Field115Automator()

    # Empty context defaults to {"predicted_rank_change_30d": -2, "confidence": 0.58}
    expected_default = {"predicted_rank_change_30d": -2, "confidence": 0.58}
    assert automator.automate({}) == expected_default
    assert automator.automate({"competitor_forecasting": None}) == expected_default
    assert automator.automate({"competitor_forecasting": ""}) == expected_default


def test_field_115_validation_and_scoring():
    automator = Field115Automator()

    # Valid dict
    valid_dict, err = automator.validate({"predicted_rank_change_30d": -2, "confidence": 0.58})
    assert valid_dict is True
    assert err == ""

    valid_empty, err = automator.validate({})
    assert valid_empty is True
    assert err == ""

    # Invalid types
    for invalid in ["not_a_dict", 123, 45.6, True, False, ["list"], None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected dict" in err

    # Scoring: min(1.0, 0.3 + size * 0.2)
    assert automator.score({}) == 0.3
    assert automator.score({"k1": 1}) == pytest.approx(0.5)
    assert automator.score({"predicted_rank_change_30d": -2, "confidence": 0.58}) == pytest.approx(0.7)
    assert automator.score({"k1": 1, "k2": 2, "k3": 3}) == pytest.approx(0.9)
    assert automator.score({"k1": 1, "k2": 2, "k3": 3, "k4": 4}) == pytest.approx(1.0)
    assert automator.score(None) == 0.3
