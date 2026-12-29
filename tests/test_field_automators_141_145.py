"""Tests for Field Automators 141 to 145.

Covers:
- Field141Automator (anchor_text_exact: int)
- Field142Automator (anchor_text_partial: int)
- Field143Automator (anchor_text_branded: int)
- Field144Automator (anchor_text_naked: int)
- Field145Automator (anchor_text_generic: int)
"""

import pytest

from src.automation.field_automators.field_141_automator import Field141Automator
from src.automation.field_automators.field_142_automator import Field142Automator
from src.automation.field_automators.field_143_automator import Field143Automator
from src.automation.field_automators.field_144_automator import Field144Automator
from src.automation.field_automators.field_145_automator import Field145Automator


# ---------------------------------------------------------------------------
# Field 141: anchor_text_exact (int)
# ---------------------------------------------------------------------------


def test_field_141_standard_contract_and_provided():
    automator = Field141Automator()
    assert automator.field_id == 141
    assert automator.name == "Field 141 Automator"
    assert automator.field_name == "field_141"
    assert automator._key == "anchor_text_exact"

    # Direct value provided
    assert automator.automate({"anchor_text_exact": 8}) == 8
    assert automator.automate({"anchor_text_exact": "24"}) == 24
    assert automator.automate({"anchor_text_exact": 0}) == 0


def test_field_141_context_fallbacks_and_defaults():
    automator = Field141Automator()

    # Context fallbacks: backlinks * 0.10
    assert automator.automate({}) == 0
    assert automator.automate({"backlinks": 100}) == 10
    assert automator.automate({"total_backlinks": 50}) == 5
    assert (
        automator.automate(
            {"inbound_links": [f"http://example.com/{i}" for i in range(20)]}
        )
        == 2
    )
    assert automator.automate({"anchor_text_exact": None, "backlinks": 40}) == 4
    assert automator.automate({"anchor_text_exact": "", "backlinks": 0}) == 0


def test_field_141_validation_and_scoring():
    automator = Field141Automator()

    # Valid integers
    valid, msg = automator.validate(12)
    assert valid and msg == ""

    valid, msg = automator.validate(0)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, 12.5, "12", None, [12], {"exact": 12}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg or "int" in msg.lower()

    # Scoring
    assert automator.score(15) == 0.8
    assert automator.score(1) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 142: anchor_text_partial (int)
# ---------------------------------------------------------------------------


def test_field_142_standard_contract_and_provided():
    automator = Field142Automator()
    assert automator.field_id == 142
    assert automator.name == "Field 142 Automator"
    assert automator.field_name == "field_142"
    assert automator._key == "anchor_text_partial"

    # Direct value provided
    assert automator.automate({"anchor_text_partial": 14}) == 14
    assert automator.automate({"anchor_text_partial": "35"}) == 35
    assert automator.automate({"anchor_text_partial": 0}) == 0


def test_field_142_context_fallbacks_and_defaults():
    automator = Field142Automator()

    # Context fallbacks: backlinks * 0.25
    assert automator.automate({}) == 0
    assert automator.automate({"backlinks": 100}) == 25
    assert automator.automate({"total_backlinks": 40}) == 10
    assert (
        automator.automate(
            {"inbound_links": [f"http://example.com/{i}" for i in range(20)]}
        )
        == 5
    )
    assert automator.automate({"anchor_text_partial": None, "backlinks": 60}) == 15
    assert automator.automate({"anchor_text_partial": "", "backlinks": 0}) == 0


def test_field_142_validation_and_scoring():
    automator = Field142Automator()

    # Valid integers
    valid, msg = automator.validate(20)
    assert valid and msg == ""

    valid, msg = automator.validate(0)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, 20.3, "20", None, [20], {"partial": 20}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg or "int" in msg.lower()

    # Scoring
    assert automator.score(25) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 143: anchor_text_branded (int)
# ---------------------------------------------------------------------------


def test_field_143_standard_contract_and_provided():
    automator = Field143Automator()
    assert automator.field_id == 143
    assert automator.name == "Field 143 Automator"
    assert automator.field_name == "field_143"
    assert automator._key == "anchor_text_branded"

    # Direct value provided
    assert automator.automate({"anchor_text_branded": 22}) == 22
    assert automator.automate({"anchor_text_branded": "55"}) == 55
    assert automator.automate({"anchor_text_branded": 0}) == 0


