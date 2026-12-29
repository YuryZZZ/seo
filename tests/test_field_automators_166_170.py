"""Tests for Field Automators 166 to 170.

Covers:
- Field166Automator (event_schema: bool)
- Field167Automator (product_schema: bool)
- Field168Automator (review_schema: bool)
- Field169Automator (software_schema: bool)
- Field170Automator (video_schema: bool)
"""

import pytest

from src.automation.field_automators.field_166_automator import Field166Automator
from src.automation.field_automators.field_167_automator import Field167Automator
from src.automation.field_automators.field_168_automator import Field168Automator
from src.automation.field_automators.field_169_automator import Field169Automator
from src.automation.field_automators.field_170_automator import Field170Automator


# ---------------------------------------------------------------------------
# Field 166: event_schema (bool)
# ---------------------------------------------------------------------------


def test_field_166_standard_contract_and_provided():
    automator = Field166Automator()
    assert automator.field_id == 166
    assert automator.name == "Field 166 Automator"
    assert automator.field_name == "field_166"
    assert automator._key == "event_schema"
    assert automator._kind == "bool"

    # Direct value provided
    assert automator.automate({"event_schema": True}) is True
    assert automator.automate({"event_schema": False}) is False
    assert automator.automate({"event_schema": "true"}) is True
    assert automator.automate({"event_schema": "false"}) is False
    assert automator.automate({"event_schema": "1"}) is True
    assert automator.automate({"event_schema": "0"}) is False


def test_field_166_context_fallbacks_and_defaults():
    automator = Field166Automator()

    # Context fallbacks
    assert automator.automate({"has_event_schema": True}) is True
    assert automator.automate({"event": True}) is True
    assert automator.automate({"events_schema": "yes"}) is True
    assert automator.automate({"event_schema": None, "has_event_schema": True}) is True

    # Derived from schema_types
    assert automator.automate({"schema_types": ["WebPage", "Event"]}) is True
    assert automator.automate({"schemas": ["WebPage", "Article"]}) is False
    assert automator.automate({"schema_types": "Event, BreadcrumbList"}) is True

    # Default fallback: False
    assert automator.automate({}) is False
    assert automator.automate({"event_schema": None}) is False
    assert automator.automate({"event_schema": ""}) is False


