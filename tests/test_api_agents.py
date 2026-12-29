import pytest
from fastapi.testclient import TestClient
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from src.api.main import app

client = TestClient(app)

class TestAgentsEndpoints:
    def test_list_agents(self):
        response = client.get("/api/v1/agents")
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 6

    def test_list_agents_contains_expected_names(self):
        response = client.get("/api/v1/agents")
        data = response.json()
        agent_names = [a["agent_name"] for a in data]
        assert "ia_architect" in agent_names
        assert "master_copywriter" in agent_names
        assert "schema_engineer" in agent_names
        assert "media_studio" in agent_names
        assert "geo_researcher" in agent_names
        assert "quality_validator" in agent_names

    def test_get_agent_by_name(self):
        response = client.get("/api/v1/agents/ia_architect")
        assert response.status_code == 200
        data = response.json()
        assert data["agent_name"] == "ia_architect"
        assert "is_available" in data

    def test_get_agent_not_found(self):
        response = client.get("/api/v1/agents/nonexistent_agent")
        assert response.status_code == 404

    def test_reset_agent(self):
        response = client.post("/api/v1/agents/ia_architect/reset")
        assert response.status_code == 200
        data = response.json()
        assert "reset successfully" in data["message"]

    def test_disable_agent(self):
        response = client.post("/api/v1/agents/master_copywriter/disable")
        assert response.status_code == 200
        data = response.json()
        assert "disabled" in data["message"]

    def test_enable_agent(self):
        # First disable
        client.post("/api/v1/agents/schema_engineer/disable")
        # Then enable
        response = client.post("/api/v1/agents/schema_engineer/enable")
        assert response.status_code == 200
        data = response.json()
        assert "enabled" in data["message"]
