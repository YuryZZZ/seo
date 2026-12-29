"""Tests for Field Automators 186 to 190.

Covers:
- Field186Automator (robots_txt: bool)
- Field187Automator (sitemap_xml: bool)
- Field188Automator (rss_feed: bool)
- Field189Automator (atom_feed: bool)
- Field190Automator (favicon: bool)
"""

import pytest

from src.automation.field_automators.field_186_automator import Field186Automator
from src.automation.field_automators.field_187_automator import Field187Automator
from src.automation.field_automators.field_188_automator import Field188Automator
from src.automation.field_automators.field_189_automator import Field189Automator
from src.automation.field_automators.field_190_automator import Field190Automator


# ---------------------------------------------------------------------------
# Field 186: robots_txt (bool)
# ---------------------------------------------------------------------------


def test_field_186_standard_contract_and_provided():
    automator = Field186Automator()
    assert automator.field_id == 186
    assert automator.name == "Field 186 Automator"
    assert automator.field_name == "field_186"
    assert automator._key == "robots_txt"
    assert automator._kind == "bool"

    # Direct values
    assert automator.automate({"robots_txt": True}) is True
    assert automator.automate({"robots_txt": False}) is False
    assert automator.automate({"robots_txt": "true"}) is True
    assert automator.automate({"robots_txt": "false"}) is False


def test_field_186_context_fallbacks_and_defaults():
    automator = Field186Automator()

    # Context aliases
    assert automator.automate({"has_robots_txt": True}) is True
    assert automator.automate({"robots_exists": False}) is False
    assert automator.automate({"has_robots": True}) is True
    assert automator.automate({"robots": True}) is True

    # Fallback to robots_content or robots_url
    assert automator.automate({"robots_content": "User-agent: *\nDisallow:"}) is True
    assert automator.automate({"robots_url": "https://example.com/robots.txt"}) is True

    # Fallback in HTML
    assert automator.automate({"content_html": "<p>See our robots.txt</p>"}) is True

    # Default fallback
    assert automator.automate({}) is True
    assert automator.automate({"robots_txt": None}) is True
    assert automator.automate({"robots_txt": ""}) is True


