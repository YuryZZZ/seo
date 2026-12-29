"""Tests for Field Automators 171 to 175.

Covers:
- Field171Automator (amp_validation: bool)
- Field172Automator (pwa_status: bool)
- Field173Automator (mobile_viewport: bool)
- Field174Automator (touch_targets: int)
- Field175Automator (font_sizes: int)
"""

import pytest

from src.automation.field_automators.field_171_automator import Field171Automator
from src.automation.field_automators.field_172_automator import Field172Automator
from src.automation.field_automators.field_173_automator import Field173Automator
from src.automation.field_automators.field_174_automator import Field174Automator
from src.automation.field_automators.field_175_automator import Field175Automator


# ---------------------------------------------------------------------------
# Field 171: amp_validation (bool)
# ---------------------------------------------------------------------------


def test_field_171_standard_contract_and_provided():
    automator = Field171Automator()
    assert automator.field_id == 171
    assert automator.name == "Field 171 Automator"
    assert automator.field_name == "field_171"
    assert automator._key == "amp_validation"
    assert automator._kind == "bool"

    # Direct value provided
    assert automator.automate({"amp_validation": True}) is True
    assert automator.automate({"amp_validation": False}) is False
    assert automator.automate({"amp_validation": "yes"}) is True
    assert automator.automate({"amp_validation": "0"}) is False


def test_field_171_context_fallbacks_and_defaults():
    automator = Field171Automator()

    # Context fallbacks: amp_valid, has_amp, amp_enabled, is_amp
    assert automator.automate({"amp_valid": True}) is True
    assert automator.automate({"has_amp": False}) is False
    assert automator.automate({"amp_enabled": "true"}) is True
    assert automator.automate({"is_amp": True}) is True

    # Inferred from content_html: amp-custom or amphtml
    assert automator.automate({"post_content": "<style amp-custom>body{margin:0;}</style>"}) is True
    assert automator.automate({"content": '<link rel="amphtml" href="https://example.com/amp" />'}) is True

    # Default fallback: False
    assert automator.automate({}) is False
    assert automator.automate({"amp_validation": None}) is False
    assert automator.automate({"amp_validation": ""}) is False


