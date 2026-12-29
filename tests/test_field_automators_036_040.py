"""Comprehensive Tests for Field Automators 036 through 040."""

import pytest

from src.automation.field_automators.field_036_automator import Field036Automator
from src.automation.field_automators.field_037_automator import Field037Automator
from src.automation.field_automators.field_038_automator import Field038Automator
from src.automation.field_automators.field_039_automator import Field039Automator
from src.automation.field_automators.field_040_automator import Field040Automator


# ==============================================================================
# FIELD 036: Backlink Count (backlink_count)
# ==============================================================================

def test_field_036_standard_contract_and_provided():
    automator = Field036Automator()
    assert automator.field_id == 36
    assert automator.name == "Field 036 Automator"
    assert automator.field_name == "field_036"

    # Direct provided integer
    assert automator.automate({"backlink_count": 250}) == 250

    # Numeric string normalization
    assert automator.automate({"backlink_count": "500"}) == 500

    # Invalid numeric string fallback
    assert automator.automate({"backlink_count": "invalid"}) == 120


def test_field_036_context_fallbacks_and_defaults():
    automator = Field036Automator()

    # List of backlinks -> length
    assert automator.automate({"backlinks": ["https://site1.com", "https://site2.com"]}) == 2

    # Inbound links
    assert automator.automate({"inbound_links": 42}) == 42
    assert automator.automate({"inbound_links": "84"}) == 84

    # Total backlinks
    assert automator.automate({"total_backlinks": 150}) == 150

    # Default fallback
    assert automator.automate({}) == 120
    assert automator.automate({"backlinks": ""}) == 120


def test_field_036_validation_and_scoring():
    automator = Field036Automator()

    # Valid int
    valid, err = automator.validate(120)
    assert valid is True
    assert err == ""

    # Invalid cases
    invalid, err = automator.validate("120")
    assert invalid is False
    assert "Expected int" in err

    invalid_bool, err = automator.validate(True)
    assert invalid_bool is False
    assert "Expected int" in err

    # Scoring
    assert automator.score(120) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score("invalid") == 0.0
    assert automator.score(True) == 0.0


# ==============================================================================
# FIELD 037: Referring Domains (referring_domains)
# ==============================================================================

def test_field_037_standard_contract_and_provided():
    automator = Field037Automator()
    assert automator.field_id == 37
    assert automator.name == "Field 037 Automator"
    assert automator.field_name == "field_037"

    # Direct provided integer
    assert automator.automate({"referring_domains": 45}) == 45

    # Numeric string normalization
    assert automator.automate({"referring_domains": "90"}) == 90

    # Invalid numeric string fallback
    assert automator.automate({"referring_domains": "invalid"}) == 35


def test_field_037_context_fallbacks_and_defaults():
    automator = Field037Automator()

    # List of referring domains -> length
    assert automator.automate({"ref_domains": ["site1.com", "site2.com", "site3.com"]}) == 3

    # Domains count
    assert automator.automate({"domains_count": 15}) == 15

    # Referring domain count alias
    assert automator.automate({"referring_domain_count": 28}) == 28
    assert automator.automate({"referring_domains_count": 32}) == 32

    # Default fallback
    assert automator.automate({}) == 35
    assert automator.automate({"ref_domains": ""}) == 35


def test_field_037_validation_and_scoring():
    automator = Field037Automator()

    # Valid int
    valid, err = automator.validate(35)
    assert valid is True
    assert err == ""

    # Invalid cases
    invalid, err = automator.validate("35")
    assert invalid is False
    assert "Expected int" in err

    invalid_bool, err = automator.validate(False)
    assert invalid_bool is False
    assert "Expected int" in err

    # Scoring
    assert automator.score(35) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score("invalid") == 0.0
    assert automator.score(False) == 0.0


# ==============================================================================
# FIELD 038: Domain Authority (domain_authority)
# ==============================================================================

def test_field_038_standard_contract_and_provided():
    automator = Field038Automator()
    assert automator.field_id == 38
    assert automator.name == "Field 038 Automator"
    assert automator.field_name == "field_038"

    # Direct provided float / int / string
    assert automator.automate({"domain_authority": 52.5}) == 52.5
    assert automator.automate({"domain_authority": 60}) == 60.0
    assert automator.automate({"domain_authority": "75.4"}) == 75.4

    # Invalid numeric string fallback
    assert automator.automate({"domain_authority": "invalid"}) == 45.0


