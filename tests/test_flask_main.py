"""
Tests for root service entrypoint (main.py).
"""

import pytest
from unittest.mock import patch, MagicMock, AsyncMock
pytest.importorskip("flask")
import main
from main import app, get_secret


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as client:
        yield client


def test_health_check(client):
    response = client.get("/health")
    assert response.status_code == 200
    data = response.get_json()
    assert data["status"] == "healthy"
    assert data["service"] == "seo-geo-framework"
    assert data["version"] == "1.0.0"
    assert "timestamp" in data


def test_analyze_seo_success(client):
    payload = {
        "url": "https://example.com/cloud-seo",
        "keywords": ["cloud seo", "enterprise architecture"],
        "topic": "Cloud SEO Architecture"
    }
    response = client.post("/api/v1/analyze", json=payload)
    assert response.status_code == 200
    data = response.get_json()
    assert data["status"] == "success"
    assert "analysis" in data
    analysis = data["analysis"]
    assert analysis["target_url"] == "https://example.com/cloud-seo"
    assert analysis["focus_keyword"] == "cloud seo"
    assert analysis["topic"] == "Cloud SEO Architecture"
    assert "h2_questions" in analysis
    assert len(analysis["h2_questions"]) > 0


def test_analyze_seo_string_keywords(client):
    payload = {
        "url": "https://example.com/string-kw",
        "keywords": "first keyword, second keyword",
        "topic": "String Keywords Topic"
    }
    response = client.post("/api/v1/analyze", json=payload)
    assert response.status_code == 200
    data = response.get_json()
    assert data["status"] == "success"
    assert data["analysis"]["focus_keyword"] == "first keyword"


def test_analyze_seo_empty_payload(client):
    response = client.post("/api/v1/analyze", json={})
    assert response.status_code == 200
    data = response.get_json()
    assert data["status"] == "success"
    analysis = data["analysis"]
    assert analysis["target_url"] == "https://example.com"
    assert analysis["focus_keyword"] == "seo"


def test_analyze_seo_exception_handling(client):
    with patch("src.orchestrator.SEOGEOOrchestrator.execute_phase", side_effect=RuntimeError("Simulated pipeline failure")):
        response = client.post("/api/v1/analyze", json={"url": "https://example.com/fail"})
        assert response.status_code == 500
        data = response.get_json()
        assert "error" in data
        assert "Simulated pipeline failure" in data["error"]


def test_analyze_seo_production_pipeline_branch(client, monkeypatch):
    monkeypatch.delenv("TESTING", raising=False)
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)

    mock_result = {
        "overall_status": "completed",
        "phases_executed": 10,
        "results": {"phase_0": {"status": "completed"}}
    }
    with patch("src.orchestrator.SEOGEOOrchestrator.execute_full_pipeline", new_callable=AsyncMock, return_value=mock_result):
        response = client.post("/api/v1/analyze", json={"url": "https://example.com/prod-test"})
        assert response.status_code == 200
        data = response.get_json()
        assert data["status"] == "success"
        assert data["analysis"]["phases_executed"] == 10


def test_get_secret_env_fallback(monkeypatch):
    monkeypatch.delenv("PROJECT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.setenv("TEST_API_KEY", "mock_secret_value_123")

    secret = get_secret("test_api_key")
    assert secret == "mock_secret_value_123"


def test_get_secret_with_project_id_success(monkeypatch):
    monkeypatch.setenv("PROJECT_ID", "test-gcp-project")
    mock_client = MagicMock()
    mock_version = MagicMock()
    mock_version.payload.data = b"secret_from_gcp"
    mock_client.access_secret_version.return_value = mock_version

    main._secret_client = mock_client
    try:
        secret = get_secret("api_token")
        assert secret == "secret_from_gcp"
    finally:
        main._secret_client = None


def test_get_secret_with_project_id_exception_fallback(monkeypatch):
    monkeypatch.setenv("PROJECT_ID", "test-gcp-project")
    monkeypatch.setenv("FAIL_TOKEN", "fallback_token_val")
    mock_client = MagicMock()
    mock_client.access_secret_version.side_effect = RuntimeError("GCP Secret error")

    main._secret_client = mock_client
    try:
        secret = get_secret("fail_token")
        assert secret == "fallback_token_val"
    finally:
        main._secret_client = None
