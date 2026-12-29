"""
Tests for Field Automators 101 through 105.
Validates standard automator contract, normalization, fallbacks, dynamic derivations, validation, and scoring.
"""

import pytest

from src.automation.field_automators.field_101_automator import Field101Automator
from src.automation.field_automators.field_102_automator import Field102Automator
from src.automation.field_automators.field_103_automator import Field103Automator
from src.automation.field_automators.field_104_automator import Field104Automator
from src.automation.field_automators.field_105_automator import Field105Automator


# ---------------------------------------------------------------------------
# Field 101: time_to_interactive (float)
# ---------------------------------------------------------------------------


def test_field_101_standard_contract_and_provided():
    automator = Field101Automator()
    assert automator.field_id == 101
    assert automator.name == "Field 101 Automator"
    assert automator.field_name == "field_101"
    assert automator._key == "time_to_interactive"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"time_to_interactive": 2450.0}) == 2450.0
    assert automator.automate({"time_to_interactive": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"time_to_interactive": 2500}) == 2500.0

    # String float normalization
    assert automator.automate({"time_to_interactive": "2800.5"}) == 2800.5
    assert automator.automate({"time_to_interactive": "0.0"}) == 0.0
    assert automator.automate({"time_to_interactive": "-10.0"}) == -10.0


def test_field_101_context_fallbacks_and_defaults():
    automator = Field101Automator()

    # Default fallback is 2600.0 when absent, None, or empty string
    assert automator.automate({}) == 2600.0
    assert automator.automate({"time_to_interactive": None}) == 2600.0
    assert automator.automate({"time_to_interactive": ""}) == 2600.0
    assert automator.automate({"time_to_interactive": "invalid"}) == 0.0


def test_field_101_validation_and_scoring():
    automator = Field101Automator()

    # Valid float and int
    assert automator.validate(2600.0) == (True, "")
    assert automator.validate(2600) == (True, "")

    # Invalid types
    for invalid in ["2600.0", True, False, [2600.0], {"tti": 2600.0}, None]:
        valid, msg = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in msg

    # Scoring
    assert automator.score(2600.0) == 0.8
    assert automator.score(0.0) == 0.3


# ---------------------------------------------------------------------------
# Field 102: server_response_time (float)
# ---------------------------------------------------------------------------


def test_field_102_standard_contract_and_provided():
    automator = Field102Automator()
    assert automator.field_id == 102
    assert automator.name == "Field 102 Automator"
    assert automator.field_name == "field_102"
    assert automator._key == "server_response_time"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"server_response_time": 350.0}) == 350.0
    assert automator.automate({"server_response_time": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"server_response_time": 300}) == 300.0

    # String float normalization
    assert automator.automate({"server_response_time": "410.5"}) == 410.5


def test_field_102_context_fallbacks_and_defaults():
    automator = Field102Automator()

    # Default fallback is 420.0 when absent, None, or empty string
    assert automator.automate({}) == 420.0
    assert automator.automate({"server_response_time": None}) == 420.0
    assert automator.automate({"server_response_time": ""}) == 420.0
    assert automator.automate({"server_response_time": "invalid"}) == 0.0


def test_field_102_validation_and_scoring():
    automator = Field102Automator()

    # Valid float and int
    assert automator.validate(420.0) == (True, "")
    assert automator.validate(400) == (True, "")

    # Invalid types
    for invalid in ["420.0", True, False, [420.0], {"srt": 420.0}, None]:
        valid, msg = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in msg

    # Scoring
    assert automator.score(420.0) == 0.8
    assert automator.score(0.0) == 0.3


# ---------------------------------------------------------------------------
# Field 103: core_web_vitals_score (float)
# ---------------------------------------------------------------------------


def test_field_103_standard_contract_and_provided():
    automator = Field103Automator()
    assert automator.field_id == 103
    assert automator.name == "Field 103 Automator"
    assert automator.field_name == "field_103"
    assert automator._key == "core_web_vitals_score"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"core_web_vitals_score": 88.0}) == 88.0
    assert automator.automate({"core_web_vitals_score": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"core_web_vitals_score": 90}) == 90.0

    # String float normalization
    assert automator.automate({"core_web_vitals_score": "82.5"}) == 82.5


def test_field_103_context_fallbacks_and_defaults():
    automator = Field103Automator()

    # Default fallback is 79.0 when absent, None, or empty string
    assert automator.automate({}) == 79.0
    assert automator.automate({"core_web_vitals_score": None}) == 79.0
    assert automator.automate({"core_web_vitals_score": ""}) == 79.0
    assert automator.automate({"core_web_vitals_score": "invalid"}) == 0.0


