"""Comprehensive Tests for Field Automators 031 through 035."""

from datetime import datetime
import pytest

from src.automation.field_automators.field_031_automator import Field031Automator
from src.automation.field_automators.field_032_automator import Field032Automator
from src.automation.field_automators.field_033_automator import Field033Automator
from src.automation.field_automators.field_034_automator import Field034Automator
from src.automation.field_automators.field_035_automator import Field035Automator


# ==============================================================================
# FIELD 031: Video Transcripts (video_transcripts)
# ==============================================================================

def test_field_031_standard_contract_and_provided():
    automator = Field031Automator()
    assert automator.field_id == 31
    assert automator.name == "Field 031 Automator"
    assert automator.field_name == "field_031"

    # Direct provided bool
    assert automator.automate({"video_transcripts": True}) is True
    assert automator.automate({"video_transcripts": False}) is False

    # Numeric bool normalization
    assert automator.automate({"video_transcripts": 1}) is True
    assert automator.automate({"video_transcripts": 0}) is False

    # String bool normalization
    assert automator.automate({"video_transcripts": "yes"}) is True
    assert automator.automate({"video_transcripts": "0"}) is False
    assert automator.automate({"video_transcripts": "off"}) is False

    # Other raw types
    assert automator.automate({"video_transcripts": [1, 2]}) is True


def test_field_031_context_fallbacks():
    automator = Field031Automator()

    # Fallback to video_transcript
    assert automator.automate({"video_transcript": "Welcome to this video tutorial..."}) is True

    # Fallback to video_transcripts_text
    assert automator.automate({"video_transcripts_text": "Full transcript goes here."}) is True

    # When missing
    assert automator.automate({}) is False
    assert automator.automate({"video_transcript": ""}) is False


def test_field_031_validation_and_scoring():
    automator = Field031Automator()

    valid, err = automator.validate(True)
    assert valid is True
    assert err == ""

    valid_false, _ = automator.validate(False)
    assert valid_false is True

    invalid, err = automator.validate("not-a-bool")
    assert invalid is False
    assert "Expected bool" in err

    # Scoring
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4
    assert automator.score("invalid") == 0.0


# ==============================================================================
# FIELD 032: Table of Contents (table_of_contents)
# ==============================================================================

def test_field_032_standard_contract_and_provided():
    automator = Field032Automator()
    assert automator.field_id == 32
    assert automator.name == "Field 032 Automator"
    assert automator.field_name == "field_032"

    # Direct provided list
    toc_data = [{"level": 2, "text": "Intro"}, {"level": 2, "text": "Conclusion"}]
    assert automator.automate({"table_of_contents": toc_data}) == toc_data

    # Direct string normalization
    assert automator.automate({"table_of_contents": "Intro, Setup, Deploy"}) == ["Intro", "Setup", "Deploy"]

    # Other raw value
    assert automator.automate({"table_of_contents": 123}) == [123]


def test_field_032_extraction_from_html():
    automator = Field032Automator()

    html = """
    <div>
      <h2>Section 1: <span>Overview</span></h2>
      <p>Intro text</p>
      <h3>Subsection 1.1: <b>Deep Dive</b></h3>
      <h2></h2>
      <h2>Section 2: Summary</h2>
    </div>
    """
    toc = automator.automate({"post_content": html})
    assert isinstance(toc, list)
    assert len(toc) == 3
    assert toc[0] == {"level": 2, "text": "Section 1: Overview"}
    assert toc[1] == {"level": 2, "text": "Section 2: Summary"}
    assert toc[2] == {"level": 3, "text": "Subsection 1.1: Deep Dive"}

    # No headings
    assert automator.automate({"post_content": "<p>Plain paragraph only</p>"}) == []


def test_field_032_validation_and_scoring():
    automator = Field032Automator()

    valid, err = automator.validate([{"level": 2, "text": "Intro"}])
    assert valid is True
    assert err == ""

    invalid, err = automator.validate("not-a-list")
    assert invalid is False
    assert "Expected list" in err

    # Scoring
    assert automator.score(["item1", "item2", "item3"]) == 1.0
    assert automator.score(["item1"]) == 0.6
    assert automator.score([]) == 0.2
    assert automator.score("invalid") == 0.0


