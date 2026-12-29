"""
Comprehensive unit and edge-case tests for Field Automators 061 through 065.
"""

import pytest

from src.automation.field_automators.field_061_automator import Field061Automator
from src.automation.field_automators.field_062_automator import Field062Automator
from src.automation.field_automators.field_063_automator import Field063Automator
from src.automation.field_automators.field_064_automator import Field064Automator
from src.automation.field_automators.field_065_automator import Field065Automator


# --- Field 061: site_links (bool) ---

def test_field_061_standard_contract_and_provided():
    automator = Field061Automator()
    assert automator.field_id == 61
    assert automator.name == "Field 061 Automator"
    assert automator.field_name == "field_061"

    # Direct boolean
    assert automator.automate({"site_links": True}) is True
    assert automator.automate({"site_links": False}) is False

    # String boolean normalization
    assert automator.automate({"site_links": "true"}) is True
    assert automator.automate({"site_links": "yes"}) is True
    assert automator.automate({"site_links": "1"}) is True
    assert automator.automate({"site_links": "false"}) is False
    assert automator.automate({"site_links": "0"}) is False


def test_field_061_context_fallbacks_and_defaults():
    automator = Field061Automator()

    # Default fallback
    assert automator.automate({}) is False
    assert automator.automate({"site_links": ""}) is False


def test_field_061_validation_and_scoring():
    automator = Field061Automator()

    # Valid bool
    valid_t, err = automator.validate(True)
    assert valid_t is True
    assert err == ""

    valid_f, err = automator.validate(False)
    assert valid_f is True
    assert err == ""

    # Invalid non-bools
    invalid_str, err = automator.validate("true")
    assert invalid_str is False
    assert "Expected bool" in err

    invalid_int, err = automator.validate(1)
    assert invalid_int is False
    assert "Expected bool" in err

    # Scoring: True -> 1.0, False -> 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# --- Field 062: reviews_snippet (bool) ---

def test_field_062_standard_contract_and_provided():
    automator = Field062Automator()
    assert automator.field_id == 62
    assert automator.name == "Field 062 Automator"
    assert automator.field_name == "field_062"

    # Direct boolean
    assert automator.automate({"reviews_snippet": True}) is True
    assert automator.automate({"reviews_snippet": False}) is False

    # String boolean normalization
    assert automator.automate({"reviews_snippet": "true"}) is True
    assert automator.automate({"reviews_snippet": "yes"}) is True
    assert automator.automate({"reviews_snippet": "1"}) is True
    assert automator.automate({"reviews_snippet": "false"}) is False
    assert automator.automate({"reviews_snippet": "0"}) is False


def test_field_062_context_fallbacks_and_defaults():
    automator = Field062Automator()

    # Default fallback
    assert automator.automate({}) is False
    assert automator.automate({"reviews_snippet": ""}) is False


def test_field_062_validation_and_scoring():
    automator = Field062Automator()

    # Valid bool
    valid_t, err = automator.validate(True)
    assert valid_t is True
    assert err == ""

    valid_f, err = automator.validate(False)
    assert valid_f is True
    assert err == ""

    # Invalid non-bools
    invalid_str, err = automator.validate("true")
    assert invalid_str is False
    assert "Expected bool" in err

    invalid_list, err = automator.validate([True])
    assert invalid_list is False
    assert "Expected bool" in err

    # Scoring: True -> 1.0, False -> 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# --- Field 063: shopping_results (bool) ---

def test_field_063_standard_contract_and_provided():
    automator = Field063Automator()
    assert automator.field_id == 63
    assert automator.name == "Field 063 Automator"
    assert automator.field_name == "field_063"

    # Direct boolean
    assert automator.automate({"shopping_results": True}) is True
    assert automator.automate({"shopping_results": False}) is False

    # String boolean normalization
    assert automator.automate({"shopping_results": "true"}) is True
    assert automator.automate({"shopping_results": "yes"}) is True
    assert automator.automate({"shopping_results": "1"}) is True
    assert automator.automate({"shopping_results": "false"}) is False
    assert automator.automate({"shopping_results": "0"}) is False


