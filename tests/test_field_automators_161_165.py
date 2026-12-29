"""Tests for Field Automators 161 to 165.

Covers:
- Field161Automator (schema_types: array)
- Field162Automator (faq_schema: bool)
- Field163Automator (howto_schema: bool)
- Field164Automator (recipe_schema: bool)
- Field165Automator (job_posting_schema: bool)
"""

import pytest

from src.automation.field_automators.field_161_automator import Field161Automator
from src.automation.field_automators.field_162_automator import Field162Automator
from src.automation.field_automators.field_163_automator import Field163Automator
from src.automation.field_automators.field_164_automator import Field164Automator
from src.automation.field_automators.field_165_automator import Field165Automator


# ---------------------------------------------------------------------------
# Field 161: schema_types (array)
# ---------------------------------------------------------------------------


def test_field_161_standard_contract_and_provided():
    automator = Field161Automator()
    assert automator.field_id == 161
    assert automator.name == "Field 161 Automator"
    assert automator.field_name == "field_161"
    assert automator._key == "schema_types"
    assert automator._kind == "array"

    # Direct value provided
    assert automator.automate({"schema_types": ["Article", "BreadcrumbList"]}) == [
        "Article",
        "BreadcrumbList",
    ]
    assert automator.automate({"schema_types": "Article, Organization, WebPage"}) == [
        "Article",
        "Organization",
        "WebPage",
    ]
    assert automator.automate({"schema_types": ("Product", "Review")}) == [
        "Product",
        "Review",
    ]


def test_field_161_context_fallbacks_and_defaults():
    automator = Field161Automator()

    # Context aliases
    assert automator.automate({"schemas": ["LocalBusiness"]}) == ["LocalBusiness"]
    assert automator.automate({"structured_data_types": "Event, Place"}) == [
        "Event",
        "Place",
    ]
    assert automator.automate({"json_ld_types": ["Recipe"]}) == ["Recipe"]

    # Structured data object extraction
    assert automator.automate({"schema": {"@type": "FAQPage", "mainEntity": []}}) == [
        "FAQPage",
        "mainEntity",
    ]
    assert automator.automate(
        {"structured_data": [{"@type": "HowTo"}, {"@type": "VideoObject"}]}
    ) == ["HowTo", "VideoObject"]

    # Default fallback: ["WebPage", "Organization"]
    assert automator.automate({}) == ["WebPage", "Organization"]
    assert automator.automate({"schema_types": None}) == ["WebPage", "Organization"]
    assert automator.automate({"schema_types": ""}) == ["WebPage", "Organization"]


