"""
Tests for Field Automators 086 through 090.
Validates standard automator contract, normalization, fallbacks, dynamic derivations, validation, and scoring.
"""

import pytest

from src.automation.field_automators.field_086_automator import Field086Automator
from src.automation.field_automators.field_087_automator import Field087Automator
from src.automation.field_automators.field_088_automator import Field088Automator
from src.automation.field_automators.field_089_automator import Field089Automator
from src.automation.field_automators.field_090_automator import Field090Automator


# ---------------------------------------------------------------------------
# Field 086: content_freshness (float)
# ---------------------------------------------------------------------------


def test_field_086_standard_contract_and_provided():
    automator = Field086Automator()
    assert automator.field_id == 86
    assert automator.name == "Field 086 Automator"
    assert automator.field_name == "field_086"
    assert automator._key == "content_freshness"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"content_freshness": 85.5}) == 85.5
    assert automator.automate({"content_freshness": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"content_freshness": 80}) == 80.0

    # String float normalization
    assert automator.automate({"content_freshness": "78.4"}) == 78.4
    assert automator.automate({"content_freshness": "0.0"}) == 0.0
    assert automator.automate({"content_freshness": "-5.5"}) == -5.5


def test_field_086_context_fallbacks_and_defaults():
    automator = Field086Automator()

    # Default fallback is 72.0 when absent, None, or empty string
    assert automator.automate({}) == 72.0
    assert automator.automate({"content_freshness": None}) == 72.0
    assert automator.automate({"content_freshness": ""}) == 72.0
    assert automator.automate({"content_freshness": "invalid"}) == 0.0


def test_field_086_validation_and_scoring():
    automator = Field086Automator()

    # Valid float / int
    valid_f, err = automator.validate(72.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(70)
    assert valid_i is True
    assert err == ""

    # Invalid types
    for invalid in ["72.0", True, False, [72.0], {"val": 72.0}, None]:
        valid, msg = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in msg

    # Scoring
    assert automator.score(72.0) == 0.8
    assert automator.score(0.0) == 0.3


# ---------------------------------------------------------------------------
# Field 087: content_depth (float)
# ---------------------------------------------------------------------------


def test_field_087_standard_contract_and_provided():
    automator = Field087Automator()
    assert automator.field_id == 87
    assert automator.name == "Field 087 Automator"
    assert automator.field_name == "field_087"
    assert automator._key == "content_depth"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"content_depth": 65.5}) == 65.5
    assert automator.automate({"content_depth": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"content_depth": 50}) == 50.0

    # String float normalization
    assert automator.automate({"content_depth": "60.2"}) == 60.2


def test_field_087_dynamic_derivations_and_fallbacks():
    automator = Field087Automator()

    # Empty context: word_count is 0 -> 0.0
    assert automator.automate({}) == 0.0
    assert automator.automate({"content_depth": None}) == 0.0
    assert automator.automate({"content_depth": ""}) == 0.0
    assert automator.automate({"content_depth": "invalid"}) == 0.0

    # Derivation from word_count: min(100.0, word_count / 30.0)
    assert automator.automate({"word_count": 300}) == 10.0
    assert automator.automate({"word_count": 1500}) == 50.0
    assert automator.automate({"word_count": 3600}) == 100.0

    # Derivation from post_content text:
    words_150 = " ".join(["word"] * 150)
    assert automator.automate({"post_content": words_150}) == 5.0


def test_field_087_validation_and_scoring():
    automator = Field087Automator()

    # Valid float / int
    valid_f, err = automator.validate(50.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(45)
    assert valid_i is True
    assert err == ""

    # Invalid types
    for invalid in ["50.0", True, False, [50.0], {"val": 50.0}, None]:
        valid, msg = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in msg

    # Scoring
    assert automator.score(50.0) == 0.8
    assert automator.score(0.0) == 0.3


# ---------------------------------------------------------------------------
# Field 088: content_uniqueness (float)
# ---------------------------------------------------------------------------


def test_field_088_standard_contract_and_provided():
    automator = Field088Automator()
    assert automator.field_id == 88
    assert automator.name == "Field 088 Automator"
    assert automator.field_name == "field_088"
    assert automator._key == "content_uniqueness"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"content_uniqueness": 92.5}) == 92.5
    assert automator.automate({"content_uniqueness": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"content_uniqueness": 85}) == 85.0

    # String float normalization
    assert automator.automate({"content_uniqueness": "88.7"}) == 88.7


