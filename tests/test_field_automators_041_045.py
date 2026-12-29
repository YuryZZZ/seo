"""
Comprehensive unit and edge-case tests for Field Automators 041 through 045.
"""

import pytest

from src.automation.field_automators.field_041_automator import Field041Automator
from src.automation.field_automators.field_042_automator import Field042Automator
from src.automation.field_automators.field_043_automator import Field043Automator
from src.automation.field_automators.field_044_automator import Field044Automator
from src.automation.field_automators.field_045_automator import Field045Automator


# --- Field 041: social_shares (int) ---

def test_field_041_standard_contract_and_provided():
    automator = Field041Automator()
    assert automator.field_id == 41
    assert automator.name == "Field 041 Automator"
    assert automator.field_name == "field_041"

    # Direct provided integer
    assert automator.automate({"social_shares": 50}) == 50

    # Numeric string normalization
    assert automator.automate({"social_shares": "120"}) == 120

    # Dict of platform shares in direct key
    assert automator.automate({"social_shares": {"twitter": 10, "facebook": 15}}) == 25


def test_field_041_context_fallbacks_and_defaults():
    automator = Field041Automator()

    # Dict of shares in fallback
    assert automator.automate({"shares": {"linkedin": 8, "pinterest": 4}}) == 12

    # List of shares
    assert automator.automate({"shares": [5, 15, 20]}) == 40

    # social_count alias
    assert automator.automate({"social_count": 75}) == 75

    # total_shares alias
    assert automator.automate({"total_shares": "90"}) == 90

    # Default fallback
    assert automator.automate({}) == 0
    assert automator.automate({"shares": ""}) == 0


def test_field_041_validation_and_scoring():
    automator = Field041Automator()

    # Valid int
    valid, err = automator.validate(50)
    assert valid is True
    assert err == ""

    valid_zero, err = automator.validate(0)
    assert valid_zero is True
    assert err == ""

    # Invalid cases
    invalid, err = automator.validate("50")
    assert invalid is False
    assert "Expected int" in err

    invalid_bool, err = automator.validate(True)
    assert invalid_bool is False
    assert "Expected int" in err

    invalid_dict, err = automator.validate({"shares": 10})
    assert invalid_dict is False
    assert "Expected int" in err

    # Scoring
    assert automator.score(50) == 0.8
    assert automator.score(0) == 0.3


# --- Field 042: brand_mentions (int) ---

def test_field_042_standard_contract_and_provided():
    automator = Field042Automator()
    assert automator.field_id == 42
    assert automator.name == "Field 042 Automator"
    assert automator.field_name == "field_042"

    # Direct provided integer
    assert automator.automate({"brand_mentions": 15}) == 15

    # Numeric string normalization
    assert automator.automate({"brand_mentions": "30"}) == 30

    # Direct list of mentions -> length
    assert automator.automate({"brand_mentions": ["Brand A", "Brand B"]}) == 2


def test_field_042_context_fallbacks_and_defaults():
    automator = Field042Automator()

    # List of mentions in fallback
    assert automator.automate({"mentions": ["mention 1", "mention 2", "mention 3"]}) == 3

    # Dict of mentions
    assert automator.automate({"mentions": {"m1": "source1", "m2": "source2"}}) == 2

    # brand_mention_count alias
    assert automator.automate({"brand_mention_count": 8}) == 8

    # total_mentions alias
    assert automator.automate({"total_mentions": 14}) == 14

    # unlinked_mentions alias
    assert automator.automate({"unlinked_mentions": 6}) == 6

    # Default fallback
    assert automator.automate({}) == 0
    assert automator.automate({"mentions": ""}) == 0


def test_field_042_validation_and_scoring():
    automator = Field042Automator()

    # Valid int
    valid, err = automator.validate(15)
    assert valid is True
    assert err == ""

    valid_zero, err = automator.validate(0)
    assert valid_zero is True
    assert err == ""

    # Invalid cases
    invalid, err = automator.validate("15")
    assert invalid is False
    assert "Expected int" in err

    invalid_bool, err = automator.validate(False)
    assert invalid_bool is False
    assert "Expected int" in err

    # Scoring
    assert automator.score(15) == 0.8
    assert automator.score(0) == 0.3


# --- Field 043: citation_flow (float) ---

def test_field_043_standard_contract_and_provided():
    automator = Field043Automator()
    assert automator.field_id == 43
    assert automator.name == "Field 043 Automator"
    assert automator.field_name == "field_043"

    # Direct provided float / int / string
    assert automator.automate({"citation_flow": 45.5}) == 45.5
    assert automator.automate({"citation_flow": 50}) == 50.0
    assert automator.automate({"citation_flow": "55.2"}) == 55.2


