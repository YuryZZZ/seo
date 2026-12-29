"""Comprehensive Tests for Field Automators 021 through 025."""

import pytest

from src.automation.field_automators.field_021_automator import Field021Automator
from src.automation.field_automators.field_022_automator import Field022Automator
from src.automation.field_automators.field_023_automator import Field023Automator
from src.automation.field_automators.field_024_automator import Field024Automator
from src.automation.field_automators.field_025_automator import Field025Automator


# ==============================================================================
# FIELD 021: H1 Tag (h1_tag)
# ==============================================================================

def test_field_021_standard_contract_and_provided():
    automator = Field021Automator()
    assert automator.field_id == 21
    assert automator.name == "Field 021 Automator"

    ctx = {"h1_tag": "Complete Guide to SEO Automation"}
    val = automator.automate(ctx)
    assert val == "Complete Guide to SEO Automation"

    valid, err = automator.validate(val)
    assert valid is True
    assert err == ""

    score = automator.score(val)
    assert score == 1.0


def test_field_021_html_extraction():
    automator = Field021Automator()

    # Extracted from HTML h1 tag with nested tags and html entities
    html = "<div><h1>SEO Automation &amp; <span>Playbook</span></h1><p>Body</p></div>"
    val = automator.automate({"post_content": html})
    assert val == "SEO Automation & Playbook"

    # Empty h1 in HTML falls back to post_title
    html_empty_h1 = "<h1>   </h1>"
    val2 = automator.automate({"post_content": html_empty_h1, "post_title": "Fallback Title"})
    assert val2 == "Fallback Title"


def test_field_021_fallbacks_post_title_and_title():
    automator = Field021Automator()

    # Fallback to post_title
    ctx1 = {"post_title": "Post Title Heading"}
    assert automator.automate(ctx1) == "Post Title Heading"

    # Fallback to title
    ctx2 = {"title": "Title Heading"}
    assert automator.automate(ctx2) == "Title Heading"

    # Fallback to focus_keyword
    ctx3 = {"focus_keyword": "keyword heading"}
    assert automator.automate(ctx3) == "keyword heading"

    # Fallback to default
    assert automator.automate({}) == "seo"
    assert automator.automate({"focus_keyword": "", "title": ""}) == "Untitled Page"


def test_field_021_validation_and_scoring():
    automator = Field021Automator()

    # Non-string validation failure
    valid, err = automator.validate(12345)
    assert valid is False
    assert "Expected string" in err

    valid, err = automator.validate(["not", "a", "string"])
    assert valid is False

    # Score boundary: >= 6 chars -> 1.0, < 6 chars -> 0.4, non-string -> 0.0
    assert automator.score("Short") == 0.4
    assert automator.score("Lengthy Heading") == 1.0
    assert automator.score(999) == 0.0


# ==============================================================================
# FIELD 022: H2 Tags Count (h2_tags_count)
# ==============================================================================

def test_field_022_standard_contract_and_provided():
    automator = Field022Automator()
    assert automator.field_id == 22
    assert automator.name == "Field 022 Automator"

    ctx = {"h2_tags_count": 4}
    val = automator.automate(ctx)
    assert val == 4

    valid, err = automator.validate(val)
    assert valid is True
    assert err == ""

    score = automator.score(val)
    assert score == 0.8


def test_field_022_extraction_from_html_and_fallbacks():
    automator = Field022Automator()

    html = """
    <h1>Main Title</h1>
    <h2>First Section</h2>
    <p>Some text</p>
    <h2 class="sub">Second Section</h2>
    <p>More text</p>
    <h2>Third Section</h2>
    """
    assert automator.automate({"post_content": html}) == 3
    assert automator.automate({"content": "<h2>Single Heading</h2>"}) == 1
    assert automator.automate({"post_content": "<p>No H2 tags here</p>"}) == 0

    # From string count in context
    assert automator.automate({"h2_tags_count": "5"}) == 5

    # Invalid context value falls back to 0
    assert automator.automate({"h2_tags_count": "not-a-number"}) == 0


def test_field_022_validation_and_scoring():
    automator = Field022Automator()

    # Non-int validation
    valid, err = automator.validate("four")
    assert valid is False
    assert "Expected int" in err

    valid, err = automator.validate(True)
    assert valid is False
    assert "Expected int" in err

    # Scoring: >0 is 0.8, ==0 is 0.3, invalid is 0.0
    assert automator.score(5) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score("invalid") == 0.0
    assert automator.score(True) == 0.0


# ==============================================================================
# FIELD 023: H3 Tags Count (h3_tags_count)
# ==============================================================================

