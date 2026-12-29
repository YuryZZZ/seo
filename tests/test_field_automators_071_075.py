"""
Comprehensive unit and edge-case tests for Field Automators 071 through 075.
"""

import pytest

from src.automation.field_automators.field_071_automator import Field071Automator
from src.automation.field_automators.field_072_automator import Field072Automator
from src.automation.field_automators.field_073_automator import Field073Automator
from src.automation.field_automators.field_074_automator import Field074Automator
from src.automation.field_automators.field_075_automator import Field075Automator


# --- Field 071: scroll_depth (float) ---

def test_field_071_standard_contract_and_provided():
    automator = Field071Automator()
    assert automator.field_id == 71
    assert automator.name == "Field 071 Automator"
    assert automator.field_name == "field_071"

    # Direct float
    assert automator.automate({"scroll_depth": 72.5}) == 72.5
    assert automator.automate({"scroll_depth": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"scroll_depth": 80}) == 80.0

    # String float normalization
    assert automator.automate({"scroll_depth": "68.2"}) == 68.2
    assert automator.automate({"scroll_depth": "0.0"}) == 0.0
    assert automator.automate({"scroll_depth": "-15.0"}) == -15.0


def test_field_071_context_fallbacks_and_defaults():
    automator = Field071Automator()

    # Default fallback: 65.0
    assert automator.automate({}) == 65.0
    assert automator.automate({"scroll_depth": ""}) == 65.0
    assert automator.automate({"scroll_depth": None}) == 65.0


def test_field_071_validation_and_scoring():
    automator = Field071Automator()

    # Valid float / int
    valid_float, err = automator.validate(65.0)
    assert valid_float is True
    assert err == ""

    valid_int, err = automator.validate(70)
    assert valid_int is True
    assert err == ""

    valid_zero, err = automator.validate(0.0)
    assert valid_zero is True
    assert err == ""

    # Invalid types (reject bools, strings, lists, dicts)
    invalid_bool, err = automator.validate(True)
    assert invalid_bool is False
    assert "Expected float" in err

    invalid_bool_f, err = automator.validate(False)
    assert invalid_bool_f is False
    assert "Expected float" in err

    invalid_str, err = automator.validate("65.0")
    assert invalid_str is False
    assert "Expected float" in err

    invalid_list, err = automator.validate([65.0])
    assert invalid_list is False
    assert "Expected float" in err

    invalid_dict, err = automator.validate({"depth": 65.0})
    assert invalid_dict is False
    assert "Expected float" in err

    # Scoring: non-zero -> 0.8, zero -> 0.3
    assert automator.score(65.0) == 0.8
    assert automator.score(1.5) == 0.8
    assert automator.score(-10.0) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score(0) == 0.3


# --- Field 072: click_through_rate (float) ---

def test_field_072_standard_contract_and_provided():
    automator = Field072Automator()
    assert automator.field_id == 72
    assert automator.name == "Field 072 Automator"
    assert automator.field_name == "field_072"

    # Direct float
    assert automator.automate({"click_through_rate": 4.5}) == 4.5
    assert automator.automate({"click_through_rate": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"click_through_rate": 5}) == 5.0

    # String float normalization
    assert automator.automate({"click_through_rate": "3.2"}) == 3.2
    assert automator.automate({"click_through_rate": "0.0"}) == 0.0


def test_field_072_context_fallbacks_and_defaults():
    automator = Field072Automator()

    # Default fallback: 3.8
    assert automator.automate({}) == 3.8
    assert automator.automate({"click_through_rate": ""}) == 3.8
    assert automator.automate({"click_through_rate": None}) == 3.8


def test_field_072_validation_and_scoring():
    automator = Field072Automator()

    # Valid float / int
    valid_float, err = automator.validate(3.8)
    assert valid_float is True
    assert err == ""

    valid_int, err = automator.validate(4)
    assert valid_int is True
    assert err == ""

    # Invalid types
    invalid_bool, err = automator.validate(True)
    assert invalid_bool is False
    assert "Expected float" in err

    invalid_str, err = automator.validate("3.8")
    assert invalid_str is False
    assert "Expected float" in err

    invalid_list, err = automator.validate([3.8])
    assert invalid_list is False
    assert "Expected float" in err

    # Scoring: non-zero -> 0.8, zero -> 0.3
    assert automator.score(3.8) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score(0) == 0.3


# --- Field 073: mobile_traffic_percentage (float) ---

