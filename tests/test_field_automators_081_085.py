"""
Tests for Field Automators 081 through 085.
Validates standard automator contract, normalization, fallbacks, validation, and scoring.
"""

import pytest

from src.automation.field_automators.field_081_automator import Field081Automator
from src.automation.field_automators.field_082_automator import Field082Automator
from src.automation.field_automators.field_083_automator import Field083Automator
from src.automation.field_automators.field_084_automator import Field084Automator
from src.automation.field_automators.field_085_automator import Field085Automator


# ---------------------------------------------------------------------------
# Field 081: competitor_domain_authority (float)
# ---------------------------------------------------------------------------


def test_field_081_standard_contract_and_provided():
    automator = Field081Automator()
    assert automator.field_id == 81
    assert automator.name == "Field 081 Automator"
    assert automator.field_name == "field_081"
    assert automator._key == "competitor_domain_authority"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"competitor_domain_authority": 72.5}) == 72.5
    assert automator.automate({"competitor_domain_authority": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"competitor_domain_authority": 70}) == 70.0

    # String float normalization
    assert automator.automate({"competitor_domain_authority": "68.4"}) == 68.4
    assert automator.automate({"competitor_domain_authority": "0.0"}) == 0.0
    assert automator.automate({"competitor_domain_authority": "-10.5"}) == -10.5


def test_field_081_context_fallbacks_and_defaults():
    automator = Field081Automator()

    # Default fallback is 62.0 when absent, None, or empty string
    assert automator.automate({}) == 62.0
    assert automator.automate({"competitor_domain_authority": None}) == 62.0
    assert automator.automate({"competitor_domain_authority": ""}) == 62.0
    assert automator.automate({"competitor_domain_authority": "invalid"}) == 0.0


def test_field_081_validation_and_scoring():
    automator = Field081Automator()

    # Valid float / int
    valid_f, err = automator.validate(62.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(65)
    assert valid_i is True
    assert err == ""

    # Invalid types
    for invalid in ["62.0", True, False, [62.0], {"val": 62.0}, None]:
        valid, msg = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in msg

    # Scoring
    assert automator.score(62.0) == 0.8
    assert automator.score(0.0) == 0.3


# ---------------------------------------------------------------------------
# Field 082: competitor_page_authority (float)
# ---------------------------------------------------------------------------


def test_field_082_standard_contract_and_provided():
    automator = Field082Automator()
    assert automator.field_id == 82
    assert automator.name == "Field 082 Automator"
    assert automator.field_name == "field_082"
    assert automator._key == "competitor_page_authority"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"competitor_page_authority": 58.0}) == 58.0
    assert automator.automate({"competitor_page_authority": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"competitor_page_authority": 55}) == 55.0

    # String float normalization
    assert automator.automate({"competitor_page_authority": "59.2"}) == 59.2


def test_field_082_context_fallbacks_and_defaults():
    automator = Field082Automator()

    # Default fallback is 55.0 when absent, None, or empty string
    assert automator.automate({}) == 55.0
    assert automator.automate({"competitor_page_authority": None}) == 55.0
    assert automator.automate({"competitor_page_authority": ""}) == 55.0
    assert automator.automate({"competitor_page_authority": "invalid"}) == 0.0


def test_field_082_validation_and_scoring():
    automator = Field082Automator()

    # Valid float / int
    valid_f, err = automator.validate(55.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(50)
    assert valid_i is True
    assert err == ""

    # Invalid types
    for invalid in ["55.0", True, False, [55.0], {"val": 55.0}, None]:
        valid, msg = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in msg

    # Scoring
    assert automator.score(55.0) == 0.8
    assert automator.score(0.0) == 0.3


# ---------------------------------------------------------------------------
# Field 083: competitor_social_engagement (float)
# ---------------------------------------------------------------------------


def test_field_083_standard_contract_and_provided():
    automator = Field083Automator()
    assert automator.field_id == 83
    assert automator.name == "Field 083 Automator"
    assert automator.field_name == "field_083"
    assert automator._key == "competitor_social_engagement"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"competitor_social_engagement": 42.5}) == 42.5
    assert automator.automate({"competitor_social_engagement": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"competitor_social_engagement": 40}) == 40.0

    # String float normalization
    assert automator.automate({"competitor_social_engagement": "48.7"}) == 48.7


