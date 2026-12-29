"""
Comprehensive unit and edge-case tests for Field Automators 066 through 070.
"""

import pytest

from src.automation.field_automators.field_066_automator import Field066Automator
from src.automation.field_automators.field_067_automator import Field067Automator
from src.automation.field_automators.field_068_automator import Field068Automator
from src.automation.field_automators.field_069_automator import Field069Automator
from src.automation.field_automators.field_070_automator import Field070Automator


# --- Field 066: bounce_rate (float) ---

def test_field_066_standard_contract_and_provided():
    automator = Field066Automator()
    assert automator.field_id == 66
    assert automator.name == "Field 066 Automator"
    assert automator.field_name == "field_066"

    # Direct float and int
    assert automator.automate({"bounce_rate": 42.5}) == 42.5
    assert automator.automate({"bounce_rate": 50}) == 50.0

    # String float normalization
    assert automator.automate({"bounce_rate": "35.8"}) == 35.8
    assert automator.automate({"bounce_rate": " 48.2 "}) == 48.2


def test_field_066_context_fallbacks_and_defaults():
    automator = Field066Automator()

    # Default fallback is 45.0 when absent
    assert automator.automate({}) == 45.0
    # Safe float fallback is 0.0 when invalid string provided
    assert automator.automate({"bounce_rate": "invalid_value"}) == 0.0


