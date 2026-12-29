"""
Tests for Schema.org Structured Data & GEO Knowledge Graph Validation Engine (TASK-083).
"""

import json
import pytest
from fastapi.testclient import TestClient

from src.api.app import app
from src.api.schema_validator import SchemaValidatorEngine, SCHEMA_CATALOG
from src.api.schemas import (
    BreadcrumbItemInput,
    SchemaEnrichmentRequest,
    SchemaIssueSeverity,
    SchemaValidationRequest,
)


@pytest.fixture
def client():
    return TestClient(app)


# ---------------------------------------------------------------------------
# Unit Tests: Parsing, Entity Extraction & Date Validation
# ---------------------------------------------------------------------------

def test_parse_schema_input_dict():
    raw = {"@context": "https://schema.org", "@type": "Article", "headline": "Test"}
    data, err = SchemaValidatorEngine.parse_schema_input(raw)
    assert err is None
    assert data == raw


def test_parse_schema_input_json_str():
    raw_str = json.dumps({"@context": "https://schema.org", "@type": "Product", "name": "Tool"})
    data, err = SchemaValidatorEngine.parse_schema_input(raw_str)
    assert err is None
    assert data["@type"] == "Product"


def test_parse_schema_input_invalid_json():
    data, err = SchemaValidatorEngine.parse_schema_input("{invalid_json:")
    assert data is None
    assert "Invalid JSON syntax" in err


def test_parse_schema_input_non_object_json():
    data, err = SchemaValidatorEngine.parse_schema_input("[1, 2, 3]")
    assert data is None
    assert "must be a JSON object" in err


def test_parse_schema_input_invalid_type():
    data, err = SchemaValidatorEngine.parse_schema_input(12345)  # type: ignore
    assert data is None
    assert "must be a dictionary or a valid JSON string" in err


def test_extract_entities_root_and_graph():
    root_data = {"@context": "https://schema.org", "@type": "Article"}
    entities = SchemaValidatorEngine.extract_entities(root_data)
    assert len(entities) == 1
    assert entities[0][0] == "root"
    assert entities[0][1]["@type"] == "Article"

    graph_data = {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "Person", "name": "Alice"},
            {"@type": "Organization", "name": "Acme Corp"},
        ],
    }
    graph_entities = SchemaValidatorEngine.extract_entities(graph_data)
    assert len(graph_entities) == 2
    assert graph_entities[0][0] == "@graph[0]"
    assert graph_entities[1][0] == "@graph[1]"


def test_validate_date_formats():
    # Valid ISO date
    issues = SchemaValidatorEngine.validate_date("2026-09-06", "root.datePublished", "datePublished")
    assert len(issues) == 0

    # Valid ISO datetime with Z
    issues = SchemaValidatorEngine.validate_date("2026-09-06T12:00:00Z", "root.datePublished", "datePublished")
    assert len(issues) == 0

    # Valid ISO datetime with offset
    issues = SchemaValidatorEngine.validate_date("2026-09-06T12:00:00+01:00", "root.datePublished", "datePublished")
    assert len(issues) == 0

    # Invalid string format
    issues = SchemaValidatorEngine.validate_date("09/06/2026", "root.datePublished", "datePublished")
    assert len(issues) == 1
    assert issues[0].severity == SchemaIssueSeverity.ERROR
    assert "not valid ISO 8601" in issues[0].message

    # Invalid non-string
    issues = SchemaValidatorEngine.validate_date(20260906, "root.datePublished", "datePublished")
    assert len(issues) == 1
    assert issues[0].severity == SchemaIssueSeverity.ERROR
    assert "must be an ISO 8601 date string" in issues[0].message


# ---------------------------------------------------------------------------
# Unit Tests: Entity Validation & Rich Result Requirements
# ---------------------------------------------------------------------------

def test_validate_entity_missing_type():
    entity = {"name": "No Type"}
    summary, issues = SchemaValidatorEngine.validate_entity("root", entity, defined_ids=set())
    assert summary.is_valid is False
    assert summary.errors_count == 1
    assert any(i.field_name == "@type" and i.severity == SchemaIssueSeverity.ERROR for i in issues)


