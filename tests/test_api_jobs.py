import pytest
from fastapi.testclient import TestClient
from uuid import UUID
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from src.api.main import app

client = TestClient(app)

class TestJobsEndpoints:
    def test_submit_job(self):
        response = client.post("/api/v1/jobs", json={
            "topic": "Test SEO Article",
            "keywords": ["seo", "optimization"],
            "content_type": "blog"
        })
        assert response.status_code == 201
        data = response.json()
        assert "job_id" in data
        assert data["status"] == "pending"

    def test_submit_job_with_all_fields(self):
        response = client.post("/api/v1/jobs", json={
            "topic": "Complete Test Article",
            "keywords": ["seo"],
            "content_type": "product_page",
            "target_audience": "marketers",
            "tone": "persuasive",
            "priority": 5
        })
        assert response.status_code == 201

    def test_submit_job_rejects_invalid_content_type(self):
        response = client.post("/api/v1/jobs", json={
            "topic": "Test Article",
            "keywords": ["seo"],
            "content_type": "invalid_type"
        })
        assert response.status_code == 422

    def test_get_job_not_found(self):
        fake_id = "12345678-1234-5678-1234-567812345678"
        response = client.get(f"/api/v1/jobs/{fake_id}")
        assert response.status_code == 404

    def test_list_jobs_empty(self):
        response = client.get("/api/v1/jobs")
        assert response.status_code == 200
        data = response.json()
        assert "jobs" in data
        assert "total" in data

    def test_list_jobs_with_pagination(self):
        response = client.get("/api/v1/jobs?limit=5&offset=0")
        assert response.status_code == 200
        data = response.json()
        assert data["limit"] == 5
        assert data["offset"] == 0

    def test_delete_job(self):
        # First create a job
        create_resp = client.post("/api/v1/jobs", json={
            "topic": "To Delete",
            "keywords": ["test"],
            "content_type": "blog"
        })
        job_id = create_resp.json()["job_id"]
        
        # Then delete it
        delete_resp = client.delete(f"/api/v1/jobs/{job_id}")
        assert delete_resp.status_code == 204

    def test_job_orchestrator_execution_populates_result(self):
        response = client.post("/api/v1/jobs", json={
            "topic": "Search Intent Optimization",
            "keywords": ["search intent", "seo"],
            "content_type": "blog"
        })
        assert response.status_code == 201
        job_id = response.json()["job_id"]

        get_resp = client.get(f"/api/v1/jobs/{job_id}")
        assert get_resp.status_code == 200
        job_data = get_resp.json()
        assert job_data["status"] == "completed"
        assert job_data["result"] is not None
        assert job_data["result"]["focus_keyword"] == "search intent"
        assert "search-intent-optimization" in job_data["result"]["canonical_url"]
        assert job_data["result"]["bluf_paragraph"] is not None
        assert "## Summary" in job_data["result"]["post_content"]
        assert "field_automations" in job_data["result"]
        assert job_data["result"]["field_automations"] is not None
        assert job_data["result"]["field_automations"]["phase"] == 3
        assert "fields" in job_data["result"]["field_automations"]