def test_field_161_validation_and_scoring():
    automator = Field161Automator()

    # Valid lists
    valid, msg = automator.validate(["WebPage", "Organization"])
    assert valid and msg == ""

    valid, msg = automator.validate([])
    assert valid and msg == ""

    # Invalid types
    for invalid in ["WebPage", 123, 4.5, True, False, None, {"type": "WebPage"}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected list" in msg or "list" in msg.lower()

    # Scoring: length >= 3 -> 1.0; length >= 1 -> 0.6; length == 0 -> 0.2
    assert automator.score(["WebPage", "Organization", "Article"]) == 1.0
    assert automator.score(["WebPage", "Organization"]) == 0.6
    assert automator.score(["WebPage"]) == 0.6
    assert automator.score([]) == 0.2


# ---------------------------------------------------------------------------
# Field 162: faq_schema (bool)
# ---------------------------------------------------------------------------


def test_field_162_standard_contract_and_provided():
    automator = Field162Automator()
    assert automator.field_id == 162
    assert automator.name == "Field 162 Automator"
    assert automator.field_name == "field_162"
    assert automator._key == "faq_schema"
    assert automator._kind == "bool"

    # Direct value provided
    assert automator.automate({"faq_schema": True}) is True
    assert automator.automate({"faq_schema": False}) is False
    assert automator.automate({"faq_schema": "true"}) is True
    assert automator.automate({"faq_schema": "false"}) is False
    assert automator.automate({"faq_schema": "1"}) is True
    assert automator.automate({"faq_schema": "0"}) is False


def test_field_162_context_fallbacks_and_defaults():
    automator = Field162Automator()

    # Context fallbacks
    assert automator.automate({"has_faq_schema": True}) is True
    assert automator.automate({"faq_page": True}) is True
    assert automator.automate({"faq": "yes"}) is True

    # Derived from schema_types
    assert automator.automate({"schema_types": ["WebPage", "FAQPage"]}) is True
    assert automator.automate({"schemas": ["WebPage", "Article"]}) is False
    assert automator.automate({"schema_types": "FAQPage, BreadcrumbList"}) is True

    # Default fallback: False
    assert automator.automate({}) is False
    assert automator.automate({"faq_schema": None}) is False
    assert automator.automate({"faq_schema": ""}) is False


def test_field_162_validation_and_scoring():
    automator = Field162Automator()

    # Valid bools
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    # Invalid types
    for invalid in [1, 0, 1.0, "true", "false", None, [True], {"faq": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg or "bool" in msg.lower()

    # Scoring: 1.0 if True, else 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 163: howto_schema (bool)
# ---------------------------------------------------------------------------


def test_field_163_standard_contract_and_provided():
    automator = Field163Automator()
    assert automator.field_id == 163
    assert automator.name == "Field 163 Automator"
    assert automator.field_name == "field_163"
    assert automator._key == "howto_schema"
    assert automator._kind == "bool"

    # Direct value provided
    assert automator.automate({"howto_schema": True}) is True
    assert automator.automate({"howto_schema": False}) is False
    assert automator.automate({"howto_schema": "true"}) is True
    assert automator.automate({"howto_schema": "0"}) is False


def test_field_163_context_fallbacks_and_defaults():
    automator = Field163Automator()

    # Context fallbacks
    assert automator.automate({"has_howto_schema": True}) is True
    assert automator.automate({"howto": "true"}) is True
    assert automator.automate({"how_to_schema": True}) is True

    # Derived from schema_types
    assert automator.automate({"schema_types": ["WebPage", "HowTo"]}) is True
    assert automator.automate({"schemas": ["WebPage", "Article"]}) is False
    assert automator.automate({"schema_types": "How-To, Organization"}) is True

    # Default fallback: False
    assert automator.automate({}) is False
    assert automator.automate({"howto_schema": None}) is False
    assert automator.automate({"howto_schema": ""}) is False


def test_field_163_validation_and_scoring():
    automator = Field163Automator()

    # Valid bools
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    # Invalid types
    for invalid in [1, 0, 1.0, "true", "false", None, [True], {"howto": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg or "bool" in msg.lower()

    # Scoring: 1.0 if True, else 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 164: recipe_schema (bool)
# ---------------------------------------------------------------------------


def test_field_164_standard_contract_and_provided():
    automator = Field164Automator()
    assert automator.field_id == 164
    assert automator.name == "Field 164 Automator"
    assert automator.field_name == "field_164"
    assert automator._key == "recipe_schema"
    assert automator._kind == "bool"

    # Direct value provided
    assert automator.automate({"recipe_schema": True}) is True
    assert automator.automate({"recipe_schema": False}) is False
    assert automator.automate({"recipe_schema": "yes"}) is True
    assert automator.automate({"recipe_schema": "no"}) is False


def test_field_164_context_fallbacks_and_defaults():
    automator = Field164Automator()

    # Context fallbacks
    assert automator.automate({"has_recipe_schema": True}) is True
    assert automator.automate({"recipe": "true"}) is True

    # Derived from schema_types
    assert automator.automate({"schema_types": ["Recipe", "WebPage"]}) is True
    assert automator.automate({"schemas": ["WebPage", "Article"]}) is False
    assert automator.automate({"schema_types": "Recipe, BreadcrumbList"}) is True

    # Default fallback: False
    assert automator.automate({}) is False
    assert automator.automate({"recipe_schema": None}) is False
    assert automator.automate({"recipe_schema": ""}) is False


def test_field_164_validation_and_scoring():
    automator = Field164Automator()

    # Valid bools
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    # Invalid types
    for invalid in [1, 0, 1.0, "true", "false", None, [True], {"recipe": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg or "bool" in msg.lower()

    # Scoring: 1.0 if True, else 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 165: job_posting_schema (bool)
# ---------------------------------------------------------------------------


def test_field_165_standard_contract_and_provided():
    automator = Field165Automator()
    assert automator.field_id == 165
    assert automator.name == "Field 165 Automator"
    assert automator.field_name == "field_165"
    assert automator._key == "job_posting_schema"
    assert automator._kind == "bool"

    # Direct value provided
    assert automator.automate({"job_posting_schema": True}) is True
    assert automator.automate({"job_posting_schema": False}) is False
    assert automator.automate({"job_posting_schema": "1"}) is True
    assert automator.automate({"job_posting_schema": "0"}) is False


def test_field_165_context_fallbacks_and_defaults():
    automator = Field165Automator()

    # Context fallbacks
    assert automator.automate({"has_job_posting_schema": True}) is True
    assert automator.automate({"job_posting": "true"}) is True
    assert automator.automate({"job_schema": True}) is True

    # Derived from schema_types
    assert automator.automate({"schema_types": ["JobPosting", "WebPage"]}) is True
    assert automator.automate({"schemas": ["WebPage", "Article"]}) is False
    assert automator.automate({"schema_types": "JobPosting, Organization"}) is True

    # Default fallback: False
    assert automator.automate({}) is False
    assert automator.automate({"job_posting_schema": None}) is False
    assert automator.automate({"job_posting_schema": ""}) is False


def test_field_165_validation_and_scoring():
    automator = Field165Automator()

    # Valid bools
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    # Invalid types
    for invalid in [1, 0, 1.0, "true", "false", None, [True], {"job": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg or "bool" in msg.lower()

    # Scoring: 1.0 if True, else 0.4
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4