def test_validate_entity_article_missing_required():
    entity = {
        "@type": "Article",
        "headline": "Incomplete Article",
        # missing author, datePublished, publisher
    }
    summary, issues = SchemaValidatorEngine.validate_entity("root", entity, defined_ids=set())
    assert summary.is_valid is False
    assert summary.errors_count >= 3
    assert "author" in summary.missing_required_fields
    assert "datePublished" in summary.missing_required_fields
    assert "publisher" in summary.missing_required_fields


def test_validate_entity_freshness_warning():
    entity = {
        "@type": "Article",
        "headline": "Freshness Check",
        "author": {"@type": "Person", "name": "Jane"},
        "datePublished": "2026-01-01T00:00:00Z",
        "publisher": {"@type": "Organization", "name": "News Corp"},
        # missing dateModified
    }
    summary, issues = SchemaValidatorEngine.validate_entity("root", entity, defined_ids=set())
    assert summary.is_valid is True
    assert any(i.field_name == "dateModified" and i.severity == SchemaIssueSeverity.WARNING for i in issues)


def test_validate_faq_page_valid_and_invalid():
    # Empty mainEntity list
    invalid_faq = {
        "@type": "FAQPage",
        "mainEntity": [],
    }
    summary, issues = SchemaValidatorEngine.validate_entity("root", invalid_faq, defined_ids=set())
    assert any("must be a non-empty list" in i.message for i in issues)

    # Incomplete questions
    broken_questions_faq = {
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question"},  # missing name and acceptedAnswer
        ],
    }
    summary, issues = SchemaValidatorEngine.validate_entity("root", broken_questions_faq, defined_ids=set())
    assert any("missing 'name'" in i.message for i in issues)
    assert any("missing a valid 'acceptedAnswer.text'" in i.message for i in issues)

    # Valid FAQPage
    valid_faq = {
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": "What is Programmatic SEO?",
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": "Programmatic SEO is automated landing page generation at scale.",
                },
            }
        ],
    }
    summary, issues = SchemaValidatorEngine.validate_entity("root", valid_faq, defined_ids=set())
    assert summary.errors_count == 0


def test_validate_breadcrumb_list():
    # Invalid empty list
    invalid_bc = {
        "@type": "BreadcrumbList",
        "itemListElement": [],
    }
    summary, issues = SchemaValidatorEngine.validate_entity("root", invalid_bc, defined_ids=set())
    assert any("must be a non-empty list" in i.message for i in issues)

    # Valid list
    valid_bc = {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": "https://example.com"},
            {"@type": "ListItem", "position": 2, "name": "Docs", "item": "https://example.com/docs"},
        ],
    }
    summary, issues = SchemaValidatorEngine.validate_entity("root", valid_bc, defined_ids=set())
    assert summary.errors_count == 0


def test_validate_dangling_id_reference():
    entity = {
        "@type": "Article",
        "headline": "Dangling Ref Test",
        "author": {"@id": "https://example.com/#author-alice"},
        "publisher": {"@type": "Organization", "name": "Acme"},
        "datePublished": "2026-09-06",
    }
    # defined_ids does NOT include author-alice
    defined_ids = {"https://example.com/#org-acme"}
    summary, issues = SchemaValidatorEngine.validate_entity("root", entity, defined_ids=defined_ids)
    assert any("Dangling reference" in i.message for i in issues)


# ---------------------------------------------------------------------------
# Unit Tests: GEO Scoring & Auto-Remediation
# ---------------------------------------------------------------------------

def test_compute_geo_score():
    # High score entity graph: Article with datePublished + dateModified, canonical URL, author sameAs, publisher logo
    entities = [
        {
            "@type": "Article",
            "url": "https://example.com/guide",
            "datePublished": "2026-09-01T00:00:00Z",
            "dateModified": "2026-09-06T00:00:00Z",
        },
        {
            "@type": "Person",
            "name": "Dr. Smith",
            "sameAs": ["https://wikidata.org/wiki/Q12345"],
            "knowsAbout": ["SEO", "Information Retrieval"],
        },
        {
            "@type": "Organization",
            "name": "Acme Corp",
            "logo": "https://example.com/logo.png",
            "sameAs": ["https://twitter.com/acme"],
        },
        {
            "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": 1, "name": "Home", "item": "https://example.com"}],
        },
    ]
    issues = []
    score = SchemaValidatorEngine.compute_geo_score(entities, issues)
    assert score >= 90.0