def test_field_088_dynamic_derivations_and_fallbacks():
    automator = Field088Automator()

    # Empty context: no words -> 0.0
    assert automator.automate({}) == 0.0
    assert automator.automate({"content_uniqueness": None}) == 0.0
    assert automator.automate({"content_uniqueness": ""}) == 0.0
    assert automator.automate({"content_uniqueness": "invalid"}) == 0.0

    # 100% unique words: 4 unique out of 4 words -> 100.0
    assert automator.automate({"post_content": "<p>alpha beta gamma delta</p>"}) == 100.0

    # Repetitive words: 1 unique word repeated 4 times -> 1/4 * 100 = 25.0
    assert automator.automate({"content": "word word word word"}) == 25.0


def test_field_088_validation_and_scoring():
    automator = Field088Automator()

    # Valid float / int
    valid_f, err = automator.validate(88.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(80)
    assert valid_i is True
    assert err == ""

    # Invalid types
    for invalid in ["88.0", True, False, [88.0], {"val": 88.0}, None]:
        valid, msg = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in msg

    # Scoring
    assert automator.score(88.0) == 0.8
    assert automator.score(0.0) == 0.3


# ---------------------------------------------------------------------------
# Field 089: content_quality_score (float)
# ---------------------------------------------------------------------------


def test_field_089_standard_contract_and_provided():
    automator = Field089Automator()
    assert automator.field_id == 89
    assert automator.name == "Field 089 Automator"
    assert automator.field_name == "field_089"
    assert automator._key == "content_quality_score"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"content_quality_score": 88.5}) == 88.5
    assert automator.automate({"content_quality_score": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"content_quality_score": 80}) == 80.0

    # String float normalization
    assert automator.automate({"content_quality_score": "79.25"}) == 79.25


def test_field_089_context_fallbacks_and_defaults():
    automator = Field089Automator()

    # Default fallback is 74.0 when absent, None, or empty string
    assert automator.automate({}) == 74.0
    assert automator.automate({"content_quality_score": None}) == 74.0
    assert automator.automate({"content_quality_score": ""}) == 74.0
    assert automator.automate({"content_quality_score": "invalid"}) == 0.0


def test_field_089_validation_and_scoring():
    automator = Field089Automator()

    # Valid float / int
    valid_f, err = automator.validate(74.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(70)
    assert valid_i is True
    assert err == ""

    # Invalid types
    for invalid in ["74.0", True, False, [74.0], {"val": 74.0}, None]:
        valid, msg = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in msg

    # Scoring
    assert automator.score(74.0) == 0.8
    assert automator.score(0.0) == 0.3


# ---------------------------------------------------------------------------
# Field 090: semantic_relevance (float)
# ---------------------------------------------------------------------------


def test_field_090_standard_contract_and_provided():
    automator = Field090Automator()
    assert automator.field_id == 90
    assert automator.name == "Field 090 Automator"
    assert automator.field_name == "field_090"
    assert automator._key == "semantic_relevance"
    assert automator._kind == "float"

    # Direct float
    assert automator.automate({"semantic_relevance": 95.0}) == 95.0
    assert automator.automate({"semantic_relevance": 0.0}) == 0.0

    # Int to float normalization
    assert automator.automate({"semantic_relevance": 85}) == 85.0

    # String float normalization
    assert automator.automate({"semantic_relevance": "75.5"}) == 75.5


def test_field_090_dynamic_derivations_and_fallbacks():
    automator = Field090Automator()

    # Empty context: default focus is "seo", content is empty -> 40.0
    assert automator.automate({}) == 40.0
    assert automator.automate({"semantic_relevance": None}) == 40.0
    assert automator.automate({"semantic_relevance": ""}) == 40.0
    assert automator.automate({"semantic_relevance": "invalid"}) == 0.0

    # Default focus is "seo": content contains "seo" -> 70.0
    assert automator.automate({"post_content": "Modern SEO tactics for 2026"}) == 70.0
    # Content does not contain "seo" -> 40.0
    assert automator.automate({"post_content": "Baking sourdough bread"}) == 40.0

    # Explicit focus keyword matching
    assert automator.automate({
        "focus_keyword": "python",
        "post_content": "A tutorial on Python programming"
    }) == 70.0
    assert automator.automate({
        "focus_keyword": "python",
        "post_content": "A tutorial on JavaScript programming"
    }) == 40.0


def test_field_090_validation_and_scoring():
    automator = Field090Automator()

    # Valid float / int
    valid_f, err = automator.validate(70.0)
    assert valid_f is True
    assert err == ""

    valid_i, err = automator.validate(40)
    assert valid_i is True
    assert err == ""

    # Invalid types
    for invalid in ["70.0", True, False, [70.0], {"val": 70.0}, None]:
        valid, msg = automator.validate(invalid)
        assert valid is False
        assert "Expected float" in msg

    # Scoring
    assert automator.score(70.0) == 0.8
    assert automator.score(0.0) == 0.3
