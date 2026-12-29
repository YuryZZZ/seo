"""Comprehensive Tests for Field Automators 026 through 030."""

import pytest

from src.automation.field_automators.field_026_automator import Field026Automator
from src.automation.field_automators.field_027_automator import Field027Automator
from src.automation.field_automators.field_028_automator import Field028Automator
from src.automation.field_automators.field_029_automator import Field029Automator
from src.automation.field_automators.field_030_automator import Field030Automator


# ==============================================================================
# FIELD 026: Keyword Density (keyword_density)
# ==============================================================================

def test_field_026_standard_contract_and_provided():
    automator = Field026Automator()
    assert automator.field_id == 26
    assert automator.name == "Field 026 Automator"
    assert automator.field_name == "field_026"

    # Direct provided float
    val = automator.automate({"keyword_density": 2.45})
    assert isinstance(val, float)
    assert val == 2.45

    # Direct provided string numeric
    val_str = automator.automate({"keyword_density": "1.75"})
    assert isinstance(val_str, float)
    assert val_str == 1.75

    # Invalid provided value falls back to 0.0
    assert automator.automate({"keyword_density": "invalid-val"}) == 0.0


def test_field_026_calculation_and_fallbacks():
    automator = Field026Automator()

    # Content with matching keyword
    ctx = {
        "content": "<p>Python is great. We love python for automation and building python tools.</p>",
        "focus_keyword": "python",
    }
    val = automator.automate(ctx)
    assert isinstance(val, float)
    assert val > 0.0

    # Content with no matching keyword
    ctx_no_match = {
        "content": "<p>JavaScript frontend components and reactive user interfaces.</p>",
        "focus_keyword": "python",
    }
    assert automator.automate(ctx_no_match) == 0.0

    # Empty content
    assert automator.automate({"content": "", "focus_keyword": "python"}) == 0.0
    assert automator.automate({}) == 0.0


def test_field_026_validation_and_scoring():
    automator = Field026Automator()

    valid, err = automator.validate(1.5)
    assert valid is True
    assert err == ""

    valid_int, _ = automator.validate(2)
    assert valid_int is True

    # Boolean is not valid float
    invalid_bool, err_bool = automator.validate(True)
    assert invalid_bool is False
    assert "Expected float" in err_bool

    invalid, err = automator.validate("not-a-number")
    assert invalid is False
    assert "Expected float" in err

    # Scoring: >0 is 0.8, ==0 is 0.3, invalid is 0.0
    assert automator.score(2.5) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score(0) == 0.3
    assert automator.score("invalid") == 0.0
    assert automator.score(True) == 0.0


# ==============================================================================
# FIELD 027: LSI Keywords (lsi_keywords)
# ==============================================================================

def test_field_027_standard_contract_and_provided():
    automator = Field027Automator()
    assert automator.field_id == 27
    assert automator.name == "Field 027 Automator"
    assert automator.field_name == "field_027"

    # Direct provided list
    val = automator.automate({"lsi_keywords": ["python guide", "python tutorial"]})
    assert val == ["python guide", "python tutorial"]

    # Comma-separated string
    val_str = automator.automate({"lsi_keywords": "seo audit, backlinks, rankings"})
    assert val_str == ["seo audit", "backlinks", "rankings"]

    # Other raw type wrapped
    assert automator.automate({"lsi_keywords": 12345}) == [12345]


def test_field_027_generated_from_focus_keyword():
    automator = Field027Automator()

    # Custom focus keyword
    val = automator.automate({"focus_keyword": "cloud"})
    assert isinstance(val, list)
    assert len(val) == 5
    assert "cloud strategy" in val
    assert "best cloud" in val

    # Default fallback
    val_default = automator.automate({})
    assert isinstance(val_default, list)
    assert len(val_default) == 5
    assert "seo strategy" in val_default

    # Empty focus keyword fallback
    val_empty_focus = automator.automate({"focus_keyword": ""})
    assert "seo strategy" in val_empty_focus


def test_field_027_validation_and_scoring():
    automator = Field027Automator()

    valid, err = automator.validate(["k1", "k2"])
    assert valid is True
    assert err == ""

    invalid, err = automator.validate("not-a-list")
    assert invalid is False
    assert "Expected list" in err

    # Scoring
    assert automator.score(["k1", "k2", "k3"]) == 1.0
    assert automator.score(["k1"]) == 0.6
    assert automator.score([]) == 0.2
    assert automator.score("invalid") == 0.0


# ==============================================================================
# FIELD 028: Content Length (content_length)
# ==============================================================================