def test_field_073_standard_contract_and_provided():
    automator = Field073Automator()
    assert automator.field_id == 73
    assert automator.name == "Field 073 Automator"
    assert automator.field_name == "field_073"

    # Direct float
    assert automator.automate({"mobile_traffic_percentage": 75.5}) == 75.5
    assert automator.automate({"mobile_traffic_percentage": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"mobile_traffic_percentage": 60}) == 60.0

    # String float normalization
    assert automator.automate({"mobile_traffic_percentage": "64.8"}) == 64.8
    assert automator.automate({"mobile_traffic_percentage": "0.0"}) == 0.0


def test_field_073_context_fallbacks_and_defaults():
    automator = Field073Automator()

    # Default fallback: 62.0
    assert automator.automate({}) == 62.0
    assert automator.automate({"mobile_traffic_percentage": ""}) == 62.0
    assert automator.automate({"mobile_traffic_percentage": None}) == 62.0


def test_field_073_validation_and_scoring():
    automator = Field073Automator()

    # Valid float / int
    valid_float, err = automator.validate(62.0)
    assert valid_float is True
    assert err == ""

    valid_int, err = automator.validate(65)
    assert valid_int is True
    assert err == ""

    # Invalid types
    invalid_bool, err = automator.validate(False)
    assert invalid_bool is False
    assert "Expected float" in err

    invalid_str, err = automator.validate("62.0")
    assert invalid_str is False
    assert "Expected float" in err

    invalid_dict, err = automator.validate({"mobile": 62.0})
    assert invalid_dict is False
    assert "Expected float" in err

    # Scoring: non-zero -> 0.8, zero -> 0.3
    assert automator.score(62.0) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score(0) == 0.3


# --- Field 074: returning_visitors (float) ---

def test_field_074_standard_contract_and_provided():
    automator = Field074Automator()
    assert automator.field_id == 74
    assert automator.name == "Field 074 Automator"
    assert automator.field_name == "field_074"

    # Direct float
    assert automator.automate({"returning_visitors": 32.5}) == 32.5
    assert automator.automate({"returning_visitors": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"returning_visitors": 30}) == 30.0

    # String float normalization
    assert automator.automate({"returning_visitors": "29.1"}) == 29.1
    assert automator.automate({"returning_visitors": "0.0"}) == 0.0


def test_field_074_context_fallbacks_and_defaults():
    automator = Field074Automator()

    # Default fallback: 28.0
    assert automator.automate({}) == 28.0
    assert automator.automate({"returning_visitors": ""}) == 28.0
    assert automator.automate({"returning_visitors": None}) == 28.0


def test_field_074_validation_and_scoring():
    automator = Field074Automator()

    # Valid float / int
    valid_float, err = automator.validate(28.0)
    assert valid_float is True
    assert err == ""

    valid_int, err = automator.validate(25)
    assert valid_int is True
    assert err == ""

    # Invalid types
    invalid_bool, err = automator.validate(True)
    assert invalid_bool is False
    assert "Expected float" in err

    invalid_str, err = automator.validate("28.0")
    assert invalid_str is False
    assert "Expected float" in err

    invalid_list, err = automator.validate([28.0])
    assert invalid_list is False
    assert "Expected float" in err

    # Scoring: non-zero -> 0.8, zero -> 0.3
    assert automator.score(28.0) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score(0) == 0.3


# --- Field 075: engagement_rate (float) ---

def test_field_075_standard_contract_and_provided():
    automator = Field075Automator()
    assert automator.field_id == 75
    assert automator.name == "Field 075 Automator"
    assert automator.field_name == "field_075"

    # Direct float
    assert automator.automate({"engagement_rate": 64.2}) == 64.2
    assert automator.automate({"engagement_rate": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"engagement_rate": 60}) == 60.0

    # String float normalization
    assert automator.automate({"engagement_rate": "59.5"}) == 59.5
    assert automator.automate({"engagement_rate": "0.0"}) == 0.0


def test_field_075_context_fallbacks_and_defaults():
    automator = Field075Automator()

    # Default fallback: 58.0
    assert automator.automate({}) == 58.0
    assert automator.automate({"engagement_rate": ""}) == 58.0
    assert automator.automate({"engagement_rate": None}) == 58.0


def test_field_075_validation_and_scoring():
    automator = Field075Automator()

    # Valid float / int
    valid_float, err = automator.validate(58.0)
    assert valid_float is True
    assert err == ""

    valid_int, err = automator.validate(55)
    assert valid_int is True
    assert err == ""

    # Invalid types
    invalid_bool, err = automator.validate(False)
    assert invalid_bool is False
    assert "Expected float" in err

    invalid_str, err = automator.validate("58.0")
    assert invalid_str is False
    assert "Expected float" in err

    invalid_dict, err = automator.validate({"rate": 58.0})
    assert invalid_dict is False
    assert "Expected float" in err

    # Scoring: non-zero -> 0.8, zero -> 0.3
    assert automator.score(58.0) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score(0) == 0.3
