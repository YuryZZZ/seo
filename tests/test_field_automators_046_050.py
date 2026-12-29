"""
Comprehensive unit and edge-case tests for Field Automators 046 through 050.
"""

import pytest

from src.automation.field_automators.field_046_automator import Field046Automator
from src.automation.field_automators.field_047_automator import Field047Automator
from src.automation.field_automators.field_048_automator import Field048Automator
from src.automation.field_automators.field_049_automator import Field049Automator
from src.automation.field_automators.field_050_automator import Field050Automator


# --- Field 046: target_country (string) ---

def test_field_046_standard_contract_and_provided():
    automator = Field046Automator()
    assert automator.field_id == 46
    assert automator.name == "Field 046 Automator"
    assert automator.field_name == "field_046"

    # Direct provided string
    assert automator.automate({"target_country": "United States"}) == "United States"
    assert automator.automate({"target_country": "  Canada  "}) == "Canada"


def test_field_046_context_fallbacks_and_defaults():
    automator = Field046Automator()

    # country alias in context
    assert automator.automate({"country": "United Kingdom"}) == "United Kingdom"

    # Default fallback
    assert automator.automate({}) == "Global"
    assert automator.automate({"target_country": ""}) == "Global"


def test_field_046_validation_and_scoring():
    automator = Field046Automator()

    # Valid string
    valid, err = automator.validate("United States")
    assert valid is True
    assert err == ""

    valid_short, err = automator.validate("USA")
    assert valid_short is True
    assert err == ""

    # Invalid non-strings
    invalid_int, err = automator.validate(123)
    assert invalid_int is False
    assert "Expected string" in err

    invalid_bool, err = automator.validate(True)
    assert invalid_bool is False
    assert "Expected string" in err

    invalid_list, err = automator.validate(["US"])
    assert invalid_list is False
    assert "Expected string" in err

    # Scoring: length >= 6 -> 1.0, length < 6 -> 0.4
    assert automator.score("United States") == 1.0
    assert automator.score("USA") == 0.4


# --- Field 047: target_city (string) ---

def test_field_047_standard_contract_and_provided():
    automator = Field047Automator()
    assert automator.field_id == 47
    assert automator.name == "Field 047 Automator"
    assert automator.field_name == "field_047"

    # Direct provided string
    assert automator.automate({"target_city": "San Francisco"}) == "San Francisco"
    assert automator.automate({"target_city": "  New York  "}) == "New York"


def test_field_047_context_fallbacks_and_defaults():
    automator = Field047Automator()

    # city alias in context
    assert automator.automate({"city": "Los Angeles"}) == "Los Angeles"

    # Default fallback
    assert automator.automate({}) == ""
    assert automator.automate({"target_city": ""}) == ""


def test_field_047_validation_and_scoring():
    automator = Field047Automator()

    # Valid string
    valid, err = automator.validate("Austin")
    assert valid is True
    assert err == ""

    # Invalid non-strings
    invalid_num, err = automator.validate(42)
    assert invalid_num is False
    assert "Expected string" in err

    invalid_bool, err = automator.validate(False)
    assert invalid_bool is False
    assert "Expected string" in err

    # Scoring: length >= 6 -> 1.0, length < 6 -> 0.4
    assert automator.score("San Francisco") == 1.0
    assert automator.score("Miami") == 0.4
    assert automator.score("") == 0.4


# --- Field 048: target_language (string) ---

def test_field_048_standard_contract_and_provided():
    automator = Field048Automator()
    assert automator.field_id == 48
    assert automator.name == "Field 048 Automator"
    assert automator.field_name == "field_048"

    # Direct provided string
    assert automator.automate({"target_language": "English"}) == "English"
    assert automator.automate({"target_language": "  Spanish  "}) == "Spanish"


def test_field_048_context_fallbacks_and_defaults():
    automator = Field048Automator()

    # language alias in context (lowercased)
    assert automator.automate({"language": "ES"}) == "es"
    assert automator.automate({"language": "DE"}) == "de"

    # Default fallback
    assert automator.automate({}) == "en"
    assert automator.automate({"target_language": ""}) == "en"


