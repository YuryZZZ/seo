"""Tests for Field Automators 156 to 160.

Covers:
- Field156Automator (plugin_count: int)
- Field157Automator (js_errors: int)
- Field158Automator (css_errors: int)
- Field159Automator (html_errors: int)
- Field160Automator (w3c_validation: bool)
"""

import pytest

from src.automation.field_automators.field_156_automator import Field156Automator
from src.automation.field_automators.field_157_automator import Field157Automator
from src.automation.field_automators.field_158_automator import Field158Automator
from src.automation.field_automators.field_159_automator import Field159Automator
from src.automation.field_automators.field_160_automator import Field160Automator


# ---------------------------------------------------------------------------
# Field 156: plugin_count (int)
# ---------------------------------------------------------------------------


def test_field_156_standard_contract_and_provided():
    automator = Field156Automator()
    assert automator.field_id == 156
    assert automator.name == "Field 156 Automator"
    assert automator.field_name == "field_156"
    assert automator._key == "plugin_count"
    assert automator._kind == "int"

    # Direct value provided
    assert automator.automate({"plugin_count": 15}) == 15
    assert automator.automate({"plugin_count": "20"}) == 20


def test_field_156_context_fallbacks_and_defaults():
    automator = Field156Automator()

    # Context fallbacks: plugins_count, active_plugins, plugins (list, tuple, dict, int)
    assert automator.automate({"plugins_count": 8}) == 8
    assert automator.automate({"active_plugins": ["yoast", "elementor", "acf"]}) == 3
    assert automator.automate({"plugins": ("plugin1", "plugin2")}) == 2
    assert automator.automate({"plugins": {"p1": True, "p2": True, "p3": False}}) == 3
    assert automator.automate({"plugins": 5}) == 5

    # Default fallback: 12
    assert automator.automate({}) == 12
    assert automator.automate({"plugin_count": None}) == 12
    assert automator.automate({"plugin_count": ""}) == 12