def test_field_028_standard_contract_and_provided():
    automator = Field028Automator()
    assert automator.field_id == 28
    assert automator.name == "Field 028 Automator"
    assert automator.field_name == "field_028"

    # Direct provided int
    assert automator.automate({"content_length": 1500}) == 1500

    # Numeric string
    assert automator.automate({"content_length": "850"}) == 850

    # Invalid provided value falls back to 0
    assert automator.automate({"content_length": "invalid-length"}) == 0


def test_field_028_extraction_from_html():
    automator = Field028Automator()

    # Strips HTML tags and calculates text length
    html = "<article><h1>Headline</h1><p>Body paragraph with information.</p></article>"
    val = automator.automate({"post_content": html})
    assert isinstance(val, int)
    assert val > 0
    assert val < len(html)

    # Empty content
    assert automator.automate({"content": ""}) == 0


def test_field_028_validation_and_scoring():
    automator = Field028Automator()

    valid, err = automator.validate(500)
    assert valid is True
    assert err == ""

    invalid_bool, err_bool = automator.validate(True)
    assert invalid_bool is False
    assert "Expected int" in err_bool

    invalid, err = automator.validate("not-an-int")
    assert invalid is False
    assert "Expected int" in err

    # Scoring
    assert automator.score(1200) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score("invalid") == 0.0
    assert automator.score(True) == 0.0


# ==============================================================================
# FIELD 029: Readability Score (readability_score)
# ==============================================================================

def test_field_029_standard_contract_and_provided():
    automator = Field029Automator()
    assert automator.field_id == 29
    assert automator.name == "Field 029 Automator"
    assert automator.field_name == "field_029"

    # Direct provided float
    assert automator.automate({"readability_score": 75.5}) == 75.5

    # Numeric string
    assert automator.automate({"readability_score": "80"}) == 80.0

    # Invalid numeric string
    assert automator.automate({"readability_score": "not-valid"}) == 0.0


def test_field_029_calculation_from_content():
    automator = Field029Automator()

    # Realistic content with sentences
    text = "Clear writing is good. Short sentences help users. Fast sites win."
    val = automator.automate({"content": text})
    assert isinstance(val, float)
    assert 0.0 <= val <= 100.0

    # Empty fallback
    val_empty = automator.automate({})
    assert isinstance(val_empty, float)
    assert 0.0 <= val_empty <= 100.0


def test_field_029_validation_and_scoring():
    automator = Field029Automator()

    valid, err = automator.validate(65.0)
    assert valid is True
    assert err == ""

    valid_int, _ = automator.validate(70)
    assert valid_int is True

    invalid_bool, err_bool = automator.validate(False)
    assert invalid_bool is False
    assert "Expected float" in err_bool

    invalid, err = automator.validate("not-a-number")
    assert invalid is False
    assert "Expected float" in err

    # Scoring
    assert automator.score(60.0) == 0.8
    assert automator.score(0.0) == 0.3
    assert automator.score("invalid") == 0.0
    assert automator.score(False) == 0.0


# ==============================================================================
# FIELD 030: Image Alt Tags (image_alt_tags)
# ==============================================================================

def test_field_030_standard_contract_and_provided():
    automator = Field030Automator()
    assert automator.field_id == 30
    assert automator.name == "Field 030 Automator"
    assert automator.field_name == "field_030"

    # Direct provided list
    assert automator.automate({"image_alt_tags": ["Hero graphic", "Diagram"]}) == ["Hero graphic", "Diagram"]

    # Comma-separated string
    assert automator.automate({"image_alt_tags": "Logo, Dashboard"}) == ["Logo", "Dashboard"]

    # Other raw type
    assert automator.automate({"image_alt_tags": 999}) == ["999"]


def test_field_030_extraction_from_html():
    automator = Field030Automator()

    html = """
    <div>
      <img src="/img1.png" alt="Company Logo" />
      <img src="/img2.png" alt="Architecture Diagram" />
      <img src="/img3.png" alt="" />
      <img src="/img4.png" />
    </div>
    """
    alts = automator.automate({"post_content": html})
    assert isinstance(alts, list)
    assert len(alts) == 2
    assert "Company Logo" in alts
    assert "Architecture Diagram" in alts

    # No images
    assert automator.automate({"content": "<p>Just text</p>"}) == []


def test_field_030_validation_and_scoring():
    automator = Field030Automator()

    valid, err = automator.validate(["alt1", "alt2"])
    assert valid is True
    assert err == ""

    invalid, err = automator.validate("not-a-list")
    assert invalid is False
    assert "Expected list" in err

    # Scoring
    assert automator.score(["a1", "a2", "a3"]) == 1.0
    assert automator.score(["a1"]) == 0.6
    assert automator.score([]) == 0.2
    assert automator.score("invalid") == 0.0