# ==============================================================================
# FIELD 033: Last Updated (last_updated)
# ==============================================================================

def test_field_033_standard_contract_and_provided():
    automator = Field033Automator()
    assert automator.field_id == 33
    assert automator.name == "Field 033 Automator"
    assert automator.field_name == "field_033"

    # Direct provided string
    assert automator.automate({"last_updated": "2026-09-04T12:00:00Z"}) == "2026-09-04T12:00:00Z"


def test_field_033_auto_generated_timestamp():
    automator = Field033Automator()

    ts = automator.automate({})
    assert isinstance(ts, str)
    assert ts.endswith("Z")
    # Verify ISO format can be parsed
    parsed = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    assert parsed.year >= 2026


def test_field_033_validation_and_scoring():
    automator = Field033Automator()

    valid, err = automator.validate("2026-09-04")
    assert valid is True
    assert err == ""

    invalid, err = automator.validate(12345)
    assert invalid is False
    assert "Expected string" in err

    # Scoring
    assert automator.score("2026-09-04T12:00:00Z") == 1.0
    assert automator.score("short") == 0.4
    assert automator.score(123) == 0.0


# ==============================================================================
# FIELD 034: Word Count (word_count)
# ==============================================================================

def test_field_034_standard_contract_and_provided():
    automator = Field034Automator()
    assert automator.field_id == 34
    assert automator.name == "Field 034 Automator"
    assert automator.field_name == "field_034"

    # Direct provided int
    assert automator.automate({"word_count": 850}) == 850

    # Numeric string
    assert automator.automate({"word_count": "1200"}) == 1200

    # Invalid provided value
    assert automator.automate({"word_count": "invalid-wc"}) == 0


def test_field_034_calculation_from_content():
    automator = Field034Automator()

    # Content with 10 words
    content = "<p>One two three four five six seven eight nine ten.</p>"
    val = automator.automate({"content": content})
    assert val == 10

    # Empty content
    assert automator.automate({"content": ""}) == 0
    assert automator.automate({}) == 0


def test_field_034_validation_and_scoring():
    automator = Field034Automator()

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
    assert automator.score(500) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score("invalid") == 0.0
    assert automator.score(True) == 0.0


# ==============================================================================
# FIELD 035: Paragraph Count (paragraph_count)
# ==============================================================================

def test_field_035_standard_contract_and_provided():
    automator = Field035Automator()
    assert automator.field_id == 35
    assert automator.name == "Field 035 Automator"
    assert automator.field_name == "field_035"

    # Direct provided int
    assert automator.automate({"paragraph_count": 5}) == 5

    # Numeric string
    assert automator.automate({"paragraph_count": "8"}) == 8

    # Invalid provided value
    assert automator.automate({"paragraph_count": "invalid-pc"}) == 0


def test_field_035_calculation_from_html_and_text():
    automator = Field035Automator()

    # HTML with <p> tags
    html = "<article><p>Paragraph 1</p><p>Paragraph 2</p><p>Paragraph 3</p></article>"
    assert automator.automate({"post_content": html}) == 3

    # Plain text separated by double newlines
    text = "First block of text.\n\nSecond block of text.\n\nThird block of text."
    assert automator.automate({"content": text}) == 3

    # Empty content
    assert automator.automate({"content": ""}) == 0
    assert automator.automate({}) == 0


def test_field_035_validation_and_scoring():
    automator = Field035Automator()

    valid, err = automator.validate(4)
    assert valid is True
    assert err == ""

    invalid_bool, err_bool = automator.validate(False)
    assert invalid_bool is False
    assert "Expected int" in err_bool

    invalid, err = automator.validate([1, 2, 3])
    assert invalid is False
    assert "Expected int" in err

    # Scoring
    assert automator.score(3) == 0.8
    assert automator.score(0) == 0.3
    assert automator.score("invalid") == 0.0
    assert automator.score(False) == 0.0
