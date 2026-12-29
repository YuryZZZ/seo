"""
Comprehensive Test Suite for Schema.org & GEO Knowledge Graph Validation Engine (TASK-083).
"""

import json
from fastapi.testclient import TestClient
import pytest

from src.api.main import app
from src.api.schemas import (
    BreadcrumbItemInput,
    SchemaEnrichmentRequest,
    SchemaIssueSeverity,
    SchemaValidationRequest,
)
from src.api.schema_validator import SchemaValidatorEngine


@pytest.fixture
def client():
    return TestClient(app)


def test_parse_schema_input_valid_and_invalid():
    # Valid dict
    data, err = SchemaValidatorEngine.parse_schema_input({"@type": "Article"})
    assert err is None
    assert data == {"@type": "Article"}

    # Valid JSON string
    json_str = json.dumps({"@type": "NewsArticle", "headline": "SEO Update"})
    data, err = SchemaValidatorEngine.parse_schema_input(json_str)
    assert err is None
    assert data["@type"] == "NewsArticle"

    # Non-dict JSON string
    data, err = SchemaValidatorEngine.parse_schema_input('["not", "a", "dict"]')
    assert err is not None
    assert "JSON object" in err

    # Invalid JSON syntax
    data, err = SchemaValidatorEngine.parse_schema_input('{broken json')
    assert err is not None
    assert "Invalid JSON syntax" in err

    # Unsupported type
    data, err = SchemaValidatorEngine.parse_schema_input(12345)  # type: ignore
    assert err is not None
    assert "dictionary or a valid JSON string" in err


def test_extract_entities_single_and_graph():
    # Single entity
    single = {"@type": "WebPage", "name": "Home"}
    ents = SchemaValidatorEngine.extract_entities(single)
    assert len(ents) == 1
    assert ents[0][0] == "root"
    assert ents[0][1]["@type"] == "WebPage"

    # Multi-node @graph
    graph = {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "Article", "headline": "Post 1"},
            {"@type": "Person", "name": "Jane Author"},
            {"@type": "Organization", "name": "Acme Inc"},
        ],
    }
    ents = SchemaValidatorEngine.extract_entities(graph)
    assert len(ents) == 3
    assert ents[0][0] == "@graph[0]"
    assert ents[1][0] == "@graph[1]"
    assert ents[2][0] == "@graph[2]"


def test_validate_date_formats():
    # Valid ISO dates
    assert len(SchemaValidatorEngine.validate_date("2026-09-06", "root.date", "date")) == 0
    assert len(SchemaValidatorEngine.validate_date("2026-09-06T12:30:00Z", "root.date", "date")) == 0
    assert len(SchemaValidatorEngine.validate_date("2026-09-06T12:30:00+01:00", "root.date", "date")) == 0

    # Invalid ISO date string
    issues = SchemaValidatorEngine.validate_date("09/06/2026", "root.date", "date")
    assert len(issues) == 1
    assert issues[0].severity == SchemaIssueSeverity.ERROR
    assert "is not valid ISO 8601" in issues[0].message

    # Non-string date
    issues = SchemaValidatorEngine.validate_date(20260906, "root.date", "date")
    assert len(issues) == 1
    assert issues[0].severity == SchemaIssueSeverity.ERROR
    assert "must be an ISO 8601 date string" in issues[0].message


def test_validate_article_missing_required():
    req = SchemaValidationRequest(
        schema_data={
            "@context": "https://schema.org",
            "@type": "Article",
            # missing headline, author, datePublished, publisher
        }
    )
    report = SchemaValidatorEngine.validate(req)
    assert report.is_valid is False
    assert report.total_entities == 1
    summary = report.entity_summaries[0]
    assert "headline" in summary.missing_required_fields
    assert "author" in summary.missing_required_fields
    assert "datePublished" in summary.missing_required_fields
    assert "publisher" in summary.missing_required_fields
    assert report.geo_entity_score < 40.0


def test_validate_article_full_rich_result():
    req = SchemaValidationRequest(
        schema_data={
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": "Advanced Programmatic SEO 2026",
            "author": {
                "@type": "Person",
                "name": "Jane Doe",
                "sameAs": ["https://twitter.com/janedoe", "https://linkedin.com/in/janedoe"],
            },
            "publisher": {
                "@type": "Organization",
                "name": "Acme SEO",
                "logo": "https://acme.com/logo.png",
            },
            "datePublished": "2026-09-01T08:00:00Z",
            "dateModified": "2026-09-06T10:00:00Z",
            "image": "https://acme.com/featured.png",
            "description": "Comprehensive guide to GEO and programmatic architecture.",
            "mainEntityOfPage": "https://acme.com/seo-2026",
        }
    )
    report = SchemaValidatorEngine.validate(req)
    assert report.is_valid is True
    assert report.geo_entity_score >= 85.0
    assert len([i for i in report.issues if i.severity == SchemaIssueSeverity.ERROR]) == 0


def test_validate_faq_page_valid_and_invalid():
    # Invalid FAQPage (empty mainEntity)
    req_invalid = SchemaValidationRequest(
        schema_data={
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [],
        }
    )
    report_inv = SchemaValidatorEngine.validate(req_invalid)
    assert report_inv.is_valid is False
    assert any("non-empty list" in i.message for i in report_inv.issues)

    # Valid FAQPage
    req_valid = SchemaValidationRequest(
        schema_data={
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": "What is GEO?",
                    "acceptedAnswer": {
                        "@type": "Answer",
                        "text": "Generative Engine Optimization optimizes for LLMs and AI overviews.",
                    },
                }
            ],
        }
    )
    report_val = SchemaValidatorEngine.validate(req_valid)
    assert report_val.is_valid is True


