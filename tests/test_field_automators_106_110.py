"""
Tests for Field Automators 106 through 110.
Validates standard automator contract, normalization, fallbacks, validation, and scoring.
"""

import pytest

from src.automation.field_automators.field_106_automator import Field106Automator
from src.automation.field_automators.field_107_automator import Field107Automator
from src.automation.field_automators.field_108_automator import Field108Automator
from src.automation.field_automators.field_109_automator import Field109Automator
from src.automation.field_automators.field_110_automator import Field110Automator


# ---------------------------------------------------------------------------
# Field 106: google_ads_integration (bool)
# ---------------------------------------------------------------------------


def test_field_106_standard_contract_and_provided():
    automator = Field106Automator()
    assert automator.field_id == 106
    assert automator.name == "Field 106 Automator"
    assert automator.field_name == "field_106"
    assert automator._key == "google_ads_integration"
    assert automator._kind == "bool"

    # Direct booleans
    assert automator.automate({"google_ads_integration": True}) is True
    assert automator.automate({"google_ads_integration": False}) is False

    # Normalization from string/int
    assert automator.automate({"google_ads_integration": "true"}) is True
    assert automator.automate({"google_ads_integration": "1"}) is True
    assert automator.automate({"google_ads_integration": "yes"}) is True
    assert automator.automate({"google_ads_integration": 1}) is True

    assert automator.automate({"google_ads_integration": "false"}) is False
    assert automator.automate({"google_ads_integration": "0"}) is False
    assert automator.automate({"google_ads_integration": "no"}) is False
    assert automator.automate({"google_ads_integration": 0}) is False


def test_field_106_context_fallbacks_and_defaults():
    automator = Field106Automator()

    # Defaults to False when absent, None, or empty string
    assert automator.automate({}) is False
    assert automator.automate({"google_ads_integration": None}) is False
    assert automator.automate({"google_ads_integration": ""}) is False