def test_field_166_validation_and_scoring():
    automator = Field166Automator()

    # Valid bools
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    # Invalid types
    for invalid in [1, 0, 1.0, "true", "false", None, [True], {"event": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg or "bool" in msg.lower()

    # Scoring: 1.0 if True, else 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 167: product_schema (bool)
# ---------------------------------------------------------------------------


def test_field_167_standard_contract_and_provided():
    automator = Field167Automator()
    assert automator.field_id == 167
    assert automator.name == "Field 167 Automator"
    assert automator.field_name == "field_167"
    assert automator._key == "product_schema"
    assert automator._kind == "bool"

    # Direct value provided
    assert automator.automate({"product_schema": True}) is True
    assert automator.automate({"product_schema": False}) is False
    assert automator.automate({"product_schema": "true"}) is True
    assert automator.automate({"product_schema": "false"}) is False
    assert automator.automate({"product_schema": "1"}) is True
    assert automator.automate({"product_schema": "0"}) is False


def test_field_167_context_fallbacks_and_defaults():
    automator = Field167Automator()

    # Context fallbacks
    assert automator.automate({"has_product_schema": True}) is True
    assert automator.automate({"product": True}) is True
    assert automator.automate({"products_schema": "yes"}) is True
    assert automator.automate({"product_schema": None, "has_product_schema": True}) is True

    # Derived from schema_types
    assert automator.automate({"schema_types": ["WebPage", "Product"]}) is True
    assert automator.automate({"schemas": ["WebPage", "Organization"]}) is False
    assert automator.automate({"schema_types": "Product, Offer"}) is True

    # Default fallback: False
    assert automator.automate({}) is False
    assert automator.automate({"product_schema": None}) is False
    assert automator.automate({"product_schema": ""}) is False


def test_field_167_validation_and_scoring():
    automator = Field167Automator()

    # Valid bools
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    # Invalid types
    for invalid in [1, 0, 1.0, "true", "false", None, [True], {"product": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg or "bool" in msg.lower()

    # Scoring: 1.0 if True, else 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 168: review_schema (bool)
# ---------------------------------------------------------------------------


def test_field_168_standard_contract_and_provided():
    automator = Field168Automator()
    assert automator.field_id == 168
    assert automator.name == "Field 168 Automator"
    assert automator.field_name == "field_168"
    assert automator._key == "review_schema"
    assert automator._kind == "bool"

    # Direct value provided
    assert automator.automate({"review_schema": True}) is True
    assert automator.automate({"review_schema": False}) is False
    assert automator.automate({"review_schema": "true"}) is True
    assert automator.automate({"review_schema": "false"}) is False
    assert automator.automate({"review_schema": "1"}) is True
    assert automator.automate({"review_schema": "0"}) is False


def test_field_168_context_fallbacks_and_defaults():
    automator = Field168Automator()

    # Context fallbacks
    assert automator.automate({"has_review_schema": True}) is True
    assert automator.automate({"review": True}) is True
    assert automator.automate({"reviews_schema": "yes"}) is True
    assert automator.automate({"aggregate_rating": True}) is True
    assert automator.automate({"review_schema": None, "has_review_schema": True}) is True

    # Derived from schema_types
    assert automator.automate({"schema_types": ["WebPage", "Review"]}) is True
    assert automator.automate({"schema_types": ["AggregateRating"]}) is True
    assert automator.automate({"schemas": ["WebPage", "FAQPage"]}) is False
    assert automator.automate({"schema_types": "Review, Rating"}) is True

    # Default fallback: False
    assert automator.automate({}) is False
    assert automator.automate({"review_schema": None}) is False
    assert automator.automate({"review_schema": ""}) is False


def test_field_168_validation_and_scoring():
    automator = Field168Automator()

    # Valid bools
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    # Invalid types
    for invalid in [1, 0, 1.0, "true", "false", None, [True], {"review": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg or "bool" in msg.lower()

    # Scoring: 1.0 if True, else 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 169: software_schema (bool)
# ---------------------------------------------------------------------------


def test_field_169_standard_contract_and_provided():
    automator = Field169Automator()
    assert automator.field_id == 169
    assert automator.name == "Field 169 Automator"
    assert automator.field_name == "field_169"
    assert automator._key == "software_schema"
    assert automator._kind == "bool"

    # Direct value provided
    assert automator.automate({"software_schema": True}) is True
    assert automator.automate({"software_schema": False}) is False
    assert automator.automate({"software_schema": "true"}) is True
    assert automator.automate({"software_schema": "false"}) is False
    assert automator.automate({"software_schema": "1"}) is True
    assert automator.automate({"software_schema": "0"}) is False


def test_field_169_context_fallbacks_and_defaults():
    automator = Field169Automator()

    # Context fallbacks
    assert automator.automate({"has_software_schema": True}) is True
    assert automator.automate({"software": True}) is True
    assert automator.automate({"software_application_schema": "yes"}) is True
    assert automator.automate({"app_schema": True}) is True
    assert automator.automate({"software_schema": None, "has_software_schema": True}) is True

    # Derived from schema_types
    assert automator.automate({"schema_types": ["WebPage", "SoftwareApplication"]}) is True
    assert automator.automate({"schema_types": ["WebApplication"]}) is True
    assert automator.automate({"schemas": ["WebPage", "Article"]}) is False
    assert automator.automate({"schema_types": "SoftwareApplication, TechArticle"}) is True

    # Default fallback: False
    assert automator.automate({}) is False
    assert automator.automate({"software_schema": None}) is False
    assert automator.automate({"software_schema": ""}) is False


def test_field_169_validation_and_scoring():
    automator = Field169Automator()

    # Valid bools
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    # Invalid types
    for invalid in [1, 0, 1.0, "true", "false", None, [True], {"software": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg or "bool" in msg.lower()

    # Scoring: 1.0 if True, else 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 170: video_schema (bool)
# ---------------------------------------------------------------------------


def test_field_170_standard_contract_and_provided():
    automator = Field170Automator()
    assert automator.field_id == 170
    assert automator.name == "Field 170 Automator"
    assert automator.field_name == "field_170"
    assert automator._key == "video_schema"
    assert automator._kind == "bool"

    # Direct value provided
    assert automator.automate({"video_schema": True}) is True
    assert automator.automate({"video_schema": False}) is False
    assert automator.automate({"video_schema": "true"}) is True
    assert automator.automate({"video_schema": "false"}) is False
    assert automator.automate({"video_schema": "1"}) is True
    assert automator.automate({"video_schema": "0"}) is False


def test_field_170_context_fallbacks_and_defaults():
    automator = Field170Automator()

    # Context fallbacks
    assert automator.automate({"has_video_schema": True}) is True
    assert automator.automate({"video": True}) is True
    assert automator.automate({"video_object_schema": "yes"}) is True
    assert automator.automate({"video_schema": None, "has_video_schema": True}) is True

    # Derived from schema_types
    assert automator.automate({"schema_types": ["WebPage", "VideoObject"]}) is True
    assert automator.automate({"schemas": ["WebPage", "Organization"]}) is False
    assert automator.automate({"schema_types": "VideoObject, MediaObject"}) is True

    # Default fallback: False
    assert automator.automate({}) is False
    assert automator.automate({"video_schema": None}) is False
    assert automator.automate({"video_schema": ""}) is False


def test_field_170_validation_and_scoring():
    automator = Field170Automator()

    # Valid bools
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    # Invalid types
    for invalid in [1, 0, 1.0, "true", "false", None, [True], {"video": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg or "bool" in msg.lower()

    # Scoring: 1.0 if True, else 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4
