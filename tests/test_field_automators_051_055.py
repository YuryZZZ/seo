"""
Comprehensive unit and edge-case tests for Field Automators 051 through 055.
"""

import pytest

from src.automation.field_automators.field_051_automator import Field051Automator
from src.automation.field_automators.field_052_automator import Field052Automator
from src.automation.field_automators.field_053_automator import Field053Automator
from src.automation.field_automators.field_054_automator import Field054Automator
from src.automation.field_automators.field_055_automator import Field055Automator


# --- Field 051: gmb_listing_id (string) ---

def test_field_051_standard_contract_and_provided():
    automator = Field051Automator()
    assert automator.field_id == 51
    assert automator.name == "Field 051 Automator"
    assert automator.field_name == "field_051"

    # Direct provided string
    assert automator.automate({"gmb_listing_id": "ChIJN1t_tDeuEmsRUsoyG83frY4"}) == "ChIJN1t_tDeuEmsRUsoyG83frY4"
    assert automator.automate({"gmb_listing_id": "  GBP-987654  "}) == "GBP-987654"


def test_field_051_context_fallbacks_and_defaults():
    automator = Field051Automator()

    # Fallback to google_business_profile_id
    assert automator.automate({"google_business_profile_id": "GBP-12345"}) == "GBP-12345"

    # Default fallback when missing or empty
    assert automator.automate({}) == ""
    assert automator.automate({"gmb_listing_id": ""}) == ""


def test_field_051_validation_and_scoring():
    automator = Field051Automator()

    # Valid string
    valid, err = automator.validate("GBP-12345")
    assert valid is True
    assert err == ""

    # Invalid non-strings
    invalid_int, err = automator.validate(123456)
    assert invalid_int is False
    assert "Expected string" in err

    invalid_bool, err = automator.validate(True)
    assert invalid_bool is False
    assert "Expected string" in err

    invalid_list, err = automator.validate(["GBP-123"])
    assert invalid_list is False
    assert "Expected string" in err

    # Scoring: len >= 6 -> 1.0, len < 6 -> 0.4
    assert automator.score("GBP-12345") == 1.0
    assert automator.score("12345") == 0.4
    assert automator.score("") == 0.4


# --- Field 052: local_citations (int) ---

def test_field_052_standard_contract_and_provided():
    automator = Field052Automator()
    assert automator.field_id == 52
    assert automator.name == "Field 052 Automator"
    assert automator.field_name == "field_052"

    # Direct provided int / numeric string
    assert automator.automate({"local_citations": 25}) == 25
    assert automator.automate({"local_citations": "42"}) == 42


def test_field_052_context_fallbacks_and_defaults():
    automator = Field052Automator()

    # Fallback to list length or empty
    assert automator.automate({}) == 0
    assert automator.automate({"local_citations": ""}) == 0


def test_field_052_validation_and_scoring():
    automator = Field052Automator()

    # Valid int
    valid, err = automator.validate(15)
    assert valid is True
    assert err == ""

    valid_zero, err = automator.validate(0)
    assert valid_zero is True
    assert err == ""

    # Invalid non-ints / bools
    invalid_bool, err = automator.validate(True)
    assert invalid_bool is False
    assert "Expected int" in err

    invalid_str, err = automator.validate("15")
    assert invalid_str is False
    assert "Expected int" in err

    invalid_dict, err = automator.validate({"citations": 10})
    assert invalid_dict is False
    assert "Expected int" in err

    # Scoring: num != 0 -> 0.8, num == 0 -> 0.3
    assert automator.score(25) == 0.8
    assert automator.score(1) == 0.8
    assert automator.score(0) == 0.3


# --- Field 053: area_served (array) ---

def test_field_053_standard_contract_and_provided():
    automator = Field053Automator()
    assert automator.field_id == 53
    assert automator.name == "Field 053 Automator"
    assert automator.field_name == "field_053"

    # Direct list
    assert automator.automate({"area_served": ["Downtown", "North Suburbs", "West End"]}) == [
        "Downtown", "North Suburbs", "West End"
    ]

    # Comma-separated string normalization
    assert automator.automate({"area_served": "Downtown, North Suburbs, West End"}) == [
        "Downtown", "North Suburbs", "West End"
    ]