def test_field_106_validation_and_scoring():
    automator = Field106Automator()

    # Valid booleans
    valid_t, err = automator.validate(True)
    assert valid_t is True
    assert err == ""

    valid_f, err = automator.validate(False)
    assert valid_f is True
    assert err == ""

    # Invalid types
    for invalid in ["True", "False", 1, 0, [True], {"val": True}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected bool" in err

    # Scoring: True -> 1.0, False -> 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4
    assert automator.score(None) == 0.4


# ---------------------------------------------------------------------------
# Field 107: bing_webmaster_data (object)
# ---------------------------------------------------------------------------


def test_field_107_standard_contract_and_provided():
    automator = Field107Automator()
    assert automator.field_id == 107
    assert automator.name == "Field 107 Automator"
    assert automator.field_name == "field_107"
    assert automator._key == "bing_webmaster_data"
    assert automator._kind == "object"

    # Direct dict provided
    custom_bing = {"clicks": 180, "impressions": 2400, "crawl_issues": 0}
    assert automator.automate({"bing_webmaster_data": custom_bing}) == custom_bing

    # Direct scalar provided gets wrapped in {"value": ...}
    assert automator.automate({"bing_webmaster_data": "sample_bing"}) == {"value": "sample_bing"}
    assert automator.automate({"bing_webmaster_data": 350}) == {"value": 350}


def test_field_107_context_fallbacks_and_defaults():
    automator = Field107Automator()

    # Empty context defaults to available=False, clicks=0
    assert automator.automate({}) == {"available": False, "clicks": 0}
    assert automator.automate({"bing_webmaster_data": None}) == {"available": False, "clicks": 0}
    assert automator.automate({"bing_webmaster_data": ""}) == {"available": False, "clicks": 0}

    # Context with bing_connected and bing_clicks
    assert automator.automate({"bing_connected": True, "bing_clicks": 420}) == {
        "available": True,
        "clicks": 420,
    }
    assert automator.automate({"bing_connected": False, "bing_clicks": "150"}) == {
        "available": False,
        "clicks": 150,
    }
    assert automator.automate({"bing_connected": "1", "bing_clicks": "bad_int"}) == {
        "available": True,
        "clicks": 0,
    }


def test_field_107_validation_and_scoring():
    automator = Field107Automator()

    # Valid dict
    valid_dict, err = automator.validate({"available": True, "clicks": 100})
    assert valid_dict is True
    assert err == ""

    valid_empty, err = automator.validate({})
    assert valid_empty is True
    assert err == ""

    # Invalid types
    for invalid in ["not_a_dict", 123, 45.6, True, False, ["list"], None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected dict" in err

    # Scoring: min(1.0, 0.3 + size * 0.2)
    assert automator.score({}) == 0.3
    assert automator.score({"key1": "v1"}) == pytest.approx(0.5)
    assert automator.score({"available": False, "clicks": 0}) == pytest.approx(0.7)
    assert automator.score({"k1": 1, "k2": 2, "k3": 3}) == pytest.approx(0.9)
    assert automator.score({"k1": 1, "k2": 2, "k3": 3, "k4": 4}) == pytest.approx(1.0)
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 108: brave_search_integration (bool)
# ---------------------------------------------------------------------------


def test_field_108_standard_contract_and_provided():
    automator = Field108Automator()
    assert automator.field_id == 108
    assert automator.name == "Field 108 Automator"
    assert automator.field_name == "field_108"
    assert automator._key == "brave_search_integration"
    assert automator._kind == "bool"

    # Direct booleans
    assert automator.automate({"brave_search_integration": True}) is True
    assert automator.automate({"brave_search_integration": False}) is False

    # Normalization
    assert automator.automate({"brave_search_integration": "true"}) is True
    assert automator.automate({"brave_search_integration": "1"}) is True
    assert automator.automate({"brave_search_integration": 1}) is True

    assert automator.automate({"brave_search_integration": "false"}) is False
    assert automator.automate({"brave_search_integration": "0"}) is False
    assert automator.automate({"brave_search_integration": 0}) is False


def test_field_108_context_fallbacks_and_defaults():
    automator = Field108Automator()

    # Defaults to False
    assert automator.automate({}) is False
    assert automator.automate({"brave_search_integration": None}) is False
    assert automator.automate({"brave_search_integration": ""}) is False


def test_field_108_validation_and_scoring():
    automator = Field108Automator()

    # Valid booleans
    valid_t, err = automator.validate(True)
    assert valid_t is True
    assert err == ""

    valid_f, err = automator.validate(False)
    assert valid_f is True
    assert err == ""

    # Invalid types
    for invalid in ["True", "False", 1, 0, [True], {"val": True}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected bool" in err

    # Scoring
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4
    assert automator.score(None) == 0.4


# ---------------------------------------------------------------------------
# Field 109: google_search_api_integration (bool)
# ---------------------------------------------------------------------------


def test_field_109_standard_contract_and_provided():
    automator = Field109Automator()
    assert automator.field_id == 109
    assert automator.name == "Field 109 Automator"
    assert automator.field_name == "field_109"
    assert automator._key == "google_search_api_integration"
    assert automator._kind == "bool"

    # Direct booleans
    assert automator.automate({"google_search_api_integration": True}) is True
    assert automator.automate({"google_search_api_integration": False}) is False

    # Normalization
    assert automator.automate({"google_search_api_integration": "true"}) is True
    assert automator.automate({"google_search_api_integration": "yes"}) is True
    assert automator.automate({"google_search_api_integration": 1}) is True

    assert automator.automate({"google_search_api_integration": "false"}) is False
    assert automator.automate({"google_search_api_integration": "no"}) is False
    assert automator.automate({"google_search_api_integration": 0}) is False


def test_field_109_context_fallbacks_and_defaults():
    automator = Field109Automator()

    # Defaults to False
    assert automator.automate({}) is False
    assert automator.automate({"google_search_api_integration": None}) is False
    assert automator.automate({"google_search_api_integration": ""}) is False


def test_field_109_validation_and_scoring():
    automator = Field109Automator()

    # Valid booleans
    valid_t, err = automator.validate(True)
    assert valid_t is True
    assert err == ""

    valid_f, err = automator.validate(False)
    assert valid_f is True
    assert err == ""

    # Invalid types
    for invalid in ["True", "False", 1, 0, [True], {"val": True}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected bool" in err

    # Scoring
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4
    assert automator.score(None) == 0.4


# ---------------------------------------------------------------------------
# Field 110: moz_integration (bool)
# ---------------------------------------------------------------------------


def test_field_110_standard_contract_and_provided():
    automator = Field110Automator()
    assert automator.field_id == 110
    assert automator.name == "Field 110 Automator"
    assert automator.field_name == "field_110"
    assert automator._key == "moz_integration"
    assert automator._kind == "bool"

    # Direct booleans
    assert automator.automate({"moz_integration": True}) is True
    assert automator.automate({"moz_integration": False}) is False

    # Normalization
    assert automator.automate({"moz_integration": "true"}) is True
    assert automator.automate({"moz_integration": "1"}) is True
    assert automator.automate({"moz_integration": 1}) is True

    assert automator.automate({"moz_integration": "false"}) is False
    assert automator.automate({"moz_integration": "0"}) is False
    assert automator.automate({"moz_integration": 0}) is False


def test_field_110_context_fallbacks_and_defaults():
    automator = Field110Automator()

    # Defaults to False
    assert automator.automate({}) is False
    assert automator.automate({"moz_integration": None}) is False
    assert automator.automate({"moz_integration": ""}) is False


def test_field_110_validation_and_scoring():
    automator = Field110Automator()

    # Valid booleans
    valid_t, err = automator.validate(True)
    assert valid_t is True
    assert err == ""

    valid_f, err = automator.validate(False)
    assert valid_f is True
    assert err == ""

    # Invalid types
    for invalid in ["True", "False", 1, 0, [True], {"val": True}, None]:
        valid, err = automator.validate(invalid)
        assert valid is False
        assert "Expected bool" in err

    # Scoring
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4
    assert automator.score(None) == 0.4