def test_validate_breadcrumb_list():
    # Empty itemListElement
    req_inv = SchemaValidationRequest(
        schema_data={
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": [],
        }
    )
    report_inv = SchemaValidatorEngine.validate(req_inv)
    assert report_inv.is_valid is False

    # Valid BreadcrumbList
    req_val = SchemaValidationRequest(
        schema_data={
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Home", "item": "https://example.com"},
                {"@type": "ListItem", "position": 2, "name": "Blog", "item": "https://example.com/blog"},
            ],
        }
    )
    report_val = SchemaValidatorEngine.validate(req_val)
    assert report_val.is_valid is True


def test_dangling_id_detection():
    # Dangling reference: author references https://example.com/#missing-author
    req = SchemaValidationRequest(
        schema_data={
            "@context": "https://schema.org",
            "@graph": [
                {
                    "@type": "Article",
                    "@id": "https://example.com/#article",
                    "headline": "Post",
                    "author": {"@id": "https://example.com/#missing-author"},
                    "datePublished": "2026-09-01",
                    "publisher": {"@id": "https://example.com/#publisher"},
                },
                {
                    "@type": "Organization",
                    "@id": "https://example.com/#publisher",
                    "name": "Acme",
                },
            ],
        }
    )
    report = SchemaValidatorEngine.validate(req)
    assert any("Dangling reference" in i.message and "missing-author" in i.message for i in report.issues)


def test_auto_remediate_schema():
    # Schema without @context, missing dateModified, unformatted date
    data = {
        "@type": "Article",
        "headline": "Clean Auto-Remediation",
        "author": "Tech Team",
        "datePublished": "2026-09-06",
        "publisher": "Acme Media",
    }
    remediated = SchemaValidatorEngine.remediate_schema(data)
    assert remediated["@context"] == "https://schema.org"
    assert remediated["datePublished"] == "2026-09-06T00:00:00Z"
    assert remediated["dateModified"] == "2026-09-06T00:00:00Z"


def test_enrich_schema():
    base = {
        "@type": "Article",
        "headline": "State of Enterprise Search 2026",
        "datePublished": "2026-09-01T00:00:00Z",
    }
    req = SchemaEnrichmentRequest(
        base_schema=base,
        author_name="Dr. Alan Turing",
        author_same_as=["https://wikidata.org/wiki/Q7251", "https://en.wikipedia.org/wiki/Alan_Turing"],
        publisher_name="Institute of AI",
        publisher_logo_url="https://ai.org/logo.png",
        publisher_same_as=["https://linkedin.com/company/institute-of-ai"],
        canonical_url="https://ai.org/research/search-2026",
        breadcrumbs=[
            BreadcrumbItemInput(name="Home", url="https://ai.org"),
            BreadcrumbItemInput(name="Research", url="https://ai.org/research"),
        ],
    )
    res = SchemaValidatorEngine.enrich_schema(req)
    assert res.geo_score_after > res.geo_score_before
    assert any("Person" in e for e in res.entities_added)
    assert any("Organization" in e for e in res.entities_added)
    assert any("BreadcrumbList" in e for e in res.entities_added)
    assert "@graph" in res.enriched_schema
    assert len(res.enriched_schema["@graph"]) >= 4


def test_route_validate_endpoint_success(client):
    payload = {
        "schema_data": {
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": "FastAPI Route Validation Test",
            "author": {"@type": "Person", "name": "Dev Tester"},
            "publisher": {"@type": "Organization", "name": "FastAPI Lab"},
            "datePublished": "2026-09-06T12:00:00Z",
        },
        "target_url": "https://example.com/test",
        "auto_remediate": True,
    }
    response = client.post("/api/v1/schemas/validate", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["is_valid"] is True
    assert data["total_entities"] == 1
    assert data["remediated_schema"] is not None
    assert "geo_entity_score" in data


def test_route_enrich_endpoint_success(client):
    payload = {
        "base_schema": {
            "@type": "Article",
            "headline": "Enrichment Route Test",
            "datePublished": "2026-09-06T00:00:00Z",
        },
        "author_name": "Sarah Connor",
        "author_same_as": ["https://twitter.com/sarahconnor"],
        "publisher_name": "Cyberdyne Media",
        "publisher_logo_url": "https://cyberdyne.com/logo.png",
        "canonical_url": "https://cyberdyne.com/articles/t800",
        "breadcrumbs": [
            {"name": "Home", "url": "https://cyberdyne.com"},
            {"name": "Articles", "url": "https://cyberdyne.com/articles"},
        ],
    }
    response = client.post("/api/v1/schemas/enrich", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["geo_score_after"] > data["geo_score_before"]
    assert len(data["entities_added"]) >= 3


def test_route_catalog_endpoint_success(client):
    response = client.get("/api/v1/schemas/catalog")
    assert response.status_code == 200
    data = response.json()
    assert data["catalog_types_count"] >= 10
    assert "Article" in data["supported_types"]
    assert "FAQPage" in data["supported_types"]
    assert "geo_scoring_breakdown" in data


def test_route_validation_invalid_json_string(client):
    payload = {
        "schema_data": "NOT_JSON_AT_ALL{",
    }
    response = client.post("/api/v1/schemas/validate", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["is_valid"] is False
    assert data["total_entities"] == 0
    assert len(data["issues"]) > 0
    assert "Invalid JSON syntax" in data["issues"][0]["message"]
