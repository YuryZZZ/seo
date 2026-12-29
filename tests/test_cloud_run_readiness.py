"""Tests for Cloud Run / Docker readiness of seo-geo-framework (src.api.main)."""

import runpy
from unittest.mock import patch
from fastapi.testclient import TestClient

from src.api.main import app
from src.api.routes import framework as framework_route
from src.pseo_engine import PSEOEngine


client = TestClient(app)


def test_root_health_endpoint_returns_200():
    """Verify /health returns 200 OK for Cloud Run startup/liveness probes."""
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "healthy"
    assert data["service"] == "seo-geo-framework"
    assert "version" in data
    assert "timestamp" in data


def test_v1_health_and_ready_endpoints():
    """Verify /ready, /api/v1/health, and /api/v1/ready return 200 OK."""
    root_ready = client.get("/ready")
    assert root_ready.status_code == 200
    assert root_ready.json()["status"] == "ready"
    assert client.get("/api/v1/health").status_code == 200
    ready = client.get("/api/v1/ready")
    assert ready.status_code == 200
    assert ready.json()["status"] == "ready"


def test_framework_route_without_scripts_package():
    """Verify framework route degrades gracefully when scripts/ is not copied into Docker image."""
    mock_pkg = {
        "topic": "technical seo",
        "framework_type": "generic_seo_templates_and_apps",
        "keyword_universe": [{"keyword": "technical seo"}],
        "research_dossier": {"topics": [{"topic_name": "crawlability"}]},
        "coverage_matrix": [],
        "template_library": [],
        "app_flows": [],
    }
    with patch.object(framework_route, "generate_framework_artifacts", None), patch.object(
        framework_route.KeywordResearcher, "build_seo_template_framework", return_value=mock_pkg
    ):
        resp_inline = client.post(
            "/api/v1/framework/seo",
            json={
                "topic": "technical seo",
                "base_url": "https://example.com",
                "write_artifacts": False,
            },
        )
        assert resp_inline.status_code == 200
        assert resp_inline.json()["status"] == "success"
        assert resp_inline.json()["keywords"] == 1

        resp_artifacts = client.post(
            "/api/v1/framework/seo",
            json={
                "topic": "technical seo",
                "base_url": "https://example.com",
                "write_artifacts": True,
            },
        )
        assert resp_artifacts.status_code == 503

    with patch.object(framework_route, "generate_drafts_from_package_file", None):
        resp_drafts = client.post(
            "/api/v1/framework/seo/drafts",
            json={"topic": "technical seo", "base_url": "https://example.com"},
        )
        assert resp_drafts.status_code == 503


def test_pseo_engine_renders_variables_without_external_jinja():
    """Verify PSEOEngine renders templates cleanly even in minimal environments."""
    engine = PSEOEngine(
        title_template="Best {{ service }} in {{ location }}",
        meta_desc_template="Contact {{ company.name }} for {{ service }}",
        h1_template="{{ service }} Guide",
        body_template="Starting at {{ price }}.",
    )
    rendered = engine.render_page(
        {
            "service": "Roofing",
            "location": "London",
            "price": "£500",
            "company": {"name": "Red Builders"},
        },
        spin=False,
    )
    assert rendered["title"] == "Best Roofing in London"
    assert rendered["meta_description"] == "Contact Red Builders for Roofing"
    assert rendered["h1"] == "Roofing Guide"
    assert rendered["body"] == "Starting at £500."


def test_api_main_entrypoint_launches_uvicorn_with_port(monkeypatch):
    """Verify python src/api/main.py invokes uvicorn.run on PORT env var (default 8000)."""
    monkeypatch.setenv("PORT", "8080")
    with patch("uvicorn.run") as mock_run:
        runpy.run_module("src.api.main", run_name="__main__")
        mock_run.assert_called_once()
        _, kwargs = mock_run.call_args
        assert kwargs["host"] == "0.0.0.0"
        assert kwargs["port"] == 8080

    monkeypatch.delenv("PORT", raising=False)
    with patch("uvicorn.run") as mock_run:
        runpy.run_module("src.api.main", run_name="__main__")
        mock_run.assert_called_once()
        _, kwargs = mock_run.call_args
        assert kwargs["port"] == 8000