def test_field_043_context_fallbacks_and_defaults():
    automator = Field043Automator()

    # cf alias
    assert automator.automate({"cf": 42.0}) == 42.0

    # majestic_cf alias
    assert automator.automate({"majestic_cf": 39.5}) == 39.5

    # citation_score alias
    assert automator.automate({"citation_score": 41.2}) == 41.2

    # Default fallback
    assert automator.automate({}) == 38.0
    assert automator.automate({"cf": ""}) == 38.0


def test_field_043_validation_and_scoring():
    automator = Field043Automator()

    # Valid float and int
    valid, err = automator.validate(38.0)
    assert valid is True
    assert err == ""

    valid_int, err = automator.validate(40)
    assert valid_int is True
    assert err == ""

    # Invalid cases
    invalid, err = automator.validate("38.0")
    assert invalid is False
    assert "Expected float" in err

    invalid_bool, err = automator.validate(True)
    assert invalid_bool is False
    assert "Expected float" in err

    # Scoring
    assert automator.score(38.0) == 0.8
    assert automator.score(0.0) == 0.3


# --- Field 044: trust_flow (float) ---

def test_field_044_standard_contract_and_provided():
    automator = Field044Automator()
    assert automator.field_id == 44
    assert automator.name == "Field 044 Automator"
    assert automator.field_name == "field_044"

    # Direct provided float / int / string
    assert automator.automate({"trust_flow": 31.5}) == 31.5
    assert automator.automate({"trust_flow": 35}) == 35.0
    assert automator.automate({"trust_flow": "42.1"}) == 42.1


def test_field_044_context_fallbacks_and_defaults():
    automator = Field044Automator()

    # tf alias
    assert automator.automate({"tf": 36.0}) == 36.0

    # majestic_tf alias
    assert automator.automate({"majestic_tf": 33.5}) == 33.5

    # trust_score alias
    assert automator.automate({"trust_score": 37.0}) == 37.0

    # Default fallback
    assert automator.automate({}) == 34.0
    assert automator.automate({"tf": ""}) == 34.0


def test_field_044_validation_and_scoring():
    automator = Field044Automator()

    # Valid float and int
    valid, err = automator.validate(34.0)
    assert valid is True
    assert err == ""

    valid_int, err = automator.validate(30)
    assert valid_int is True
    assert err == ""

    # Invalid cases
    invalid, err = automator.validate("34.0")
    assert invalid is False
    assert "Expected float" in err

    invalid_bool, err = automator.validate(False)
    assert invalid_bool is False
    assert "Expected float" in err

    # Scoring
    assert automator.score(34.0) == 0.8
    assert automator.score(0.0) == 0.3


# --- Field 045: topical_trust_flow (float) ---

def test_field_045_standard_contract_and_provided():
    automator = Field045Automator()
    assert automator.field_id == 45
    assert automator.name == "Field 045 Automator"
    assert automator.field_name == "field_045"

    # Direct provided float / int / string
    assert automator.automate({"topical_trust_flow": 39.5}) == 39.5
    assert automator.automate({"topical_trust_flow": 40}) == 40.0
    assert automator.automate({"topical_trust_flow": "44.8"}) == 44.8


def test_field_045_context_fallbacks_and_defaults():
    automator = Field045Automator()

    # ttf alias
    assert automator.automate({"ttf": 38.0}) == 38.0

    # majestic_ttf alias
    assert automator.automate({"majestic_ttf": 35.5}) == 35.5

    # topic_trust_flow alias
    assert automator.automate({"topic_trust_flow": 37.2}) == 37.2

    # Default fallback
    assert automator.automate({}) == 36.0
    assert automator.automate({"ttf": ""}) == 36.0


def test_field_045_validation_and_scoring():
    automator = Field045Automator()

    # Valid float and int
    valid, err = automator.validate(36.0)
    assert valid is True
    assert err == ""

    valid_int, err = automator.validate(40)
    assert valid_int is True
    assert err == ""

    # Invalid cases
    invalid, err = automator.validate("36.0")
    assert invalid is False
    assert "Expected float" in err

    invalid_bool, err = automator.validate(True)
    assert invalid_bool is False
    assert "Expected float" in err

    # Scoring
    assert automator.score(36.0) == 0.8
    assert automator.score(0.0) == 0.3