def test_field_103_validation_and_scoring():
    automator = Field103Automator()

    # Valid float and int
    assert automator.validate(79.0) == (True, "")
    assert automator.validate(80) == (True, "")

    # Invalid types
    for invalid in ["79.0", True, False, [79.0], {"cwv": 79.0}, None]:
        valid, msg = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in msg

    # Scoring
    assert automator.score(79.0) == 0.8
    assert automator.score(0.0) == 0.3


# ---------------------------------------------------------------------------
# Field 104: ga4_metrics (object)
# ---------------------------------------------------------------------------


def test_field_104_standard_contract_and_provided():
    automator = Field104Automator()
    assert automator.field_id == 104
    assert automator.name == "Field 104 Automator"
    assert automator.field_name == "field_104"
    assert automator._key == "ga4_metrics"
    assert automator._kind == "object"

    # Direct dict
    provided_dict = {"available": True, "sessions": 1200}
    assert automator.automate({"ga4_metrics": provided_dict}) == provided_dict

    # Non-dict wrapped into dict
    assert automator.automate({"ga4_metrics": "custom"}) == {"value": "custom"}


def test_field_104_dynamic_derivations_and_fallbacks():
    automator = Field104Automator()

    # Empty context defaults to available=False, sessions=0
    assert automator.automate({}) == {"available": False, "sessions": 0}
    assert automator.automate({"ga4_metrics": None}) == {"available": False, "sessions": 0}
    assert automator.automate({"ga4_metrics": ""}) == {"available": False, "sessions": 0}

    # Dynamic derivation from ga4_connected and ga4_sessions
    assert automator.automate({"ga4_connected": True, "ga4_sessions": 3500}) == {
        "available": True,
        "sessions": 3500,
    }
    assert automator.automate({"ga4_connected": False, "ga4_sessions": "420"}) == {
        "available": False,
        "sessions": 420,
    }


def test_field_104_validation_and_scoring():
    automator = Field104Automator()

    # Valid dict
    assert automator.validate({"available": True, "sessions": 500}) == (True, "")
    assert automator.validate({}) == (True, "")

    # Invalid types
    for invalid in ["metrics", True, False, 120, 12.5, [1, 2], None]:
        valid, msg = automator.validate(invalid)
        assert valid is False
        assert "Expected dict" in msg

    # Scoring: min(1.0, 0.3 + size * 0.2)
    assert automator.score({"available": False, "sessions": 0}) == 0.7
    assert automator.score({}) == 0.3
    assert automator.score({"a": 1, "b": 2, "c": 3, "d": 4}) == 1.0


# ---------------------------------------------------------------------------
# Field 105: search_console_data (object)
# ---------------------------------------------------------------------------


def test_field_105_standard_contract_and_provided():
    automator = Field105Automator()
    assert automator.field_id == 105
    assert automator.name == "Field 105 Automator"
    assert automator.field_name == "field_105"
    assert automator._key == "search_console_data"
    assert automator._kind == "object"

    # Direct dict
    provided_dict = {"available": True, "clicks": 450}
    assert automator.automate({"search_console_data": provided_dict}) == provided_dict

    # Non-dict wrapped into dict
    assert automator.automate({"search_console_data": "custom"}) == {"value": "custom"}


def test_field_105_dynamic_derivations_and_fallbacks():
    automator = Field105Automator()

    # Empty context defaults to available=False, clicks=0
    assert automator.automate({}) == {"available": False, "clicks": 0}
    assert automator.automate({"search_console_data": None}) == {"available": False, "clicks": 0}
    assert automator.automate({"search_console_data": ""}) == {"available": False, "clicks": 0}

    # Dynamic derivation from gsc_connected and gsc_clicks
    assert automator.automate({"gsc_connected": True, "gsc_clicks": 980}) == {
        "available": True,
        "clicks": 980,
    }
    assert automator.automate({"gsc_connected": False, "gsc_clicks": "150"}) == {
        "available": False,
        "clicks": 150,
    }


def test_field_105_validation_and_scoring():
    automator = Field105Automator()

    # Valid dict
    assert automator.validate({"available": True, "clicks": 980}) == (True, "")
    assert automator.validate({}) == (True, "")

    # Invalid types
    for invalid in ["gsc", True, False, 980, 98.0, [1, 2], None]:
        valid, msg = automator.validate(invalid)
        assert valid is False
        assert "Expected dict" in msg

    # Scoring: min(1.0, 0.3 + size * 0.2)
    assert automator.score({"available": False, "clicks": 0}) == 0.7
    assert automator.score({}) == 0.3
    assert automator.score({"a": 1, "b": 2, "c": 3, "d": 4}) == 1.0
