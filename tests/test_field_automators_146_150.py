"""Tests for Field Automators 146 to 150.

Covers:
- Field146Automator (toxic_links: int)
- Field147Automator (link_velocity: int)
- Field148Automator (domain_age: int)
- Field149Automator (domain_expiry: string)
- Field150Automator (ssl_certificate: bool)
"""

import pytest

from src.automation.field_automators.field_146_automator import Field146Automator
from src.automation.field_automators.field_147_automator import Field147Automator
from src.automation.field_automators.field_148_automator import Field148Automator
from src.automation.field_automators.field_149_automator import Field149Automator
from src.automation.field_automators.field_150_automator import Field150Automator


# ---------------------------------------------------------------------------
# Field 146: toxic_links (int)
# ---------------------------------------------------------------------------


def test_field_146_standard_contract_and_provided():
    automator = Field146Automator()
    assert automator.field_id == 146
    assert automator.name == "Field 146 Automator"
    assert automator.field_name == "field_146"
    assert automator._key == "toxic_links"
    assert automator._kind == "int"

    # Direct value provided
    assert automator.automate({"toxic_links": 5}) == 5
    assert automator.automate({"toxic_links": "12"}) == 12
    assert automator.automate({"toxic_links": 8.9}) == 9
    assert automator.automate({"toxic_links": 0}) == 0


def test_field_146_context_fallbacks_and_defaults():
    automator = Field146Automator()

    # Direct context fallbacks
    assert automator.automate({"toxic_backlinks": 7}) == 7
    assert automator.automate({"spam_links": 4}) == 4

    # Backlinks context fallbacks: backlinks * 0.02
    assert automator.automate({}) == 0
    assert automator.automate({"backlinks": 100}) == 2
    assert automator.automate({"total_backlinks": 200}) == 4
    assert (
        automator.automate(
            {"inbound_links": [f"http://example.com/{i}" for i in range(50)]}
        )
        == 1
    )
    assert automator.automate({"toxic_links": None, "backlinks": 150}) == 3
    assert automator.automate({"toxic_links": "", "backlinks": 0}) == 0


def test_field_146_validation_and_scoring():
    automator = Field146Automator()

    # Valid integers
    valid, msg = automator.validate(5)
    assert valid and msg == ""

    valid, msg = automator.validate(0)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, 2.5, "5", None, [5], {"toxic": 5}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg or "int" in msg.lower()

    # Scoring
    assert automator.score(5) == 0.8
    assert automator.score(1) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 147: link_velocity (int)
# ---------------------------------------------------------------------------


def test_field_147_standard_contract_and_provided():
    automator = Field147Automator()
    assert automator.field_id == 147
    assert automator.name == "Field 147 Automator"
    assert automator.field_name == "field_147"
    assert automator._key == "link_velocity"
    assert automator._kind == "int"

    # Direct value provided
    assert automator.automate({"link_velocity": 15}) == 15
    assert automator.automate({"link_velocity": "20"}) == 20
    assert automator.automate({"link_velocity": 6.2}) == 6
    assert automator.automate({"link_velocity": 0}) == 0


def test_field_147_context_fallbacks_and_defaults():
    automator = Field147Automator()

    # Context fallbacks
    assert automator.automate({"backlink_velocity": 8}) == 8
    assert automator.automate({"monthly_new_links": 12}) == 12

    # Backlinks fallback: max(1, backlinks * 0.05) if bl_count > 0 else 5
    assert automator.automate({}) == 5
    assert automator.automate({"backlinks": 100}) == 5
    assert automator.automate({"total_backlinks": 40}) == 2
    assert (
        automator.automate(
            {"inbound_links": [f"http://example.com/{i}" for i in range(60)]}
        )
        == 3
    )
    assert automator.automate({"link_velocity": None, "backlinks": 80}) == 4
    assert automator.automate({"link_velocity": "", "backlinks": 0}) == 5


def test_field_147_validation_and_scoring():
    automator = Field147Automator()

    # Valid integers
    valid, msg = automator.validate(15)
    assert valid and msg == ""

    valid, msg = automator.validate(0)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, 7.8, "15", None, [15], {"velocity": 15}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg or "int" in msg.lower()

    # Scoring
    assert automator.score(15) == 0.8
    assert automator.score(1) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 148: domain_age (int)
# ---------------------------------------------------------------------------