def test_field_171_validation_and_scoring():
    automator = Field171Automator()

    # Valid bools
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    # Invalid types (ints, floats, strings, lists, dicts, None)
    for invalid in [0, 1, "True", 1.0, None, [True], {"amp": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg

    # Scoring: 1.0 if True, else 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 172: pwa_status (bool)
# ---------------------------------------------------------------------------


def test_field_172_standard_contract_and_provided():
    automator = Field172Automator()
    assert automator.field_id == 172
    assert automator.name == "Field 172 Automator"
    assert automator.field_name == "field_172"
    assert automator._key == "pwa_status"
    assert automator._kind == "bool"

    # Direct value provided
    assert automator.automate({"pwa_status": True}) is True
    assert automator.automate({"pwa_status": False}) is False
    assert automator.automate({"pwa_status": "true"}) is True
    assert automator.automate({"pwa_status": "no"}) is False


def test_field_172_context_fallbacks_and_defaults():
    automator = Field172Automator()

    # Context fallbacks: is_pwa, has_pwa, pwa_enabled, manifest_exists, service_worker
    assert automator.automate({"is_pwa": True}) is True
    assert automator.automate({"has_pwa": False}) is False
    assert automator.automate({"pwa_enabled": "1"}) is True
    assert automator.automate({"manifest_exists": True}) is True
    assert automator.automate({"service_worker": True}) is True

    # Inferred from manifest_json or content_html serviceWorker
    assert automator.automate({"manifest_json": True}) is True
    assert automator.automate({"content": "<script>navigator.serviceWorker.register('/sw.js');</script>"}) is True

    # Default fallback: False
    assert automator.automate({}) is False
    assert automator.automate({"pwa_status": None}) is False
    assert automator.automate({"pwa_status": ""}) is False


def test_field_172_validation_and_scoring():
    automator = Field172Automator()

    # Valid bools
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    # Invalid types
    for invalid in [0, 1, "true", None, [False], {"pwa": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg

    # Scoring: 1.0 if True, else 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 173: mobile_viewport (bool)
# ---------------------------------------------------------------------------


def test_field_173_standard_contract_and_provided():
    automator = Field173Automator()
    assert automator.field_id == 173
    assert automator.name == "Field 173 Automator"
    assert automator.field_name == "field_173"
    assert automator._key == "mobile_viewport"
    assert automator._kind == "bool"

    # Direct value provided
    assert automator.automate({"mobile_viewport": True}) is True
    assert automator.automate({"mobile_viewport": False}) is False
    assert automator.automate({"mobile_viewport": "yes"}) is True


def test_field_173_context_fallbacks_and_defaults():
    automator = Field173Automator()

    # Context fallbacks: has_viewport, viewport_tag, responsive_viewport, viewport
    assert automator.automate({"has_viewport": True}) is True
    assert automator.automate({"viewport_tag": False}) is False
    assert automator.automate({"responsive_viewport": "1"}) is True
    assert automator.automate({"viewport": True}) is True

    # Inferred from content_html: name="viewport"
    assert automator.automate({"post_content": '<meta name="viewport" content="width=device-width, initial-scale=1.0">'}) is True
    assert automator.automate({"post_content": "<meta name='viewport' content='width=device-width'>" }) is True

    # Default fallback: True
    assert automator.automate({}) is True
    assert automator.automate({"mobile_viewport": None}) is True
    assert automator.automate({"mobile_viewport": ""}) is True


def test_field_173_validation_and_scoring():
    automator = Field173Automator()

    # Valid bools
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    # Invalid types
    for invalid in [0, 1, "true", 2.5, None, [True], {"viewport": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg

    # Scoring: 1.0 if True, else 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 174: touch_targets (int)
# ---------------------------------------------------------------------------


def test_field_174_standard_contract_and_provided():
    automator = Field174Automator()
    assert automator.field_id == 174
    assert automator.name == "Field 174 Automator"
    assert automator.field_name == "field_174"
    assert automator._key == "touch_targets"
    assert automator._kind == "int"

    # Direct value provided
    assert automator.automate({"touch_targets": 50}) == 50
    assert automator.automate({"touch_targets": "44"}) == 44


def test_field_174_context_fallbacks_and_defaults():
    automator = Field174Automator()

    # Context fallbacks: touch_target_score, touch_target_size, touch_targets_passing, touch_target_count (list, tuple, dict, int)
    assert automator.automate({"touch_target_score": 95}) == 95
    assert automator.automate({"touch_target_size": 48}) == 48
    assert automator.automate({"touch_targets_passing": ["btn-1", "btn-2", "nav-link"]}) == 3
    assert automator.automate({"touch_target_count": ("btnA", "btnB")}) == 2
    assert automator.automate({"touch_targets_passing": {"btn1": True, "btn2": True}}) == 2

    # Default fallback: 48
    assert automator.automate({}) == 48
    assert automator.automate({"touch_targets": None}) == 48
    assert automator.automate({"touch_targets": ""}) == 48


def test_field_174_validation_and_scoring():
    automator = Field174Automator()

    # Valid ints
    valid, msg = automator.validate(48)
    assert valid and msg == ""

    valid, msg = automator.validate(0)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, "48", 48.0, None, [48], {"targets": 48}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg

    # Scoring: 0.8 if != 0, else 0.3
    assert automator.score(48) == 0.8
    assert automator.score(10) == 0.8
    assert automator.score(0) == 0.3


# ---------------------------------------------------------------------------
# Field 175: font_sizes (int)
# ---------------------------------------------------------------------------


def test_field_175_standard_contract_and_provided():
    automator = Field175Automator()
    assert automator.field_id == 175
    assert automator.name == "Field 175 Automator"
    assert automator.field_name == "field_175"
    assert automator._key == "font_sizes"
    assert automator._kind == "int"

    # Direct value provided
    assert automator.automate({"font_sizes": 18}) == 18
    assert automator.automate({"font_sizes": "16"}) == 16


def test_field_175_context_fallbacks_and_defaults():
    automator = Field175Automator()

    # Context fallbacks: base_font_size, legible_font_sizes, font_size_px, min_font_size (list, tuple, dict, int)
    assert automator.automate({"base_font_size": 16}) == 16
    assert automator.automate({"legible_font_sizes": ["16px", "14px", "20px"]}) == 3
    assert automator.automate({"font_size_px": 14}) == 14
    assert automator.automate({"min_font_size": 12}) == 12
    assert automator.automate({"legible_font_sizes": {"p": "16px", "h1": "32px"}}) == 2

    # Default fallback: 16
    assert automator.automate({}) == 16
    assert automator.automate({"font_sizes": None}) == 16
    assert automator.automate({"font_sizes": ""}) == 16


def test_field_175_validation_and_scoring():
    automator = Field175Automator()

    # Valid ints
    valid, msg = automator.validate(16)
    assert valid and msg == ""

    valid, msg = automator.validate(0)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, "16", 16.5, None, [16], {"size": 16}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg

    # Scoring: 0.8 if != 0, else 0.3
    assert automator.score(16) == 0.8
    assert automator.score(1) == 0.8
    assert automator.score(0) == 0.3
