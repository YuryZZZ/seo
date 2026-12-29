"""
Tests for Field Automators 091 through 095.
Validates standard automator contract, normalization, fallbacks, validation, and scoring.
"""

import pytest

from src.automation.field_automators.field_091_automator import Field091Automator
from src.automation.field_automators.field_092_automator import Field092Automator
from src.automation.field_automators.field_093_automator import Field093Automator
from src.automation.field_automators.field_094_automator import Field094Automator
from src.automation.field_automators.field_095_automator import Field095Automator


# ---------------------------------------------------------------------------
# Field 091: topic_coverage (float)
# ---------------------------------------------------------------------------


def test_field_091_standard_contract_and_provided():
    automator = Field091Automator()
    assert automator.field_id == 91
    assert automator.name == "Field 091 Automator"
    assert automator.field_name == "field_091"
    assert automator._key == "topic_coverage"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"topic_coverage": 85.5}) == 85.5
    assert automator.automate({"topic_coverage": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"topic_coverage": 75}) == 75.0

    # String float normalization
    assert automator.automate({"topic_coverage": "82.4"}) == 82.4
    assert automator.automate({"topic_coverage": "0.0"}) == 0.0
    assert automator.automate({"topic_coverage": "-10.0"}) == -10.0


def test_field_091_context_fallbacks_and_defaults():
    automator = Field091Automator()

    # Default fallback is 62.0 when absent, None, or empty string
    assert automator.automate({}) == 62.0
    assert automator.automate({"topic_coverage": None}) == 62.0
    assert automator.automate({"topic_coverage": ""}) == 62.0
    assert automator.automate({"topic_coverage": "invalid"}) == 0.0


def test_field_091_validation_and_scoring():
    automator = Field091Automator()

    # Valid float / int
    valid_f, err = automator.validate(62.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(70)
    assert valid_i is True
    assert err == ""

    valid_zero, err = automator.validate(0.0)
    assert valid_zero is True

    # Invalid types
    for invalid in [True, False, "62.0", [62.0], {"val": 62.0}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in err

    # Scoring: non-zero gives 0.8, zero gives 0.3
    assert automator.score(62.0) == 0.8
    assert automator.score(1.0) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score(0) == 0.3


# ---------------------------------------------------------------------------
# Field 092: entity_coverage (float)
# ---------------------------------------------------------------------------


def test_field_092_standard_contract_and_provided():
    automator = Field092Automator()
    assert automator.field_id == 92
    assert automator.name == "Field 092 Automator"
    assert automator.field_name == "field_092"
    assert automator._key == "entity_coverage"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"entity_coverage": 90.5}) == 90.5
    assert automator.automate({"entity_coverage": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"entity_coverage": 80}) == 80.0

    # String float normalization
    assert automator.automate({"entity_coverage": "88.2"}) == 88.2
    assert automator.automate({"entity_coverage": "0.0"}) == 0.0
    assert automator.automate({"entity_coverage": "-5.0"}) == -5.0


def test_field_092_context_fallbacks_and_defaults():
    automator = Field092Automator()

    # Empty context: entities defaults to empty list -> len([]) * 10.0 = 0.0
    assert automator.automate({}) == 0.0
    assert automator.automate({"entity_coverage": None}) == 0.0
    assert automator.automate({"entity_coverage": ""}) == 0.0
    assert automator.automate({"entity_coverage": "invalid"}) == 0.0

    # Dynamic fallback with entities list
    assert automator.automate({"entities": ["Alpha", "Beta", "Gamma"]}) == 30.0
    assert automator.automate({"entities": [f"E{i}" for i in range(12)]}) == 100.0  # capped at 100.0

    # Dynamic fallback when entities is not a list -> 45.0
    assert automator.automate({"entities": "not_a_list"}) == 45.0
    assert automator.automate({"entities": 123}) == 45.0


def test_field_092_validation_and_scoring():
    automator = Field092Automator()

    # Valid float / int
    valid_f, err = automator.validate(30.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(45)
    assert valid_i is True
    assert err == ""

    valid_zero, err = automator.validate(0.0)
    assert valid_zero is True

    # Invalid types
    for invalid in [True, False, "30.0", [30.0], {"val": 30.0}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in err

    # Scoring: non-zero gives 0.8, zero gives 0.3
    assert automator.score(30.0) == 0.8
    assert automator.score(45.0) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score(0) == 0.3


# ---------------------------------------------------------------------------
# Field 093: sentiment_score (float)
# ---------------------------------------------------------------------------


def test_field_093_standard_contract_and_provided():
    automator = Field093Automator()
    assert automator.field_id == 93
    assert automator.name == "Field 093 Automator"
    assert automator.field_name == "field_093"
    assert automator._key == "sentiment_score"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"sentiment_score": 0.85}) == 0.85
    assert automator.automate({"sentiment_score": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"sentiment_score": 1}) == 1.0

    # String float normalization
    assert automator.automate({"sentiment_score": "0.75"}) == 0.75
    assert automator.automate({"sentiment_score": "0.0"}) == 0.0
    assert automator.automate({"sentiment_score": "-0.5"}) == -0.5