def test_field_048_validation_and_scoring():
    automator = Field048Automator()

    # Valid string
    valid, err = automator.validate("en")
    assert valid is True
    assert err == ""

    # Invalid non-strings
    invalid_dict, err = automator.validate({"lang": "en"})
    assert invalid_dict is False
    assert "Expected string" in err

    invalid_bool, err = automator.validate(True)
    assert invalid_bool is False
    assert "Expected string" in err

    # Scoring: length >= 6 -> 1.0, length < 6 -> 0.4
    assert automator.score("English") == 1.0
    assert automator.score("en") == 0.4


# --- Field 049: geo_modifiers (array) ---

def test_field_049_standard_contract_and_provided():
    automator = Field049Automator()
    assert automator.field_id == 49
    assert automator.name == "Field 049 Automator"
    assert automator.field_name == "field_049"

    # Direct provided list
    assert automator.automate({"geo_modifiers": ["near me", "downtown", "local"]}) == ["near me", "downtown", "local"]

    # Comma-separated string normalization into list
    assert automator.automate({"geo_modifiers": "near me, in my area, city center"}) == ["near me", "in my area", "city center"]


def test_field_049_context_fallbacks_and_defaults():
    automator = Field049Automator()

    # Context with city provided
    res_city = automator.automate({"city": "Seattle"})
    assert "seattle" in res_city
    assert "near me" in res_city
    assert "local" in res_city
    assert "best" in res_city

    # Context without city
    res_empty = automator.automate({})
    assert res_empty == ["near me", "local", "best"]


def test_field_049_validation_and_scoring():
    automator = Field049Automator()

    # Valid list
    valid, err = automator.validate(["near me", "local"])
    assert valid is True
    assert err == ""

    # Invalid non-lists
    invalid_str, err = automator.validate("near me")
    assert invalid_str is False
    assert "Expected list" in err

    invalid_dict, err = automator.validate({"mod": "local"})
    assert invalid_dict is False
    assert "Expected list" in err

    # Scoring: length >= 3 -> 1.0, length >= 1 -> 0.6, else 0.2
    assert automator.score(["a", "b", "c"]) == 1.0
    assert automator.score(["a", "b"]) == 0.6
    assert automator.score(["a"]) == 0.6
    assert automator.score([]) == 0.2


# --- Field 050: local_keywords (array) ---

def test_field_050_standard_contract_and_provided():
    automator = Field050Automator()
    assert automator.field_id == 50
    assert automator.name == "Field 050 Automator"
    assert automator.field_name == "field_050"

    # Direct provided list
    assert automator.automate({"local_keywords": ["dentist miami", "emergency dentist"]}) == ["dentist miami", "emergency dentist"]

    # Comma-separated string normalization into list
    assert automator.automate({"local_keywords": "plumber near me, best plumber, emergency plumber"}) == [
        "plumber near me", "best plumber", "emergency plumber"
    ]


def test_field_050_context_fallbacks_and_defaults():
    automator = Field050Automator()

    # Context with focus keyword and city
    res = automator.automate({"focus_keyword": "dentist", "city": "Dallas"})
    assert "dentist services" in res
    assert "dentist agency" in res
    assert "dentist dallas" in res

    # Context with defaults
    res_default = automator.automate({})
    assert "seo services" in res_default
    assert "seo agency" in res_default
    assert "seo" in res_default


def test_field_050_validation_and_scoring():
    automator = Field050Automator()

    # Valid list
    valid, err = automator.validate(["k1", "k2", "k3"])
    assert valid is True
    assert err == ""

    # Invalid non-lists
    invalid_str, err = automator.validate("local keyword")
    assert invalid_str is False
    assert "Expected list" in err

    invalid_int, err = automator.validate(100)
    assert invalid_int is False
    assert "Expected list" in err

    # Scoring: length >= 3 -> 1.0, length >= 1 -> 0.6, else 0.2
    assert automator.score(["k1", "k2", "k3"]) == 1.0
    assert automator.score(["k1", "k2"]) == 0.6
    assert automator.score([]) == 0.2