def test_field_083_context_fallbacks_and_defaults():
    automator = Field083Automator()

    # Default fallback is 47.0 when absent, None, or empty string
    assert automator.automate({}) == 47.0
    assert automator.automate({"competitor_social_engagement": None}) == 47.0
    assert automator.automate({"competitor_social_engagement": ""}) == 47.0
    assert automator.automate({"competitor_social_engagement": "invalid"}) == 0.0


def test_field_083_validation_and_scoring():
    automator = Field083Automator()

    # Valid float / int
    valid_f, err = automator.validate(47.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(45)
    assert valid_i is True
    assert err == ""

    # Invalid types
    for invalid in ["47.0", True, False, [47.0], {"val": 47.0}, None]:
        valid, msg = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in msg

    # Scoring
    assert automator.score(47.0) == 0.8
    assert automator.score(0.0) == 0.3


# ---------------------------------------------------------------------------
# Field 084: competitor_ad_spend (float)
# ---------------------------------------------------------------------------


def test_field_084_standard_contract_and_provided():
    automator = Field084Automator()
    assert automator.field_id == 84
    assert automator.name == "Field 084 Automator"
    assert automator.field_name == "field_084"
    assert automator._key == "competitor_ad_spend"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"competitor_ad_spend": 2500.5}) == 2500.5
    assert automator.automate({"competitor_ad_spend": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"competitor_ad_spend": 2000}) == 2000.0

    # String float normalization
    assert automator.automate({"competitor_ad_spend": "1750.25"}) == 1750.25


def test_field_084_context_fallbacks_and_defaults():
    automator = Field084Automator()

    # Default fallback is 1500.0 when absent, None, or empty string
    assert automator.automate({}) == 1500.0
    assert automator.automate({"competitor_ad_spend": None}) == 1500.0
    assert automator.automate({"competitor_ad_spend": ""}) == 1500.0
    assert automator.automate({"competitor_ad_spend": "invalid"}) == 0.0


def test_field_084_validation_and_scoring():
    automator = Field084Automator()

    # Valid float / int
    valid_f, err = automator.validate(1500.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(1500)
    assert valid_i is True
    assert err == ""

    # Invalid types
    for invalid in ["1500.0", True, False, [1500.0], {"val": 1500.0}, None]:
        valid, msg = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in msg

    # Scoring
    assert automator.score(1500.0) == 0.8
    assert automator.score(0.0) == 0.3


# ---------------------------------------------------------------------------
# Field 085: competitor_brand_mentions (int)
# ---------------------------------------------------------------------------


def test_field_085_standard_contract_and_provided():
    automator = Field085Automator()
    assert automator.field_id == 85
    assert automator.name == "Field 085 Automator"
    assert automator.field_name == "field_085"
    assert automator._key == "competitor_brand_mentions"
    assert automator._kind == "int"

    # Direct int and float
    assert automator.automate({"competitor_brand_mentions": 120}) == 120
    assert automator.automate({"competitor_brand_mentions": 119.8}) == 120

    # String int normalization
    assert automator.automate({"competitor_brand_mentions": "95"}) == 95


def test_field_085_context_fallbacks_and_defaults():
    automator = Field085Automator()

    # Default fallback is 80 when absent, None, or empty string
    assert automator.automate({}) == 80
    assert automator.automate({"competitor_brand_mentions": None}) == 80
    assert automator.automate({"competitor_brand_mentions": ""}) == 80
    assert automator.automate({"competitor_brand_mentions": "invalid"}) == 0


def test_field_085_validation_and_scoring():
    automator = Field085Automator()

    # Valid int
    valid_i, err = automator.validate(80)
    assert valid_i is True
    assert err == ""

    # Invalid types
    for invalid in [80.5, "80", True, False, [80], {"val": 80}, None]:
        valid, msg = automator.validate(invalid)
        assert valid is False
        assert "Expected int" in msg

    # Scoring
    assert automator.score(80) == 0.8
    assert automator.score(0) == 0.3
