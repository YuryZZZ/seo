"""
Comprehensive unit and edge-case tests for Field Automators 056 through 060.
"""

import pytest

from src.automation.field_automators.field_056_automator import Field056Automator
from src.automation.field_automators.field_057_automator import Field057Automator
from src.automation.field_automators.field_058_automator import Field058Automator
from src.automation.field_automators.field_059_automator import Field059Automator
from src.automation.field_automators.field_060_automator import Field060Automator


# --- Field 056: related_searches (array) ---

def test_field_056_standard_contract_and_provided():
    automator = Field056Automator()
    assert automator.field_id == 56
    assert automator.name == "Field 056 Automator"
    assert automator.field_name == "field_056"

    # Direct list
    sample_list = ["seo tips 2026", "how to rank faster", "seo checklist"]
    assert automator.automate({"related_searches": sample_list}) == sample_list

    # Comma-separated string normalization
    assert automator.automate({"related_searches": "seo tips 2026, how to rank faster, seo checklist"}) == [
        "seo tips 2026", "how to rank faster", "seo checklist"
    ]


def test_field_056_context_fallbacks_and_defaults():
    automator = Field056Automator()

    # Fallback to focus keyword context
    res = automator.automate({"focus_keyword": "python"})
    assert res == ["python tips", "python tools", "python checklist"]

    # Default fallback when context is empty (defaults to 'seo')
    res_default = automator.automate({})
    assert res_default == ["seo tips", "seo tools", "seo checklist"]
    assert automator.automate({"related_searches": ""}) == ["seo tips", "seo tools", "seo checklist"]


def test_field_056_validation_and_scoring():
    automator = Field056Automator()

    # Valid list
    valid, err = automator.validate(["search 1", "search 2"])
    assert valid is True
    assert err == ""

    # Invalid non-lists
    invalid_str, err = automator.validate("search 1, search 2")
    assert invalid_str is False
    assert "Expected list" in err

    invalid_int, err = automator.validate(123)
    assert invalid_int is False
    assert "Expected list" in err

    # Scoring: length >= 3 -> 1.0, length >= 1 -> 0.6, else 0.2
    assert automator.score(["a", "b", "c"]) == 1.0
    assert automator.score(["a", "b"]) == 0.6
    assert automator.score(["a"]) == 0.6
    assert automator.score([]) == 0.2


# --- Field 057: image_pack (bool) ---

def test_field_057_standard_contract_and_provided():
    automator = Field057Automator()
    assert automator.field_id == 57
    assert automator.name == "Field 057 Automator"
    assert automator.field_name == "field_057"

    # Direct boolean
    assert automator.automate({"image_pack": True}) is True
    assert automator.automate({"image_pack": False}) is False

    # String boolean normalization
    assert automator.automate({"image_pack": "true"}) is True
    assert automator.automate({"image_pack": "yes"}) is True
    assert automator.automate({"image_pack": "1"}) is True
    assert automator.automate({"image_pack": "false"}) is False
    assert automator.automate({"image_pack": "0"}) is False


def test_field_057_context_fallbacks_and_defaults():
    automator = Field057Automator()

    # Default fallback
    assert automator.automate({}) is False
    assert automator.automate({"image_pack": ""}) is False


def test_field_057_validation_and_scoring():
    automator = Field057Automator()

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


# --- Field 058: video_pack (bool) ---

def test_field_058_standard_contract_and_provided():
    automator = Field058Automator()
    assert automator.field_id == 58
    assert automator.name == "Field 058 Automator"
    assert automator.field_name == "field_058"

    # Direct boolean
    assert automator.automate({"video_pack": True}) is True
    assert automator.automate({"video_pack": False}) is False

    # String boolean normalization
    assert automator.automate({"video_pack": "true"}) is True
    assert automator.automate({"video_pack": "yes"}) is True
    assert automator.automate({"video_pack": "1"}) is True
    assert automator.automate({"video_pack": "false"}) is False
    assert automator.automate({"video_pack": "0"}) is False


def test_field_058_context_fallbacks_and_defaults():
    automator = Field058Automator()

    # Default fallback
    assert automator.automate({}) is False
    assert automator.automate({"video_pack": ""}) is False


def test_field_058_validation_and_scoring():
    automator = Field058Automator()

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


# --- Field 059: news_box (bool) ---

def test_field_059_standard_contract_and_provided():
    automator = Field059Automator()
    assert automator.field_id == 59
    assert automator.name == "Field 059 Automator"
    assert automator.field_name == "field_059"

    # Direct boolean
    assert automator.automate({"news_box": True}) is True
    assert automator.automate({"news_box": False}) is False

    # String boolean normalization
    assert automator.automate({"news_box": "true"}) is True
    assert automator.automate({"news_box": "yes"}) is True
    assert automator.automate({"news_box": "1"}) is True
    assert automator.automate({"news_box": "false"}) is False
    assert automator.automate({"news_box": "0"}) is False


def test_field_059_context_fallbacks_and_defaults():
    automator = Field059Automator()

    # Default fallback
    assert automator.automate({}) is False
    assert automator.automate({"news_box": ""}) is False


def test_field_059_validation_and_scoring():
    automator = Field059Automator()

    # Valid bool
    valid_t, err = automator.validate(True)
    assert valid_t is True
    assert err == ""

    valid_f, err = automator.validate(False)
    assert valid_f is True
    assert err == ""

    # Invalid non-bools
    invalid_dict, err = automator.validate({"news": True})
    assert invalid_dict is False
    assert "Expected bool" in err

    invalid_int, err = automator.validate(0)
    assert invalid_int is False
    assert "Expected bool" in err

    # Scoring: True -> 1.0, False -> 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# --- Field 060: knowledge_panel (bool) ---

def test_field_060_standard_contract_and_provided():
    automator = Field060Automator()
    assert automator.field_id == 60
    assert automator.name == "Field 060 Automator"
    assert automator.field_name == "field_060"

    # Direct boolean
    assert automator.automate({"knowledge_panel": True}) is True
    assert automator.automate({"knowledge_panel": False}) is False

    # String boolean normalization
    assert automator.automate({"knowledge_panel": "true"}) is True
    assert automator.automate({"knowledge_panel": "yes"}) is True
    assert automator.automate({"knowledge_panel": "1"}) is True
    assert automator.automate({"knowledge_panel": "false"}) is False
    assert automator.automate({"knowledge_panel": "0"}) is False


def test_field_060_context_fallbacks_and_defaults():
    automator = Field060Automator()

    # Default fallback
    assert automator.automate({}) is False
    assert automator.automate({"knowledge_panel": ""}) is False


def test_field_060_validation_and_scoring():
    automator = Field060Automator()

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