def test_field_143_context_fallbacks_and_defaults():
    automator = Field143Automator()

    # Context fallbacks: backlinks * 0.40
    assert automator.automate({}) == 0
    assert automator.automate({"backlinks": 100}) == 40
    assert automator.automate({"total_backlinks": 50}) == 20
    assert (
        automator.automate(
            {"inbound_links": [f"http://example.com/{i}" for i in range(20)]}
        )
        == 8
    )
    assert automator.automate({"anchor_text_branded": None, "backlinks": 80}) == 32
    assert automator.automate({"anchor_text_branded": "", "backlinks": 0}) == 0


def test_field_143_validation_and_scoring():
    automator = Field143Automator()

    # Valid integers
    valid, msg = automator.validate(30)
    assert valid and msg == ""

    valid, msg = automator.validate(0)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, 30.1, "30", None, [30], {"branded": 30}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg or "int" in msg.lower()

    # Scoring
    assert automator.score(35) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 144: anchor_text_naked (int)
# ---------------------------------------------------------------------------


def test_field_144_standard_contract_and_provided():
    automator = Field144Automator()
    assert automator.field_id == 144
    assert automator.name == "Field 144 Automator"
    assert automator.field_name == "field_144"
    assert automator._key == "anchor_text_naked"

    # Direct value provided
    assert automator.automate({"anchor_text_naked": 9}) == 9
    assert automator.automate({"anchor_text_naked": "27"}) == 27
    assert automator.automate({"anchor_text_naked": 0}) == 0


def test_field_144_context_fallbacks_and_defaults():
    automator = Field144Automator()

    # Context fallbacks: backlinks * 0.15
    assert automator.automate({}) == 0
    assert automator.automate({"backlinks": 100}) == 15
    assert automator.automate({"total_backlinks": 40}) == 6
    assert (
        automator.automate(
            {"inbound_links": [f"http://example.com/{i}" for i in range(20)]}
        )
        == 3
    )
    assert automator.automate({"anchor_text_naked": None, "backlinks": 60}) == 9
    assert automator.automate({"anchor_text_naked": "", "backlinks": 0}) == 0


def test_field_144_validation_and_scoring():
    automator = Field144Automator()

    # Valid integers
    valid, msg = automator.validate(14)
    assert valid and msg == ""

    valid, msg = automator.validate(0)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, 14.7, "14", None, [14], {"naked": 14}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg or "int" in msg.lower()

    # Scoring
    assert automator.score(18) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3


# ---------------------------------------------------------------------------
# Field 145: anchor_text_generic (int)
# ---------------------------------------------------------------------------


def test_field_145_standard_contract_and_provided():
    automator = Field145Automator()
    assert automator.field_id == 145
    assert automator.name == "Field 145 Automator"
    assert automator.field_name == "field_145"
    assert automator._key == "anchor_text_generic"

    # Direct value provided
    assert automator.automate({"anchor_text_generic": 6}) == 6
    assert automator.automate({"anchor_text_generic": "18"}) == 18
    assert automator.automate({"anchor_text_generic": 0}) == 0


def test_field_145_context_fallbacks_and_defaults():
    automator = Field145Automator()

    # Context fallbacks: backlinks * 0.10
    assert automator.automate({}) == 0
    assert automator.automate({"backlinks": 100}) == 10
    assert automator.automate({"total_backlinks": 50}) == 5
    assert (
        automator.automate(
            {"inbound_links": [f"http://example.com/{i}" for i in range(20)]}
        )
        == 2
    )
    assert automator.automate({"anchor_text_generic": None, "backlinks": 80}) == 8
    assert automator.automate({"anchor_text_generic": "", "backlinks": 0}) == 0


def test_field_145_validation_and_scoring():
    automator = Field145Automator()

    # Valid integers
    valid, msg = automator.validate(11)
    assert valid and msg == ""

    valid, msg = automator.validate(0)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, 11.2, "11", None, [11], {"generic": 11}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg or "int" in msg.lower()

    # Scoring
    assert automator.score(10) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.3