def test_field_148_standard_contract_and_provided():
    automator = Field148Automator()
    assert automator.field_id == 148
    assert automator.name == "Field 148 Automator"
    assert automator.field_name == "field_148"
    assert automator._key == "domain_age"
    assert automator._kind == "int"

    # Direct value provided
    assert automator.automate({"domain_age": 7}) == 7
    assert automator.automate({"domain_age": "10"}) == 10
    assert automator.automate({"domain_age": 3.8}) == 4
    assert automator.automate({"domain_age": 0}) == 0


def test_field_148_context_fallbacks_and_defaults():
    automator = Field148Automator()

    # Context fallbacks
    assert automator.automate({"domain_age_years": 4}) == 4
    assert automator.automate({"age_years": 8}) == 8

    # Default fallback: 5
    assert automator.automate({}) == 5
    assert automator.automate({"domain_age": None}) == 5
    assert automator.automate({"domain_age": ""}) == 5


def test_field_148_validation_and_scoring():
    automator = Field148Automator()

    # Valid integers
    valid, msg = automator.validate(7)
    assert valid and msg == ""

    valid, msg = automator.validate(0)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, 3.14, "7", None, [7], {"age": 7}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg or "int" in msg.lower()

    # Scoring
    assert automator.score(7) == 0.8
    assert automator.score(1) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 149: domain_expiry (string)
# ---------------------------------------------------------------------------


def test_field_149_standard_contract_and_provided():
    automator = Field149Automator()
    assert automator.field_id == 149
    assert automator.name == "Field 149 Automator"
    assert automator.field_name == "field_149"
    assert automator._key == "domain_expiry"
    assert automator._kind == "string"

    # Direct value provided
    assert automator.automate({"domain_expiry": "2028-05-15"}) == "2028-05-15"
    assert automator.automate({"domain_expiry": "  2026-11-20  "}) == "2026-11-20"


def test_field_149_context_fallbacks_and_defaults():
    automator = Field149Automator()

    # Context fallbacks
    assert automator.automate({"expiry_date": "2029-01-01"}) == "2029-01-01"
    assert automator.automate({"domain_expiration": "2030-12-31"}) == "2030-12-31"

    # Default fallback: 2027-12-31
    assert automator.automate({}) == "2027-12-31"
    assert automator.automate({"domain_expiry": None}) == "2027-12-31"
    assert automator.automate({"domain_expiry": ""}) == "2027-12-31"


def test_field_149_validation_and_scoring():
    automator = Field149Automator()

    # Valid strings
    valid, msg = automator.validate("2028-05-15")
    assert valid and msg == ""

    valid, msg = automator.validate("short")
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, 2028, 2028.5, None, ["2028-05-15"], {"expiry": "2028"}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected string" in msg or "string" in msg.lower()

    # Scoring: 1.0 if len >= 6, else 0.4
    assert automator.score("2028-05-15") == 1.0
    assert automator.score("123456") == 1.0
    assert automator.score("short") == 0.4
    assert automator.score("") == 0.4


# ---------------------------------------------------------------------------
# Field 150: ssl_certificate (bool)
# ---------------------------------------------------------------------------


def test_field_150_standard_contract_and_provided():
    automator = Field150Automator()
    assert automator.field_id == 150
    assert automator.name == "Field 150 Automator"
    assert automator.field_name == "field_150"
    assert automator._key == "ssl_certificate"
    assert automator._kind == "bool"

    # Direct value provided
    assert automator.automate({"ssl_certificate": True}) is True
    assert automator.automate({"ssl_certificate": False}) is False
    assert automator.automate({"ssl_certificate": "true"}) is True
    assert automator.automate({"ssl_certificate": "false"}) is False
    assert automator.automate({"ssl_certificate": "1"}) is True
    assert automator.automate({"ssl_certificate": "0"}) is False


def test_field_150_context_fallbacks_and_defaults():
    automator = Field150Automator()

    # Context fallbacks
    assert automator.automate({"ssl_enabled": False}) is False
    assert automator.automate({"has_ssl": True}) is True
    assert automator.automate({"is_https": False}) is False

    # Default fallback: True
    assert automator.automate({}) is True
    assert automator.automate({"ssl_certificate": None}) is True
    assert automator.automate({"ssl_certificate": ""}) is True


def test_field_150_validation_and_scoring():
    automator = Field150Automator()

    # Valid bools
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    # Invalid types
    for invalid in [1, 0, 1.0, "true", "false", None, [True], {"ssl": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg or "bool" in msg.lower()

    # Scoring: 1.0 if True, else 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4
