"""
End-to-end production smoke test suite for SEO/GEO Framework.
Validates FastAPI (src.api.main), Flask (main), and SEOGEOOrchestrator integration.
"""

import pytest
pytest.importorskip("flask")
from fastapi.testclient import TestClient
from src.api.main import app as fastapi_app
from main import app as flask_app


@pytest.fixture
def fast_client():
    return TestClient(fastapi_app)


@pytest.fixture
def flask_client():
    flask_app.config["TESTING"] = True
    with flask_app.test_client() as client:
        yield client


class TestFastAPIProductionSmoke:
    """Smoke tests for the primary FastAPI production service."""

    def test_root_metadata_endpoint(self, fast_client):
        response = fast_client.get("/")
        assert response.status_code == 200
        data = response.json()
        assert "name" in data
        assert "version" in data
        assert data["docs"] == "/docs"
        assert data["openapi"] == "/openapi.json"

    def test_health_and_readiness_probes(self, fast_client):
        health_resp = fast_client.get("/api/v1/health")
        assert health_resp.status_code == 200
        assert health_resp.json()["status"] == "healthy"
        assert health_resp.json()["version"] == "1.0.0"

        ready_resp = fast_client.get("/api/v1/ready")
        assert ready_resp.status_code == 200
        assert ready_resp.json()["status"] == "ready"

    def test_metrics_endpoint(self, fast_client):
        metrics_resp = fast_client.get("/api/v1/metrics")
        assert metrics_resp.status_code == 200
        data = metrics_resp.json()
        assert "agents_available" in data
        assert data["agents_available"] >= 6

    def test_agents_registry_endpoint(self, fast_client):
        agents_resp = fast_client.get("/api/v1/agents")
        assert agents_resp.status_code == 200
        agents = agents_resp.json()
        assert isinstance(agents, list)
        agent_names = [a["agent_name"] for a in agents]
        assert "master_copywriter" in agent_names
        assert "ia_architect" in agent_names

    def test_e2e_job_lifecycle_with_orchestrator(self, fast_client):
        # 1. Submit job
        submit_resp = fast_client.post("/api/v1/jobs", json={
            "topic": "Generative Engine Optimization Best Practices",
            "keywords": ["generative engine optimization", "geo seo"],
            "content_type": "blog",
            "target_audience": "Technical SEO Directors"
        })
        assert submit_resp.status_code == 201
        job_id = submit_resp.json()["job_id"]
        assert submit_resp.json()["status"] == "pending"

        # 2. Retrieve completed job
        get_resp = fast_client.get(f"/api/v1/jobs/{job_id}")
        assert get_resp.status_code == 200
        job_data = get_resp.json()
        assert job_data["status"] == "completed"
        assert job_data["result"] is not None

        result = job_data["result"]
        assert result["focus_keyword"] == "generative engine optimization"
        assert "generative-engine-optimization-best-practices" in result["canonical_url"]
        assert result["bluf_paragraph"] is not None
        assert len(result["bluf_paragraph"]) > 20
        assert "## Summary" in result["post_content"]
        assert result["schema_type"] == "Article"

    def test_framework_generation_smoke(self, fast_client):
        resp = fast_client.post("/api/v1/framework/seo", json={
            "topic": "Entity SEO Strategy",
            "base_url": "https://example.com",
            "write_artifacts": False,
            "target_keyword_count": 100,
            "target_topic_count": 12,
            "max_spokes_per_cluster": 4,
            "max_repository_terms": 200
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "success"
        assert "entity seo strategy" in data["topic"].lower()
        assert data["keywords"] > 0



class TestFlaskProductionSmoke:
    """Smoke tests for the root Flask service."""

    def test_flask_health_endpoint(self, flask_client):
        response = flask_client.get("/health")
        assert response.status_code == 200
        data = response.get_json()
        assert data["status"] == "healthy"
        assert data["service"] == "seo-geo-framework"

    def test_flask_analyze_seo_endpoint(self, flask_client):
        response = flask_client.post("/api/v1/analyze", json={
            "url": "https://example.com/entity-optimization",
            "keywords": ["entity search", "knowledge graph"],
            "topic": "Entity Optimization in Search"
        })
        assert response.status_code == 200
        data = response.get_json()
        assert data["status"] == "success"
        analysis = data["analysis"]
        assert analysis["overall_status"] == "completed"
        assert analysis["target_url"] == "https://example.com/entity-optimization"
        assert analysis["focus_keyword"] == "entity search"
        assert len(analysis["h2_questions"]) > 0
        assert "bluf" in analysis