def test_field_156_validation_and_scoring():
    automator = Field156Automator()

    # Valid ints
    valid, msg = automator.validate(12)
    assert valid and msg == ""

    valid, msg = automator.validate(0)
    assert valid and msg == ""

    # Invalid types (booleans, strings, floats, lists, dicts, None)
    for invalid in [True, False, "12", 12.5, None, [12], {"count": 12}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg

    # Scoring: 0.8 if != 0, else 0.3
    assert automator.score(12) == 0.8
    assert automator.score(1) == 0.8
    assert automator.score(0) == 0.3


# ---------------------------------------------------------------------------
# Field 157: js_errors (int)
# ---------------------------------------------------------------------------


def test_field_157_standard_contract_and_provided():
    automator = Field157Automator()
    assert automator.field_id == 157
    assert automator.name == "Field 157 Automator"
    assert automator.field_name == "field_157"
    assert automator._key == "js_errors"
    assert automator._kind == "int"

    # Direct value provided
    assert automator.automate({"js_errors": 2}) == 2
    assert automator.automate({"js_errors": "4"}) == 4


def test_field_157_context_fallbacks_and_defaults():
    automator = Field157Automator()

    # Context fallbacks: javascript_errors, console_errors, script_errors (list, tuple, int)
    assert automator.automate({"javascript_errors": 3}) == 3
    assert automator.automate({"console_errors": ["TypeError: undefined", "SyntaxError: unexpected token"]}) == 2
    assert automator.automate({"script_errors": ("Error1",)}) == 1

    # Default fallback: 0
    assert automator.automate({}) == 0
    assert automator.automate({"js_errors": None}) == 0
    assert automator.automate({"js_errors": ""}) == 0


def test_field_157_validation_and_scoring():
    automator = Field157Automator()

    # Valid ints
    valid, msg = automator.validate(0)
    assert valid and msg == ""

    valid, msg = automator.validate(5)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, "0", 0.0, None, [0], {"errors": 0}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg

    # Scoring: 0.8 if != 0, else 0.3
    assert automator.score(2) == 0.8
    assert automator.score(0) == 0.3


# ---------------------------------------------------------------------------
# Field 158: css_errors (int)
# ---------------------------------------------------------------------------


def test_field_158_standard_contract_and_provided():
    automator = Field158Automator()
    assert automator.field_id == 158
    assert automator.name == "Field 158 Automator"
    assert automator.field_name == "field_158"
    assert automator._key == "css_errors"
    assert automator._kind == "int"

    # Direct value provided
    assert automator.automate({"css_errors": 1}) == 1
    assert automator.automate({"css_errors": "3"}) == 3


def test_field_158_context_fallbacks_and_defaults():
    automator = Field158Automator()

    # Context fallbacks: stylesheet_errors, style_errors (list, tuple, int)
    assert automator.automate({"stylesheet_errors": 2}) == 2
    assert automator.automate({"style_errors": ["Invalid CSS rule", "Parse error"]}) == 2
    assert automator.automate({"style_errors": ("rule error",)}) == 1

    # Default fallback: 0
    assert automator.automate({}) == 0
    assert automator.automate({"css_errors": None}) == 0
    assert automator.automate({"css_errors": ""}) == 0


def test_field_158_validation_and_scoring():
    automator = Field158Automator()

    # Valid ints
    valid, msg = automator.validate(0)
    assert valid and msg == ""

    valid, msg = automator.validate(1)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, "1", 1.0, None, [1], {"errors": 1}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg

    # Scoring: 0.8 if != 0, else 0.3
    assert automator.score(1) == 0.8
    assert automator.score(0) == 0.3


# ---------------------------------------------------------------------------
# Field 159: html_errors (int)
# ---------------------------------------------------------------------------


def test_field_159_standard_contract_and_provided():
    automator = Field159Automator()
    assert automator.field_id == 159
    assert automator.name == "Field 159 Automator"
    assert automator.field_name == "field_159"
    assert automator._key == "html_errors"
    assert automator._kind == "int"

    # Direct value provided
    assert automator.automate({"html_errors": 5}) == 5
    assert automator.automate({"html_errors": "0"}) == 0


def test_field_159_context_fallbacks_and_defaults():
    automator = Field159Automator()

    # Context fallbacks: dom_errors, markup_errors, w3c_errors (list, tuple, int)
    assert automator.automate({"dom_errors": 1}) == 1
    assert automator.automate({"markup_errors": ["Unclosed div", "Missing alt"]}) == 2
    assert automator.automate({"w3c_errors": ("Warning 1", "Error 2")}) == 2

    # Default fallback: 0
    assert automator.automate({}) == 0
    assert automator.automate({"html_errors": None}) == 0
    assert automator.automate({"html_errors": ""}) == 0


def test_field_159_validation_and_scoring():
    automator = Field159Automator()

    # Valid ints
    valid, msg = automator.validate(0)
    assert valid and msg == ""

    valid, msg = automator.validate(3)
    assert valid and msg == ""

    # Invalid types
    for invalid in [True, False, "0", 0.0, None, [0], {"errors": 0}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected int" in msg

    # Scoring: 0.8 if != 0, else 0.3
    assert automator.score(3) == 0.8
    assert automator.score(0) == 0.3


# ---------------------------------------------------------------------------
# Field 160: w3c_validation (bool)
# ---------------------------------------------------------------------------


def test_field_160_standard_contract_and_provided():
    automator = Field160Automator()
    assert automator.field_id == 160
    assert automator.name == "Field 160 Automator"
    assert automator.field_name == "field_160"
    assert automator._key == "w3c_validation"
    assert automator._kind == "bool"

    # Direct value provided
    assert automator.automate({"w3c_validation": True}) is True
    assert automator.automate({"w3c_validation": False}) is False
    assert automator.automate({"w3c_validation": "true"}) is True
    assert automator.automate({"w3c_validation": "false"}) is False


def test_field_160_context_fallbacks_and_defaults():
    automator = Field160Automator()

    # Context fallbacks: w3c_valid, html_valid, w3c_compliant
    assert automator.automate({"w3c_valid": True}) is True
    assert automator.automate({"html_valid": False}) is False
    assert automator.automate({"w3c_compliant": "yes"}) is True

    # Inferred from html_errors / w3c_errors
    assert automator.automate({"html_errors": 0}) is True
    assert automator.automate({"html_errors": 4}) is False
    assert automator.automate({"w3c_errors": 0}) is True
    assert automator.automate({"w3c_errors": 2}) is False

    # Default fallback: True
    assert automator.automate({}) is True
    assert automator.automate({"w3c_validation": None}) is True
    assert automator.automate({"w3c_validation": ""}) is True


def test_field_160_validation_and_scoring():
    automator = Field160Automator()

    # Valid bools
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    # Invalid types
    for invalid in [0, 1, "true", "false", 1.0, None, [True], {"valid": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg

    # Scoring: 1.0 if True, else 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4