def test_field_186_validation_and_scoring():
    automator = Field186Automator()

    # Validation
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    for invalid in ["true", 1, 0, 1.0, None, [True], {"robots": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg

    # Scoring
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 187: sitemap_xml (bool)
# ---------------------------------------------------------------------------


def test_field_187_standard_contract_and_provided():
    automator = Field187Automator()
    assert automator.field_id == 187
    assert automator.name == "Field 187 Automator"
    assert automator.field_name == "field_187"
    assert automator._key == "sitemap_xml"
    assert automator._kind == "bool"

    # Direct values
    assert automator.automate({"sitemap_xml": True}) is True
    assert automator.automate({"sitemap_xml": False}) is False
    assert automator.automate({"sitemap_xml": "true"}) is True
    assert automator.automate({"sitemap_xml": "false"}) is False


def test_field_187_context_fallbacks_and_defaults():
    automator = Field187Automator()

    # Context aliases
    assert automator.automate({"has_sitemap": True}) is True
    assert automator.automate({"sitemap_exists": False}) is False
    assert automator.automate({"sitemap": True}) is True
    assert automator.automate({"has_sitemap_xml": False}) is False

    # Fallbacks
    assert automator.automate({"sitemap_url": "https://example.com/sitemap.xml"}) is True
    assert automator.automate({"sitemaps": ["https://example.com/sitemap.xml"]}) is True
    assert automator.automate({"robots_content": "Sitemap: https://example.com/sitemap.xml"}) is True
    assert automator.automate({"content_html": "<a href='/sitemap.xml'>Sitemap</a>"}) is True

    # Default fallback
    assert automator.automate({}) is True
    assert automator.automate({"sitemap_xml": None}) is True
    assert automator.automate({"sitemap_xml": ""}) is True


def test_field_187_validation_and_scoring():
    automator = Field187Automator()

    # Validation
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    for invalid in ["false", 1, 0, 2.5, None, [False], {"sitemap": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg

    # Scoring
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 188: rss_feed (bool)
# ---------------------------------------------------------------------------


def test_field_188_standard_contract_and_provided():
    automator = Field188Automator()
    assert automator.field_id == 188
    assert automator.name == "Field 188 Automator"
    assert automator.field_name == "field_188"
    assert automator._key == "rss_feed"
    assert automator._kind == "bool"

    # Direct values
    assert automator.automate({"rss_feed": True}) is True
    assert automator.automate({"rss_feed": False}) is False
    assert automator.automate({"rss_feed": "1"}) is True
    assert automator.automate({"rss_feed": "0"}) is False


def test_field_188_context_fallbacks_and_defaults():
    automator = Field188Automator()

    # Context aliases
    assert automator.automate({"has_rss": True}) is True
    assert automator.automate({"has_rss_feed": False}) is False
    assert automator.automate({"rss": True}) is True
    assert automator.automate({"feed_rss": False}) is False

    # Fallbacks
    assert automator.automate({"rss_url": "https://example.com/rss.xml"}) is True
    assert automator.automate({"feed_url": "https://example.com/feed"}) is True

    # HTML link inspection
    html1 = '<link rel="alternate" type="application/rss+xml" title="RSS" href="/rss.xml">'
    assert automator.automate({"content_html": html1}) is True

    html2 = '<link href="/feed.rss" rel="alternate" type=\'application/rss+xml\'>'
    assert automator.automate({"content_html": html2}) is True

    # Default fallback
    assert automator.automate({}) is True
    assert automator.automate({"rss_feed": None}) is True
    assert automator.automate({"rss_feed": ""}) is True


def test_field_188_validation_and_scoring():
    automator = Field188Automator()

    # Validation
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    for invalid in ["yes", 1, 0, 3.14, None, [True], {"rss": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg

    # Scoring
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 189: atom_feed (bool)
# ---------------------------------------------------------------------------


def test_field_189_standard_contract_and_provided():
    automator = Field189Automator()
    assert automator.field_id == 189
    assert automator.name == "Field 189 Automator"
    assert automator.field_name == "field_189"
    assert automator._key == "atom_feed"
    assert automator._kind == "bool"

    # Direct values
    assert automator.automate({"atom_feed": True}) is True
    assert automator.automate({"atom_feed": False}) is False
    assert automator.automate({"atom_feed": "yes"}) is True
    assert automator.automate({"atom_feed": "no"}) is False


def test_field_189_context_fallbacks_and_defaults():
    automator = Field189Automator()

    # Context aliases
    assert automator.automate({"has_atom": True}) is True
    assert automator.automate({"has_atom_feed": False}) is False
    assert automator.automate({"atom": True}) is True
    assert automator.automate({"feed_atom": False}) is False

    # Fallbacks
    assert automator.automate({"atom_url": "https://example.com/atom.xml"}) is True

    # HTML link inspection
    html1 = '<link rel="alternate" type="application/atom+xml" title="Atom" href="/atom.xml">'
    assert automator.automate({"content_html": html1}) is True

    html2 = '<link href="/atom.xml" rel="alternate" type=\'application/atom+xml\'>'
    assert automator.automate({"content_html": html2}) is True

    # Default fallback
    assert automator.automate({}) is True
    assert automator.automate({"atom_feed": None}) is True
    assert automator.automate({"atom_feed": ""}) is True


def test_field_189_validation_and_scoring():
    automator = Field189Automator()

    # Validation
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    for invalid in ["no", 1, 0, None, [False], {"atom": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg

    # Scoring
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 190: favicon (bool)
# ---------------------------------------------------------------------------


def test_field_190_standard_contract_and_provided():
    automator = Field190Automator()
    assert automator.field_id == 190
    assert automator.name == "Field 190 Automator"
    assert automator.field_name == "field_190"
    assert automator._key == "favicon"
    assert automator._kind == "bool"

    # Direct values
    assert automator.automate({"favicon": True}) is True
    assert automator.automate({"favicon": False}) is False
    assert automator.automate({"favicon": "on"}) is True
    assert automator.automate({"favicon": "off"}) is False


def test_field_190_context_fallbacks_and_defaults():
    automator = Field190Automator()

    # Context aliases
    assert automator.automate({"has_favicon": True}) is True
    assert automator.automate({"favicon_exists": False}) is False
    assert automator.automate({"icon": True}) is True

    # Fallbacks
    assert automator.automate({"favicon_url": "https://example.com/favicon.ico"}) is True

    # HTML link inspection
    html1 = '<link rel="icon" type="image/x-icon" href="/favicon.ico">'
    assert automator.automate({"content_html": html1}) is True

    html2 = '<link href="/favicon.ico" rel="shortcut icon">'
    assert automator.automate({"content_html": html2}) is True

    # Default fallback
    assert automator.automate({}) is True
    assert automator.automate({"favicon": None}) is True
    assert automator.automate({"favicon": ""}) is True


def test_field_190_validation_and_scoring():
    automator = Field190Automator()

    # Validation
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    for invalid in ["true", 1, 0, 4.0, None, [True], {"fav": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg

    # Scoring
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4