def test_field_053_context_fallbacks_and_defaults():
    automator = Field053Automator()

    # City and country fallback
    res = automator.automate({"city": "Chicago", "country": "United States"})
    assert res == ["Chicago", "United States"]

    # Default fallback
    res_empty = automator.automate({})
    assert res_empty == ["", "Global"]


def test_field_053_validation_and_scoring():
    automator = Field053Automator()

    # Valid list
    valid, err = automator.validate(["Austin", "Round Rock"])
    assert valid is True
    assert err == ""

    # Invalid non-lists
    invalid_str, err = automator.validate("Austin, Round Rock")
    assert invalid_str is False
    assert "Expected list" in err

    invalid_int, err = automator.validate(100)
    assert invalid_int is False
    assert "Expected list" in err

    # Scoring: length >= 3 -> 1.0, length >= 1 -> 0.6, else 0.2
    assert automator.score(["a", "b", "c"]) == 1.0
    assert automator.score(["a", "b"]) == 0.6
    assert automator.score(["a"]) == 0.6
    assert automator.score([]) == 0.2


# --- Field 054: featured_snippet (bool) ---

def test_field_054_standard_contract_and_provided():
    automator = Field054Automator()
    assert automator.field_id == 54
    assert automator.name == "Field 054 Automator"
    assert automator.field_name == "field_054"

    # Direct boolean
    assert automator.automate({"featured_snippet": True}) is True
    assert automator.automate({"featured_snippet": False}) is False

    # String boolean normalization
    assert automator.automate({"featured_snippet": "true"}) is True
    assert automator.automate({"featured_snippet": "yes"}) is True
    assert automator.automate({"featured_snippet": "1"}) is True
    assert automator.automate({"featured_snippet": "false"}) is False
    assert automator.automate({"featured_snippet": "0"}) is False


def test_field_054_context_fallbacks_and_defaults():
    automator = Field054Automator()

    # Default fallback
    assert automator.automate({}) is False
    assert automator.automate({"featured_snippet": ""}) is False


def test_field_054_validation_and_scoring():
    automator = Field054Automator()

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


# --- Field 055: people_also_ask (array) ---

def test_field_055_standard_contract_and_provided():
    automator = Field055Automator()
    assert automator.field_id == 55
    assert automator.name == "Field 055 Automator"
    assert automator.field_name == "field_055"

    # Direct list
    paa_list = ["What is SEO?", "How to optimize on-page content?", "Does speed matter for SEO?"]
    assert automator.automate({"people_also_ask": paa_list}) == paa_list

    # Comma-separated string normalization
    assert automator.automate({"people_also_ask": "What is SEO?, Why is SEO important?"}) == [
        "What is SEO?", "Why is SEO important?"
    ]


def test_field_055_context_fallbacks_and_defaults():
    automator = Field055Automator()

    # Fallback to paa_questions list in context
    assert automator.automate({"paa_questions": ["Q1?", "Q2?", "Q3?"]}) == ["Q1?", "Q2?", "Q3?"]

    # Default fallback
    assert automator.automate({}) == []
    assert automator.automate({"people_also_ask": ""}) == []


def test_field_055_validation_and_scoring():
    automator = Field055Automator()

    # Valid list
    valid, err = automator.validate(["Q1?", "Q2?"])
    assert valid is True
    assert err == ""

    # Invalid non-lists
    invalid_str, err = automator.validate("What is SEO?")
    assert invalid_str is False
    assert "Expected list" in err

    invalid_int, err = automator.validate(3)
    assert invalid_int is False
    assert "Expected list" in err

    # Scoring: length >= 3 -> 1.0, length >= 1 -> 0.6, else 0.2
    assert automator.score(["Q1?", "Q2?", "Q3?"]) == 1.0
    assert automator.score(["Q1?", "Q2?"]) == 0.6
    assert automator.score(["Q1?"]) == 0.6
    assert automator.score([]) == 0.2