def test_field_023_standard_contract_and_provided():
    automator = Field023Automator()
    assert automator.field_id == 23
    assert automator.name == "Field 023 Automator"

    ctx = {"h3_tags_count": 6}
    val = automator.automate(ctx)
    assert val == 6

    valid, err = automator.validate(val)
    assert valid is True
    assert err == ""

    score = automator.score(val)
    assert score == 0.8


def test_field_023_extraction_from_html_and_fallbacks():
    automator = Field023Automator()

    html = """
    <h2>Main Section</h2>
    <h3>Subsection A</h3>
    <p>Content A</p>
    <h3 id="sub-b">Subsection B</h3>
    <p>Content B</p>
    """
    assert automator.automate({"post_content": html}) == 2
    assert automator.automate({"content": "<h3>Single H3</h3>"}) == 1
    assert automator.automate({"post_content": "<h2>Only H2</h2>"}) == 0

    # From string count in context
    assert automator.automate({"h3_tags_count": "7"}) == 7

    # Invalid context value
    assert automator.automate({"h3_tags_count": [1, 2]}) == 0


def test_field_023_validation_and_scoring():
    automator = Field023Automator()

    # Non-int validation
    valid, err = automator.validate({"count": 3})
    assert valid is False
    assert "Expected int" in err

    valid, err = automator.validate(False)
    assert valid is False

    # Scoring
    assert automator.score(2) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score(None) == 0.0
    assert automator.score(False) == 0.0


# ==============================================================================
# FIELD 024: Internal Links Count (internal_links_count)
# ==============================================================================

def test_field_024_standard_contract_and_provided():
    automator = Field024Automator()
    assert automator.field_id == 24
    assert automator.name == "Field 024 Automator"

    ctx = {"internal_links_count": 8}
    val = automator.automate(ctx)
    assert val == 8

    valid, err = automator.validate(val)
    assert valid is True
    assert err == ""

    score = automator.score(val)
    assert score == 0.8


def test_field_024_from_list_and_html():
    automator = Field024Automator()

    # From internal_links list
    ctx_list = {"internal_links": ["/about", "/contact", "/pricing", ""]}
    assert automator.automate(ctx_list) == 3

    # From HTML with relative paths
    html = """
    <p>Check out our <a href="/blog/seo-tools">SEO tools</a>.</p>
    <p>Visit <a href="/pricing">Pricing</a> and <a href="/case-studies">Cases</a>.</p>
    <p>External <a href="https://example.com">Example</a>.</p>
    """
    assert automator.automate({"post_content": html}) == 3

    # Empty
    assert automator.automate({}) == 0

    # From string in context
    assert automator.automate({"internal_links_count": "12"}) == 12

    # Invalid context value
    assert automator.automate({"internal_links_count": "invalid"}) == 0


def test_field_024_validation_and_scoring():
    automator = Field024Automator()

    valid, err = automator.validate("five")
    assert valid is False
    assert "Expected int" in err

    valid, err = automator.validate(True)
    assert valid is False

    assert automator.score(10) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score("not_int") == 0.0
    assert automator.score(True) == 0.0


# ==============================================================================
# FIELD 025: External Links Count (external_links_count)
# ==============================================================================

def test_field_025_standard_contract_and_provided():
    automator = Field025Automator()
    assert automator.field_id == 25
    assert automator.name == "Field 025 Automator"

    ctx = {"external_links_count": 3}
    val = automator.automate(ctx)
    assert val == 3

    valid, err = automator.validate(val)
    assert valid is True
    assert err == ""

    score = automator.score(val)
    assert score == 0.8


def test_field_025_from_list_and_html():
    automator = Field025Automator()

    # From external_links list
    ctx_list = {"external_links": ["https://schema.org", "https://w3.org", " "]}
    assert automator.automate(ctx_list) == 2

    # From HTML with http/https links
    html = """
    <p>Citation: <a href="https://google.com">Google</a>.</p>
    <p>Resource: <a href="http://wikipedia.org/wiki/SEO">Wikipedia</a>.</p>
    <p>Internal: <a href="/docs/intro">Intro</a>.</p>
    """
    assert automator.automate({"post_content": html}) == 2

    # Empty
    assert automator.automate({}) == 0

    # From string in context
    assert automator.automate({"external_links_count": "9"}) == 9

    # Invalid context value
    assert automator.automate({"external_links_count": "none"}) == 0


def test_field_025_validation_and_scoring():
    automator = Field025Automator()

    valid, err = automator.validate([1, 2])
    assert valid is False
    assert "Expected int" in err

    valid, err = automator.validate(True)
    assert valid is False

    assert automator.score(4) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score([1]) == 0.0
    assert automator.score(True) == 0.0