def test_remediate_schema():
    dirty_schema = {
        "@type": "Article",
        "headline": "Clean Up Needed",
        "datePublished": "2026-09-06",  # date only
        # missing @context and dateModified
    }
    remediated = SchemaValidatorEngine.remediate_schema(dirty_schema)
    assert remediated["@context"] == "https://schema.org"
    assert remediated["dateModified"] == "2026-09-06T00:00:00Z"
    assert remediated["datePublished"] == "2026-09-06T00:00:00Z"


def test_enrich_schema_e2e():
    base = {
        "@type": "Article",
        "headline": "Modern SEO Framework",
        "datePublished": "2026-09-01T00:00:00Z",
        "dateModified": "2026-09-06T00:00:00Z",
    }
    req = SchemaEnrichmentRequest(
        base_schema=base,
        author_name="Alice Engineer",
        author_same_as=["https://linkedin.com/in/alice-eng"],
        publisher_name="TechCorp Media",
        publisher_logo_url="https://techcorp.com/logo.png",
        canonical_url="https://techcorp.com/seo-framework",
        breadcrumbs=[
            BreadcrumbItemInput(name="Home", url="https://techcorp.com"),
            BreadcrumbItemInput(name="Framework", url="https://techcorp.com/seo-framework"),
        ],
    )
    resp = SchemaValidatorEngine.enrich_schema(req)
    assert "@graph" in resp.enriched_schema
    assert len(resp.entities_added) >= 3
    assert resp.geo_score_after > resp.geo_score_before


# ---------------------------------------------------------------------------
# Integration Tests: FastAPI Endpoints
# ---------------------------------------------------------------------------

def test_route_validate_schema_valid_dict(client):
    payload = {
        "schema_data": {
            "@context": "https://schema.org",
            "@type": "Product",
            "name": "Super SEO Suite",
            "description": "Enterprise SEO automation tool",
        },
        "target_url": "https://example.com/product",
        "auto_remediate": False,
    }
    resp = client.post("/api/v1/schemas/validate", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["is_valid"] is True
    assert data["total_entities"] == 1
    assert data["geo_entity_score"] > 0.0


def test_route_validate_schema_valid_json_string(client):
    schema_dict = {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": "Acme Global",
        "url": "https://acme.com",
    }
    payload = {
        "schema_data": json.dumps(schema_dict),
        "auto_remediate": True,
    }
    resp = client.post("/api/v1/schemas/validate", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["is_valid"] is True
    assert data["remediated_schema"] is not None


def test_route_validate_schema_invalid_syntax(client):
    payload = {
        "schema_data": "{bad_json:true",
    }
    resp = client.post("/api/v1/schemas/validate", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["is_valid"] is False
    assert len(data["issues"]) > 0
    assert "Invalid JSON syntax" in data["issues"][0]["message"]


def test_route_enrich_schema(client):
    payload = {
        "base_schema": {
            "@type": "Article",
            "headline": "Enterprise Search In 2026",
            "datePublished": "2026-08-15T10:00:00Z",
        },
        "author_name": "Bob Analyst",
        "author_same_as": ["https://twitter.com/bob_analyst"],
        "publisher_name": "Search Today",
        "canonical_url": "https://searchtoday.com/enterprise-search-2026",
    }
    resp = client.post("/api/v1/schemas/enrich", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert "@graph" in data["enriched_schema"]
    assert data["geo_score_after"] > data["geo_score_before"]


def test_route_get_schema_catalog(client):
    resp = client.get("/api/v1/schemas/catalog")
    assert resp.status_code == 200
    data = resp.json()
    assert data["catalog_types_count"] == len(SCHEMA_CATALOG)
    assert "Article" in data["supported_types"]
    assert "geo_scoring_breakdown" in data