def test_field_093_context_fallbacks_and_defaults():
    automator = Field093Automator()

    # Fallback default is 0.1
    assert automator.automate({}) == 0.1
    assert automator.automate({"sentiment_score": None}) == 0.1
    assert automator.automate({"sentiment_score": ""}) == 0.1
    assert automator.automate({"sentiment_score": "invalid"}) == 0.0


def test_field_093_validation_and_scoring():
    automator = Field093Automator()

    # Valid float / int
    valid_f, err = automator.validate(0.1)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(1)
    assert valid_i is True
    assert err == ""

    valid_zero, err = automator.validate(0.0)
    assert valid_zero is True

    # Invalid types
    for invalid in [True, False, "0.1", [0.1], {"val": 0.1}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in err

    # Scoring: non-zero gives 0.8, zero gives 0.3
    assert automator.score(0.1) == 0.8
    assert automator.score(0.85) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score(0) == 0.3


# ---------------------------------------------------------------------------
# Field 094: readability_grade (float)
# ---------------------------------------------------------------------------


def test_field_094_standard_contract_and_provided():
    automator = Field094Automator()
    assert automator.field_id == 94
    assert automator.name == "Field 094 Automator"
    assert automator.field_name == "field_094"
    assert automator._key == "readability_grade"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"readability_grade": 8.5}) == 8.5
    assert automator.automate({"readability_grade": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"readability_grade": 9}) == 9.0

    # String float normalization
    assert automator.automate({"readability_grade": "7.8"}) == 7.8
    assert automator.automate({"readability_grade": "0.0"}) == 0.0
    assert automator.automate({"readability_grade": "-1.0"}) == -1.0


def test_field_094_context_fallbacks_and_defaults():
    automator = Field094Automator()

    # Empty context: words is empty -> 0.39 * 0 + 6.0 = 6.0
    assert automator.automate({}) == 6.0
    assert automator.automate({"readability_grade": None}) == 6.0
    assert automator.automate({"readability_grade": ""}) == 6.0
    assert automator.automate({"readability_grade": "invalid"}) == 0.0

    # Dynamic fallback with content text
    assert automator.automate({"content": "This is a quick sentence. Here is another sentence."}) == 7.75


def test_field_094_validation_and_scoring():
    automator = Field094Automator()

    # Valid float / int
    valid_f, err = automator.validate(6.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(8)
    assert valid_i is True
    assert err == ""

    valid_zero, err = automator.validate(0.0)
    assert valid_zero is True

    # Invalid types
    for invalid in [True, False, "6.0", [6.0], {"val": 6.0}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in err

    # Scoring: non-zero gives 0.8, zero gives 0.3
    assert automator.score(6.0) == 0.8
    assert automator.score(8.5) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score(0) == 0.3


# ---------------------------------------------------------------------------
# Field 095: engagement_potential (float)
# ---------------------------------------------------------------------------


def test_field_095_standard_contract_and_provided():
    automator = Field095Automator()
    assert automator.field_id == 95
    assert automator.name == "Field 095 Automator"
    assert automator.field_name == "field_095"
    assert automator._key == "engagement_potential"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"engagement_potential": 78.5}) == 78.5
    assert automator.automate({"engagement_potential": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"engagement_potential": 70}) == 70.0

    # String float normalization
    assert automator.automate({"engagement_potential": "82.3"}) == 82.3
    assert automator.automate({"engagement_potential": "0.0"}) == 0.0
    assert automator.automate({"engagement_potential": "-4.0"}) == -4.0


def test_field_095_context_fallbacks_and_defaults():
    automator = Field095Automator()

    # Fallback default is 68.0
    assert automator.automate({}) == 68.0
    assert automator.automate({"engagement_potential": None}) == 68.0
    assert automator.automate({"engagement_potential": ""}) == 68.0
    assert automator.automate({"engagement_potential": "invalid"}) == 0.0


def test_field_095_validation_and_scoring():
    automator = Field095Automator()

    # Valid float / int
    valid_f, err = automator.validate(68.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(75)
    assert valid_i is True
    assert err == ""

    valid_zero, err = automator.validate(0.0)
    assert valid_zero is True

    # Invalid types
    for invalid in [True, False, "68.0", [68.0], {"val": 68.0}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in err

    # Scoring: non-zero gives 0.8, zero gives 0.3
    assert automator.score(68.0) == 0.8
    assert automator.score(80.0) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score(0) == 0.3