def test_field_063_context_fallbacks_and_defaults():
    automator = Field063Automator()

    # Default fallback
    assert automator.automate({}) is False
    assert automator.automate({"shopping_results": ""}) is False


def test_field_063_validation_and_scoring():
    automator = Field063Automator()

    # Valid bool
    valid_t, err = automator.validate(True)
    assert valid_t is True
    assert err == ""

    valid_f, err = automator.validate(False)
    assert valid_f is True
    assert err == ""

    # Invalid non-bools
    invalid_dict, err = automator.validate({"shopping": True})
    assert invalid_dict is False
    assert "Expected bool" in err

    invalid_int, err = automator.validate(0)
    assert invalid_int is False
    assert "Expected bool" in err

    # Scoring: True -> 1.0, False -> 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# --- Field 064: top_stories (bool) ---

def test_field_064_standard_contract_and_provided():
    automator = Field064Automator()
    assert automator.field_id == 64
    assert automator.name == "Field 064 Automator"
    assert automator.field_name == "field_064"

    # Direct boolean
    assert automator.automate({"top_stories": True}) is True
    assert automator.automate({"top_stories": False}) is False

    # String boolean normalization
    assert automator.automate({"top_stories": "true"}) is True
    assert automator.automate({"top_stories": "yes"}) is True
    assert automator.automate({"top_stories": "1"}) is True
    assert automator.automate({"top_stories": "false"}) is False
    assert automator.automate({"top_stories": "0"}) is False


def test_field_064_context_fallbacks_and_defaults():
    automator = Field064Automator()

    # Default fallback
    assert automator.automate({}) is False
    assert automator.automate({"top_stories": ""}) is False


def test_field_064_validation_and_scoring():
    automator = Field064Automator()

    # Valid bool
    valid_t, err = automator.validate(True)
    assert valid_t is True
    assert err == ""

    valid_f, err = automator.validate(False)
    assert valid_f is True
    assert err == ""

    # Invalid non-bools
    invalid_str, err = automator.validate("false")
    assert invalid_str is False
    assert "Expected bool" in err

    invalid_int, err = automator.validate(1)
    assert invalid_int is False
    assert "Expected bool" in err

    # Scoring: True -> 1.0, False -> 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# --- Field 065: local_pack (bool) ---

def test_field_065_standard_contract_and_provided():
    automator = Field065Automator()
    assert automator.field_id == 65
    assert automator.name == "Field 065 Automator"
    assert automator.field_name == "field_065"

    # Direct boolean
    assert automator.automate({"local_pack": True}) is True
    assert automator.automate({"local_pack": False}) is False

    # String boolean normalization
    assert automator.automate({"local_pack": "true"}) is True
    assert automator.automate({"local_pack": "yes"}) is True
    assert automator.automate({"local_pack": "1"}) is True
    assert automator.automate({"local_pack": "false"}) is False
    assert automator.automate({"local_pack": "0"}) is False


def test_field_065_context_fallbacks_and_defaults():
    automator = Field065Automator()

    # Default fallback
    assert automator.automate({}) is False
    assert automator.automate({"local_pack": ""}) is False


def test_field_065_validation_and_scoring():
    automator = Field065Automator()

    # Valid bool
    valid_t, err = automator.validate(True)
    assert valid_t is True
    assert err == ""

    valid_f, err = automator.validate(False)
    assert valid_f is True
    assert err == ""

    # Invalid non-bools
    invalid_str, err = automator.validate("false")
    assert invalid_str is False
    assert "Expected bool" in err

    invalid_int, err = automator.validate(0)
    assert invalid_int is False
    assert "Expected bool" in err

    # Scoring: True -> 1.0, False -> 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4