def test_field_066_validation_and_scoring():
    automator = Field066Automator()

    # Valid float / int
    valid_f, err = automator.validate(45.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(40)
    assert valid_i is True
    assert err == ""

    # Invalid types
    invalid_str, err = automator.validate("45.0")
    assert invalid_str is False
    assert "Expected float" in err

    invalid_bool, err = automator.validate(True)
    assert invalid_bool is False
    assert "Expected float" in err

    invalid_list, err = automator.validate([45.0])
    assert invalid_list is False
    assert "Expected float" in err

    # Scoring: num != 0 -> 0.8, num == 0 -> 0.3
    assert automator.score(45.0) == 0.8
    assert automator.score(-5.0) == 0.8
    assert automator.score(0.0) == 0.3


# --- Field 067: time_on_page (float) ---

def test_field_067_standard_contract_and_provided():
    automator = Field067Automator()
    assert automator.field_id == 67
    assert automator.name == "Field 067 Automator"
    assert automator.field_name == "field_067"

    # Direct float and int
    assert automator.automate({"time_on_page": 210.5}) == 210.5
    assert automator.automate({"time_on_page": 120}) == 120.0

    # String float normalization
    assert automator.automate({"time_on_page": "195.4"}) == 195.4


def test_field_067_context_fallbacks_and_defaults():
    automator = Field067Automator()

    # Default fallback is 180.0 when absent
    assert automator.automate({}) == 180.0
    # Safe float fallback is 0.0 when unparseable
    assert automator.automate({"time_on_page": "not_a_number"}) == 0.0


def test_field_067_validation_and_scoring():
    automator = Field067Automator()

    # Valid float / int
    valid_f, err = automator.validate(180.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(150)
    assert valid_i is True
    assert err == ""

    # Invalid types
    invalid_str, err = automator.validate("180.0")
    assert invalid_str is False
    assert "Expected float" in err

    invalid_dict, err = automator.validate({"time": 180.0})
    assert invalid_dict is False
    assert "Expected float" in err

    # Scoring: num != 0 -> 0.8, num == 0 -> 0.3
    assert automator.score(180.0) == 0.8
    assert automator.score(0.0) == 0.3


# --- Field 068: pages_per_session (float) ---

def test_field_068_standard_contract_and_provided():
    automator = Field068Automator()
    assert automator.field_id == 68
    assert automator.name == "Field 068 Automator"
    assert automator.field_name == "field_068"

    # Direct float and int
    assert automator.automate({"pages_per_session": 3.4}) == 3.4
    assert automator.automate({"pages_per_session": 4}) == 4.0

    # String float normalization
    assert automator.automate({"pages_per_session": "2.8"}) == 2.8


def test_field_068_context_fallbacks_and_defaults():
    automator = Field068Automator()

    # Default fallback is 2.3 when absent
    assert automator.automate({}) == 2.3
    # Safe float fallback is 0.0 when unparseable
    assert automator.automate({"pages_per_session": "not_number"}) == 0.0


def test_field_068_validation_and_scoring():
    automator = Field068Automator()

    # Valid float / int
    valid_f, err = automator.validate(2.3)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(3)
    assert valid_i is True
    assert err == ""

    # Invalid types
    invalid_str, err = automator.validate("2.3")
    assert invalid_str is False
    assert "Expected float" in err

    invalid_list, err = automator.validate([2.3])
    assert invalid_list is False
    assert "Expected float" in err

    # Scoring: num != 0 -> 0.8, num == 0 -> 0.3
    assert automator.score(2.3) == 0.8
    assert automator.score(0.0) == 0.3


# --- Field 069: conversion_rate (float) ---

def test_field_069_standard_contract_and_provided():
    automator = Field069Automator()
    assert automator.field_id == 69
    assert automator.name == "Field 069 Automator"
    assert automator.field_name == "field_069"

    # Direct float and int
    assert automator.automate({"conversion_rate": 4.2}) == 4.2
    assert automator.automate({"conversion_rate": 5}) == 5.0

    # String float normalization
    assert automator.automate({"conversion_rate": "3.1"}) == 3.1


def test_field_069_context_fallbacks_and_defaults():
    automator = Field069Automator()

    # Default fallback is 2.5 when absent or None/empty
    assert automator.automate({}) == 2.5
    assert automator.automate({"conversion_rate": None}) == 2.5
    assert automator.automate({"conversion_rate": ""}) == 2.5
    assert automator.automate({"conversion_rate": "invalid"}) == 0.0


def test_field_069_validation_and_scoring():
    automator = Field069Automator()

    # Valid float / int
    valid_f, err = automator.validate(2.5)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(2)
    assert valid_i is True
    assert err == ""

    # Invalid types
    invalid_str, err = automator.validate("2.5")
    assert invalid_str is False
    assert "Expected float" in err

    invalid_bool, err = automator.validate(False)
    assert invalid_bool is False
    assert "Expected float" in err

    # Scoring: num != 0 -> 0.8, num == 0 -> 0.3
    assert automator.score(2.5) == 0.8
    assert automator.score(0.0) == 0.3


# --- Field 070: exit_rate (float) ---

def test_field_070_standard_contract_and_provided():
    automator = Field070Automator()
    assert automator.field_id == 70
    assert automator.name == "Field 070 Automator"
    assert automator.field_name == "field_070"

    # Direct float and int
    assert automator.automate({"exit_rate": 32.1}) == 32.1
    assert automator.automate({"exit_rate": 40}) == 40.0

    # String float normalization
    assert automator.automate({"exit_rate": "36.4"}) == 36.4


def test_field_070_context_fallbacks_and_defaults():
    automator = Field070Automator()

    # Default fallback is 38.0 when absent
    assert automator.automate({}) == 38.0
    # Safe float fallback is 0.0 when unparseable
    assert automator.automate({"exit_rate": "bad_value"}) == 0.0


def test_field_070_validation_and_scoring():
    automator = Field070Automator()

    # Valid float / int
    valid_f, err = automator.validate(38.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(35)
    assert valid_i is True
    assert err == ""

    # Invalid types
    invalid_str, err = automator.validate("38.0")
    assert invalid_str is False
    assert "Expected float" in err

    invalid_dict, err = automator.validate({"rate": 38.0})
    assert invalid_dict is False
    assert "Expected float" in err

    # Scoring: num != 0 -> 0.8, num == 0 -> 0.3
    assert automator.score(38.0) == 0.8
    assert automator.score(0.0) == 0.3
