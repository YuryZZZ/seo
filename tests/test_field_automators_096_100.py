"""
Tests for Field Automators 096 through 100.
Validates standard automator contract, normalization, fallbacks, validation, and scoring.
"""

import pytest

from src.automation.field_automators.field_096_automator import Field096Automator
from src.automation.field_automators.field_097_automator import Field097Automator
from src.automation.field_automators.field_098_automator import Field098Automator
from src.automation.field_automators.field_099_automator import Field099Automator
from src.automation.field_automators.field_100_automator import Field100Automator


# ---------------------------------------------------------------------------
# Field 096: load_time (float)
# ---------------------------------------------------------------------------


def test_field_096_standard_contract_and_provided():
    automator = Field096Automator()
    assert automator.field_id == 96
    assert automator.name == "Field 096 Automator"
    assert automator.field_name == "field_096"
    assert automator._key == "load_time"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"load_time": 1850.5}) == 1850.5
    assert automator.automate({"load_time": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"load_time": 1800}) == 1800.0

    # String float normalization
    assert automator.automate({"load_time": "2100.2"}) == 2100.2
    assert automator.automate({"load_time": "0.0"}) == 0.0
    assert automator.automate({"load_time": "-500.0"}) == -500.0


def test_field_096_context_fallbacks_and_defaults():
    automator = Field096Automator()

    # Default fallback is 2400.0 when absent, None, or empty string
    assert automator.automate({}) == 2400.0
    assert automator.automate({"load_time": None}) == 2400.0
    assert automator.automate({"load_time": ""}) == 2400.0
    assert automator.automate({"load_time": "invalid"}) == 0.0


def test_field_096_validation_and_scoring():
    automator = Field096Automator()

    # Valid float / int
    valid_f, err = automator.validate(2400.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(2000)
    assert valid_i is True
    assert err == ""

    valid_zero, err = automator.validate(0.0)
    assert valid_zero is True

    # Invalid types
    for invalid in [True, False, "2400.0", [2400.0], {"val": 2400.0}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in err

    # Scoring: non-zero gives 0.8, zero gives 0.3
    assert automator.score(2400.0) == 0.8
    assert automator.score(1800.0) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score(0) == 0.3


# ---------------------------------------------------------------------------
# Field 097: first_contentful_paint (float)
# ---------------------------------------------------------------------------


def test_field_097_standard_contract_and_provided():
    automator = Field097Automator()
    assert automator.field_id == 97
    assert automator.name == "Field 097 Automator"
    assert automator.field_name == "field_097"
    assert automator._key == "first_contentful_paint"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"first_contentful_paint": 1150.5}) == 1150.5
    assert automator.automate({"first_contentful_paint": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"first_contentful_paint": 1200}) == 1200.0

    # String float normalization
    assert automator.automate({"first_contentful_paint": "1250.4"}) == 1250.4
    assert automator.automate({"first_contentful_paint": "0.0"}) == 0.0
    assert automator.automate({"first_contentful_paint": "-200.0"}) == -200.0


def test_field_097_context_fallbacks_and_defaults():
    automator = Field097Automator()

    # Default fallback is 1300.0 when absent, None, or empty string
    assert automator.automate({}) == 1300.0
    assert automator.automate({"first_contentful_paint": None}) == 1300.0
    assert automator.automate({"first_contentful_paint": ""}) == 1300.0
    assert automator.automate({"first_contentful_paint": "invalid"}) == 0.0


def test_field_097_validation_and_scoring():
    automator = Field097Automator()

    # Valid float / int
    valid_f, err = automator.validate(1300.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(1000)
    assert valid_i is True
    assert err == ""

    valid_zero, err = automator.validate(0.0)
    assert valid_zero is True

    # Invalid types
    for invalid in [True, False, "1300.0", [1300.0], {"val": 1300.0}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in err

    # Scoring: non-zero gives 0.8, zero gives 0.3
    assert automator.score(1300.0) == 0.8
    assert automator.score(950.0) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score(0) == 0.3


# ---------------------------------------------------------------------------
# Field 098: largest_contentful_paint (float)
# ---------------------------------------------------------------------------


def test_field_098_standard_contract_and_provided():
    automator = Field098Automator()
    assert automator.field_id == 98
    assert automator.name == "Field 098 Automator"
    assert automator.field_name == "field_098"
    assert automator._key == "largest_contentful_paint"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"largest_contentful_paint": 2100.5}) == 2100.5
    assert automator.automate({"largest_contentful_paint": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"largest_contentful_paint": 2200}) == 2200.0

    # String float normalization
    assert automator.automate({"largest_contentful_paint": "2350.6"}) == 2350.6
    assert automator.automate({"largest_contentful_paint": "0.0"}) == 0.0
    assert automator.automate({"largest_contentful_paint": "-300.0"}) == -300.0


