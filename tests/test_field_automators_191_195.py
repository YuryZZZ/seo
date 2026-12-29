"""Tests for Field Automators 191 to 195.

Covers:
- Field191Automator (apple_touch_icon: bool)
- Field192Automator (manifest_json: bool)
- Field193Automator (browserconfig_xml: bool)
- Field194Automator (humans_txt: bool)
- Field195Automator (ads_txt: bool)
"""

import pytest

from src.automation.field_automators.field_191_automator import Field191Automator
from src.automation.field_automators.field_192_automator import Field192Automator
from src.automation.field_automators.field_193_automator import Field193Automator
from src.automation.field_automators.field_194_automator import Field194Automator
from src.automation.field_automators.field_195_automator import Field195Automator


# ---------------------------------------------------------------------------
# Field 191: apple_touch_icon (bool)
# ---------------------------------------------------------------------------


def test_field_191_standard_contract_and_provided():
    automator = Field191Automator()
    assert automator.field_id == 191
    assert automator.name == "Field 191 Automator"
    assert automator.field_name == "field_191"
    assert automator._key == "apple_touch_icon"
    assert automator._kind == "bool"

    # Direct values
    assert automator.automate({"apple_touch_icon": True}) is True
    assert automator.automate({"apple_touch_icon": False}) is False
    assert automator.automate({"apple_touch_icon": "true"}) is True
    assert automator.automate({"apple_touch_icon": "false"}) is False


def test_field_191_context_fallbacks_and_defaults():
    automator = Field191Automator()

    # Context aliases
    assert automator.automate({"has_apple_touch_icon": True}) is True
    assert automator.automate({"touch_icon": False}) is False
    assert automator.automate({"apple_icon": True}) is True

    # Fallbacks
    assert automator.automate({"apple_touch_icon_url": "https://example.com/apple-icon.png"}) is True
    assert automator.automate({"touch_icon_url": "https://example.com/icon.png"}) is True

    # HTML link inspection
    html = '<link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">'
    assert automator.automate({"content_html": html}) is True

    html_pre = '<link rel="apple-touch-icon-precomposed" href="/apple-touch-icon-precomposed.png">'
    assert automator.automate({"content_html": html_pre}) is True

    # Default fallback
    assert automator.automate({}) is True
    assert automator.automate({"apple_touch_icon": None}) is True
    assert automator.automate({"apple_touch_icon": ""}) is True


