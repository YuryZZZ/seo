"""
Tests for Field Automators 076 through 080.
Validates standard automator contract, normalization, fallbacks, validation, and scoring.
"""

import pytest

from src.automation.field_automators.field_076_automator import Field076Automator
from src.automation.field_automators.field_077_automator import Field077Automator
from src.automation.field_automators.field_078_automator import Field078Automator
from src.automation.field_automators.field_079_automator import Field079Automator
from src.automation.field_automators.field_080_automator import Field080Automator


# ---------------------------------------------------------------------------
# Field 076: competitor_rank (int)
# ---------------------------------------------------------------------------


def test_field_076_standard_contract_and_provided():
    automator = Field076Automator()
    assert automator.field_id == 76
    assert automator.name == "Field 076 Automator"
    assert automator.field_name == "field_076"

    # Direct int and float
    assert automator.automate({"competitor_rank": 5}) == 5
    assert automator.automate({"competitor_rank": 4.8}) == 5

    # String int normalization
    assert automator.automate({"competitor_rank": "3"}) == 3


def test_field_076_context_fallbacks_and_defaults():
    automator = Field076Automator()

    # Default fallback is 10 when absent, None, or empty string
    assert automator.automate({}) == 10
    assert automator.automate({"competitor_rank": None}) == 10
    assert automator.automate({"competitor_rank": ""}) == 10
    assert automator.automate({"competitor_rank": "invalid"}) == 0


def test_field_076_validation_and_scoring():
    automator = Field076Automator()

    # Valid int
    valid_i, err = automator.validate(10)
    assert valid_i is True
    assert err == ""

    # Invalid types
    for invalid in [10.5, "10", True, False, [10], {"val": 10}, None]:
        valid, msg = automator.validate(invalid)
        assert valid is False
        assert "Expected int" in msg

    # Scoring
    assert automator.score(10) == 0.8
    assert automator.score(0) == 0.3


# ---------------------------------------------------------------------------
# Field 077: competitor_backlinks (int)
# ---------------------------------------------------------------------------


def test_field_077_standard_contract_and_provided():
    automator = Field077Automator()
    assert automator.field_id == 77
    assert automator.name == "Field 077 Automator"
    assert automator.field_name == "field_077"

    # Direct int and float
    assert automator.automate({"competitor_backlinks": 150}) == 150
    assert automator.automate({"competitor_backlinks": 149.6}) == 150

    # String int normalization
    assert automator.automate({"competitor_backlinks": "300"}) == 300


def test_field_077_context_fallbacks_and_defaults():
    automator = Field077Automator()

    # Default fallback is 250 when absent, None, or empty string
    assert automator.automate({}) == 250
    assert automator.automate({"competitor_backlinks": None}) == 250
    assert automator.automate({"competitor_backlinks": ""}) == 250
    assert automator.automate({"competitor_backlinks": "invalid"}) == 0


def test_field_077_validation_and_scoring():
    automator = Field077Automator()

    # Valid int
    valid_i, err = automator.validate(250)
    assert valid_i is True
    assert err == ""

    # Invalid types
    for invalid in [250.2, "250", True, False, [250], {"val": 250}, None]:
        valid, msg = automator.validate(invalid)
        assert valid is False
        assert "Expected int" in msg

    # Scoring
    assert automator.score(250) == 0.8
    assert automator.score(0) == 0.3


# ---------------------------------------------------------------------------
# Field 078: competitor_content_gaps (int)
# ---------------------------------------------------------------------------


def test_field_078_standard_contract_and_provided():
    automator = Field078Automator()
    assert automator.field_id == 78
    assert automator.name == "Field 078 Automator"
    assert automator.field_name == "field_078"

    # Direct int and float
    assert automator.automate({"competitor_content_gaps": 8}) == 8
    assert automator.automate({"competitor_content_gaps": 7.9}) == 8

    # String int normalization
    assert automator.automate({"competitor_content_gaps": "12"}) == 12


def test_field_078_context_fallbacks_and_defaults():
    automator = Field078Automator()

    # Default fallback is 14 when absent, None, or empty string
    assert automator.automate({}) == 14
    assert automator.automate({"competitor_content_gaps": None}) == 14
    assert automator.automate({"competitor_content_gaps": ""}) == 14
    assert automator.automate({"competitor_content_gaps": "invalid"}) == 0


def test_field_078_validation_and_scoring():
    automator = Field078Automator()

    # Valid int
    valid_i, err = automator.validate(14)
    assert valid_i is True
    assert err == ""

    # Invalid types
    for invalid in [14.1, "14", True, False, [14], {"val": 14}, None]:
        valid, msg = automator.validate(invalid)
        assert valid is False
        assert "Expected int" in msg

    # Scoring
    assert automator.score(14) == 0.8
    assert automator.score(0) == 0.3


# ---------------------------------------------------------------------------
# Field 079: competitor_keywords (int)
# ---------------------------------------------------------------------------


def test_field_079_standard_contract_and_provided():
    automator = Field079Automator()
    assert automator.field_id == 79
    assert automator.name == "Field 079 Automator"
    assert automator.field_name == "field_079"

    # Direct int and float
    assert automator.automate({"competitor_keywords": 400}) == 400
    assert automator.automate({"competitor_keywords": 399.7}) == 400

    # String int normalization
    assert automator.automate({"competitor_keywords": "500"}) == 500


def test_field_079_context_fallbacks_and_defaults():
    automator = Field079Automator()

    # Default fallback is 320 when absent, None, or empty string
    assert automator.automate({}) == 320
    assert automator.automate({"competitor_keywords": None}) == 320
    assert automator.automate({"competitor_keywords": ""}) == 320
    assert automator.automate({"competitor_keywords": "invalid"}) == 0


def test_field_079_validation_and_scoring():
    automator = Field079Automator()

    # Valid int
    valid_i, err = automator.validate(320)
    assert valid_i is True
    assert err == ""

    # Invalid types
    for invalid in [320.5, "320", True, False, [320], {"val": 320}, None]:
        valid, msg = automator.validate(invalid)
        assert valid is False
        assert "Expected int" in msg

    # Scoring
    assert automator.score(320) == 0.8
    assert automator.score(0) == 0.3


# ---------------------------------------------------------------------------
# Field 080: competitor_traffic (int)
# ---------------------------------------------------------------------------


def test_field_080_standard_contract_and_provided():
    automator = Field080Automator()
    assert automator.field_id == 80
    assert automator.name == "Field 080 Automator"
    assert automator.field_name == "field_080"

    # Direct int and float
    assert automator.automate({"competitor_traffic": 25000}) == 25000
    assert automator.automate({"competitor_traffic": 24999.8}) == 25000

    # String int normalization
    assert automator.automate({"competitor_traffic": "30000"}) == 30000


def test_field_080_context_fallbacks_and_defaults():
    automator = Field080Automator()

    # Default fallback is 14000 when absent, None, or empty string
    assert automator.automate({}) == 14000
    assert automator.automate({"competitor_traffic": None}) == 14000
    assert automator.automate({"competitor_traffic": ""}) == 14000
    assert automator.automate({"competitor_traffic": "invalid"}) == 0


def test_field_080_validation_and_scoring():
    automator = Field080Automator()

    # Valid int
    valid_i, err = automator.validate(14000)
    assert valid_i is True
    assert err == ""

    # Invalid types
    for invalid in [14000.4, "14000", True, False, [14000], {"val": 14000}, None]:
        valid, msg = automator.validate(invalid)
        assert valid is False
        assert "Expected int" in msg

    # Scoring
    assert automator.score(14000) == 0.8
    assert automator.score(0) == 0.3