def test_field_098_context_fallbacks_and_defaults():
    automator = Field098Automator()

    # Default fallback is 2400.0 when absent, None, or empty string
    assert automator.automate({}) == 2400.0
    assert automator.automate({"largest_contentful_paint": None}) == 2400.0
    assert automator.automate({"largest_contentful_paint": ""}) == 2400.0
    assert automator.automate({"largest_contentful_paint": "invalid"}) == 0.0


def test_field_098_validation_and_scoring():
    automator = Field098Automator()

    # Valid float / int
    valid_f, err = automator.validate(2400.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(1900)
    assert valid_i is True
    assert err == ""

    valid_zero, err = automator.validate(0.0)
    assert valid_zero is True

    # Invalid types
    for invalid in [True, False, "2400.0", [2400.0], {"val": 2400.0}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in err

    # Scoring: non-zero gives 0.8, zero gives 0.3
    assert automator.score(2400.0) == 0.8
    assert automator.score(2000.0) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score(0) == 0.3


# ---------------------------------------------------------------------------
# Field 099: cumulative_layout_shift (float)
# ---------------------------------------------------------------------------


def test_field_099_standard_contract_and_provided():
    automator = Field099Automator()
    assert automator.field_id == 99
    assert automator.name == "Field 099 Automator"
    assert automator.field_name == "field_099"
    assert automator._key == "cumulative_layout_shift"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"cumulative_layout_shift": 0.05}) == 0.05
    assert automator.automate({"cumulative_layout_shift": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"cumulative_layout_shift": 1}) == 1.0

    # String float normalization
    assert automator.automate({"cumulative_layout_shift": "0.04"}) == 0.04
    assert automator.automate({"cumulative_layout_shift": "0.0"}) == 0.0
    assert automator.automate({"cumulative_layout_shift": "-0.02"}) == -0.02


def test_field_099_context_fallbacks_and_defaults():
    automator = Field099Automator()

    # Default fallback is 0.08 when absent, None, or empty string
    assert automator.automate({}) == 0.08
    assert automator.automate({"cumulative_layout_shift": None}) == 0.08
    assert automator.automate({"cumulative_layout_shift": ""}) == 0.08
    assert automator.automate({"cumulative_layout_shift": "invalid"}) == 0.0


def test_field_099_validation_and_scoring():
    automator = Field099Automator()

    # Valid float / int
    valid_f, err = automator.validate(0.08)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(0)
    assert valid_i is True
    assert err == ""

    valid_zero, err = automator.validate(0.0)
    assert valid_zero is True

    # Invalid types
    for invalid in [True, False, "0.08", [0.08], {"val": 0.08}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in err

    # Scoring: non-zero gives 0.8, zero gives 0.3
    assert automator.score(0.08) == 0.8
    assert automator.score(0.02) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score(0) == 0.3


# ---------------------------------------------------------------------------
# Field 100: first_input_delay (float)
# ---------------------------------------------------------------------------


def test_field_100_standard_contract_and_provided():
    automator = Field100Automator()
    assert automator.field_id == 100
    assert automator.name == "Field 100 Automator"
    assert automator.field_name == "field_100"
    assert automator._key == "first_input_delay"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"first_input_delay": 15.5}) == 15.5
    assert automator.automate({"first_input_delay": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"first_input_delay": 20}) == 20.0

    # String float normalization
    assert automator.automate({"first_input_delay": "12.5"}) == 12.5
    assert automator.automate({"first_input_delay": "0.0"}) == 0.0
    assert automator.automate({"first_input_delay": "-5.0"}) == -5.0


def test_field_100_context_fallbacks_and_defaults():
    automator = Field100Automator()

    # Default fallback is 18.0 when absent, None, or empty string
    assert automator.automate({}) == 18.0
    assert automator.automate({"first_input_delay": None}) == 18.0
    assert automator.automate({"first_input_delay": ""}) == 18.0
    assert automator.automate({"first_input_delay": "invalid"}) == 0.0


def test_field_100_validation_and_scoring():
    automator = Field100Automator()

    # Valid float / int
    valid_f, err = automator.validate(18.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(25)
    assert valid_i is True
    assert err == ""

    valid_zero, err = automator.validate(0.0)
    assert valid_zero is True

    # Invalid types
    for invalid in [True, False, "18.0", [18.0], {"val": 18.0}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in err

    # Scoring: non-zero gives 0.8, zero gives 0.3
    assert automator.score(18.0) == 0.8
    assert automator.score(22.0) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score(0) == 0.3