def test_field_191_validation_and_scoring():
    automator = Field191Automator()

    # Validation
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    for invalid in ["true", 1, 0, 1.0, None, [True], {"icon": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg

    # Scoring
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 192: manifest_json (bool)
# ---------------------------------------------------------------------------


def test_field_192_standard_contract_and_provided():
    automator = Field192Automator()
    assert automator.field_id == 192
    assert automator.name == "Field 192 Automator"
    assert automator.field_name == "field_192"
    assert automator._key == "manifest_json"
    assert automator._kind == "bool"

    # Direct values
    assert automator.automate({"manifest_json": True}) is True
    assert automator.automate({"manifest_json": False}) is False
    assert automator.automate({"manifest_json": "true"}) is True
    assert automator.automate({"manifest_json": "false"}) is False


def test_field_192_context_fallbacks_and_defaults():
    automator = Field192Automator()

    # Context aliases
    assert automator.automate({"has_manifest": True}) is True
    assert automator.automate({"web_manifest": False}) is False
    assert automator.automate({"manifest": True}) is True
    assert automator.automate({"has_web_manifest": False}) is False

    # Fallbacks
    assert automator.automate({"manifest_url": "https://example.com/site.webmanifest"}) is True
    assert automator.automate({"manifest_path": "/manifest.json"}) is True
    assert automator.automate({"pwa_manifest": {"name": "Test App"}}) is True

    # HTML link inspection
    html = '<link rel="manifest" href="/site.webmanifest">'
    assert automator.automate({"content_html": html}) is True

    # Default fallback
    assert automator.automate({}) is True
    assert automator.automate({"manifest_json": None}) is True
    assert automator.automate({"manifest_json": ""}) is True


def test_field_192_validation_and_scoring():
    automator = Field192Automator()

    # Validation
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    for invalid in ["false", 1, 0, 2.5, None, [False], {"manifest": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg

    # Scoring
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 193: browserconfig_xml (bool)
# ---------------------------------------------------------------------------


def test_field_193_standard_contract_and_provided():
    automator = Field193Automator()
    assert automator.field_id == 193
    assert automator.name == "Field 193 Automator"
    assert automator.field_name == "field_193"
    assert automator._key == "browserconfig_xml"
    assert automator._kind == "bool"

    # Direct values
    assert automator.automate({"browserconfig_xml": True}) is True
    assert automator.automate({"browserconfig_xml": False}) is False
    assert automator.automate({"browserconfig_xml": "1"}) is True
    assert automator.automate({"browserconfig_xml": "0"}) is False


def test_field_193_context_fallbacks_and_defaults():
    automator = Field193Automator()

    # Context aliases
    assert automator.automate({"browserconfig": True}) is True
    assert automator.automate({"has_browserconfig": False}) is False
    assert automator.automate({"has_browserconfig_xml": True}) is True
    assert automator.automate({"msapplication_config": False}) is False

    # Fallbacks
    assert automator.automate({"browserconfig_url": "https://example.com/browserconfig.xml"}) is True

    # HTML meta inspection
    html1 = '<meta name="msapplication-config" content="/browserconfig.xml">'
    assert automator.automate({"content_html": html1}) is True

    html2 = '<a href="/browserconfig.xml">Config</a>'
    assert automator.automate({"content_html": html2}) is True

    # Default fallback
    assert automator.automate({}) is True
    assert automator.automate({"browserconfig_xml": None}) is True
    assert automator.automate({"browserconfig_xml": ""}) is True


def test_field_193_validation_and_scoring():
    automator = Field193Automator()

    # Validation
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    for invalid in ["yes", 1, 0, 3.14, None, [True], {"config": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg

    # Scoring
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 194: humans_txt (bool)
# ---------------------------------------------------------------------------


def test_field_194_standard_contract_and_provided():
    automator = Field194Automator()
    assert automator.field_id == 194
    assert automator.name == "Field 194 Automator"
    assert automator.field_name == "field_194"
    assert automator._key == "humans_txt"
    assert automator._kind == "bool"

    # Direct values
    assert automator.automate({"humans_txt": True}) is True
    assert automator.automate({"humans_txt": False}) is False
    assert automator.automate({"humans_txt": "yes"}) is True
    assert automator.automate({"humans_txt": "no"}) is False


def test_field_194_context_fallbacks_and_defaults():
    automator = Field194Automator()

    # Context aliases
    assert automator.automate({"has_humans_txt": True}) is True
    assert automator.automate({"humans_exists": False}) is False
    assert automator.automate({"humans": True}) is True

    # Fallbacks
    assert automator.automate({"humans_content": "/* TEAM */"}) is True
    assert automator.automate({"humans_url": "https://example.com/humans.txt"}) is True

    # HTML link inspection
    html1 = '<link rel="author" href="humans.txt">'
    assert automator.automate({"content_html": html1}) is True

    html2 = '<p>Check humans.txt for contributors</p>'
    assert automator.automate({"content_html": html2}) is True

    # Default fallback
    assert automator.automate({}) is True
    assert automator.automate({"humans_txt": None}) is True
    assert automator.automate({"humans_txt": ""}) is True


def test_field_194_validation_and_scoring():
    automator = Field194Automator()

    # Validation
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    for invalid in ["no", 1, 0, None, [False], {"humans": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg

    # Scoring
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 195: ads_txt (bool)
# ---------------------------------------------------------------------------


def test_field_195_standard_contract_and_provided():
    automator = Field195Automator()
    assert automator.field_id == 195
    assert automator.name == "Field 195 Automator"
    assert automator.field_name == "field_195"
    assert automator._key == "ads_txt"
    assert automator._kind == "bool"

    # Direct values
    assert automator.automate({"ads_txt": True}) is True
    assert automator.automate({"ads_txt": False}) is False
    assert automator.automate({"ads_txt": "on"}) is True
    assert automator.automate({"ads_txt": "off"}) is False


def test_field_195_context_fallbacks_and_defaults():
    automator = Field195Automator()

    # Context aliases
    assert automator.automate({"has_ads_txt": True}) is True
    assert automator.automate({"ads_exists": False}) is False
    assert automator.automate({"ads": True}) is True
    assert automator.automate({"app_ads_txt": False}) is False

    # Fallbacks
    assert automator.automate({"ads_content": "google.com, pub-0000000000000000, DIRECT, f08c47fec0942fa0"}) is True
    assert automator.automate({"ads_url": "https://example.com/ads.txt"}) is True

    # HTML / text inspection
    html = '<p>Verified with ads.txt</p>'
    assert automator.automate({"content_html": html}) is True

    # Default fallback
    assert automator.automate({}) is True
    assert automator.automate({"ads_txt": None}) is True
    assert automator.automate({"ads_txt": ""}) is True


def test_field_195_validation_and_scoring():
    automator = Field195Automator()

    # Validation
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    for invalid in ["true", 1, 0, 4.0, None, [True], {"ads": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg

    # Scoring
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4