def test_field_038_context_fallbacks_and_defaults():
    automator = Field038Automator()

    # da alias
    assert automator.automate({"da": 58.0}) == 58.0

    # domain_rating
    assert automator.automate({"domain_rating": 65.5}) == 65.5

    # domain_rank
    assert automator.automate({"domain_rank": 48.2}) == 48.2

    # Default fallback
    assert automator.automate({}) == 45.0
    assert automator.automate({"da": ""}) == 45.0


def test_field_038_validation_and_scoring():
    automator = Field038Automator()

    # Valid float and int
    valid, err = automator.validate(45.0)
    assert valid is True
    assert err == ""

    valid_int, err = automator.validate(50)
    assert valid_int is True
    assert err == ""

    # Invalid cases
    invalid, err = automator.validate("45.0")
    assert invalid is False
    assert "Expected float" in err

    invalid_bool, err = automator.validate(True)
    assert invalid_bool is False
    assert "Expected float" in err

    # Scoring
    assert automator.score(45.0) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score("invalid") == 0.0
    assert automator.score(True) == 0.0


# ==============================================================================
# FIELD 039: Page Authority (page_authority)
# ==============================================================================

def test_field_039_standard_contract_and_provided():
    automator = Field039Automator()
    assert automator.field_id == 39
    assert automator.name == "Field 039 Automator"
    assert automator.field_name == "field_039"

    # Direct provided float / int / string
    assert automator.automate({"page_authority": 38.5}) == 38.5
    assert automator.automate({"page_authority": 42}) == 42.0
    assert automator.automate({"page_authority": "49.1"}) == 49.1

    # Invalid numeric string fallback
    assert automator.automate({"page_authority": "invalid"}) == 40.0


def test_field_039_context_fallbacks_and_defaults():
    automator = Field039Automator()

    # pa alias
    assert automator.automate({"pa": 35.0}) == 35.0

    # url_rating
    assert automator.automate({"url_rating": 32.5}) == 32.5

    # page_rank
    assert automator.automate({"page_rank": 28.5}) == 28.5

    # Default fallback
    assert automator.automate({}) == 40.0
    assert automator.automate({"pa": ""}) == 40.0


def test_field_039_validation_and_scoring():
    automator = Field039Automator()

    # Valid float and int
    valid, err = automator.validate(40.0)
    assert valid is True
    assert err == ""

    valid_int, err = automator.validate(30)
    assert valid_int is True
    assert err == ""

    # Invalid cases
    invalid, err = automator.validate("40.0")
    assert invalid is False
    assert "Expected float" in err

    invalid_bool, err = automator.validate(False)
    assert invalid_bool is False
    assert "Expected float" in err

    # Scoring
    assert automator.score(40.0) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score("invalid") == 0.0
    assert automator.score(False) == 0.0


# ==============================================================================
# FIELD 040: Spam Score (spam_score)
# ==============================================================================

def test_field_040_standard_contract_and_provided():
    automator = Field040Automator()
    assert automator.field_id == 40
    assert automator.name == "Field 040 Automator"
    assert automator.field_name == "field_040"

    # Direct provided float / int / string
    assert automator.automate({"spam_score": 4.2}) == 4.2
    assert automator.automate({"spam_score": 2}) == 2.0
    assert automator.automate({"spam_score": "12.5"}) == 12.5

    # Invalid numeric string fallback
    assert automator.automate({"spam_score": "invalid"}) == 8.5


def test_field_040_context_fallbacks_and_defaults():
    automator = Field040Automator()

    # spam_rate
    assert automator.automate({"spam_rate": 6.0}) == 6.0

    # spam_rating
    assert automator.automate({"spam_rating": 7.5}) == 7.5

    # spam_risk
    assert automator.automate({"spam_risk": 9.0}) == 9.0

    # Default fallback
    assert automator.automate({}) == 8.5
    assert automator.automate({"spam_rate": ""}) == 8.5


def test_field_040_validation_and_scoring():
    automator = Field040Automator()

    # Valid float and int
    valid, err = automator.validate(8.5)
    assert valid is True
    assert err == ""

    valid_int, err = automator.validate(1)
    assert valid_int is True
    assert err == ""

    # Invalid cases
    invalid, err = automator.validate("8.5")
    assert invalid is False
    assert "Expected float" in err

    invalid_bool, err = automator.validate(True)
    assert invalid_bool is False
    assert "Expected float" in err

    # Scoring
    assert automator.score(8.5) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score("invalid") == 0.0
    assert automator.score(True) == 0.0
