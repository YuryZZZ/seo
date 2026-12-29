"""Tests for SEO/GEO API Master Automation Registry and Field Execution endpoints."""

import pytest
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from src.api.main import app

client = TestClient(app)


class TestAutomationStatsEndpoint:
    """Test suite for GET /api/v1/automation/stats."""

    def test_get_automation_stats_success(self):
        response = client.get("/api/v1/automation/stats")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "success"
        assert data["registered_automators"] >= 200
        assert data["numbered_fields"] >= 200
        assert data["section_automators"] >= 20
        assert data["framework_coverage_pct"] >= 100.0
        assert data["phases_mapped"] == 10

    def test_get_automation_stats_service_unavailable(self):
        with patch("src.api.routes.automation.get_master_registry", return_value=None):
            response = client.get("/api/v1/automation/stats")
            assert response.status_code == 503
            assert response.json()["detail"] == "Automation registry unavailable"


class TestAutomationFieldsListEndpoint:
    """Test suite for GET /api/v1/automation/fields."""

    def test_list_automation_fields_success(self):
        response = client.get("/api/v1/automation/fields")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "success"
        assert data["total_count"] >= 200
        assert len(data["fields"]) >= 200

        # Validate structure of first few items
        for field_info in data["fields"][:5]:
            assert "field_id" in field_info
            assert "category" in field_info
            assert field_info["category"] in {"numbered_field", "section_automator", "specialized_automator"}

    def test_field_categorization_and_phase_mapping(self):
        response = client.get("/api/v1/automation/fields")
        assert response.status_code == 200
        data = response.json()
        fields_by_id = {f["field_id"]: f for f in data["fields"]}

        # Field 001 should be numbered_field and mapped to a phase (Phase 0)
        assert "001" in fields_by_id
        assert fields_by_id["001"]["category"] == "numbered_field"
        assert fields_by_id["001"]["phase"] == 0

        # Section automator categorization
        section_fields = [f for f in data["fields"] if f["category"] == "section_automator"]
        assert len(section_fields) >= 20


class TestAutomationFieldExecuteEndpoint:
    """Test suite for POST /api/v1/automation/execute/field."""

    def test_execute_field_success(self):
        payload = {
            "field_id": "001",
            "context": {
                "meta_title": "Top Local SEO Strategies for 2026",
                "focus_keyword": "Local SEO",
            }
        }
        response = client.post("/api/v1/automation/execute/field", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["field_id"] == "001"
        assert data["success"] is True
        assert data["score"] > 0.0
        assert "output" in data
        assert isinstance(data["warnings"], list)

    def test_execute_field_not_found(self):
        payload = {
            "field_id": "nonexistent_field_xyz_999",
            "context": {}
        }
        response = client.post("/api/v1/automation/execute/field", json=payload)
        assert response.status_code == 404
        assert "not found in registry" in response.json()["detail"]

    def test_execute_field_validation_error_missing_field_id(self):
        response = client.post("/api/v1/automation/execute/field", json={"context": {}})
        assert response.status_code == 422

    def test_execute_field_exception_handling(self):
        mock_registry = MagicMock()
        mock_registry.get_registered_fields.return_value = ["001"]
        mock_registry.automate_field.side_effect = RuntimeError("Synthetic field execution failure")

        with patch("src.api.routes.automation._get_registry", return_value=mock_registry):
            response = client.post(
                "/api/v1/automation/execute/field",
                json={"field_id": "001", "context": {}}
            )
            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "error"
            assert data["success"] is False
            assert "Synthetic field execution failure" in data["error"]


class TestAutomationPhaseExecuteEndpoint:
    """Test suite for POST /api/v1/automation/execute/phase."""

    def test_execute_phase_0_success(self):
        payload = {
            "phase": 0,
            "context": {
                "target_url": "https://example.com/guide",
                "focus_keyword": "SEO Strategy",
                "target_keywords": ["SEO Strategy", "Local SEO"],
            }
        }
        response = client.post("/api/v1/automation/execute/phase", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "completed"
        assert data["phase"] == 0
        assert data["executed_count"] >= 10
        assert data["pass_rate"] >= 0.0
        assert data["average_score"] >= 0.0
        assert isinstance(data["results"], dict)

    def test_execute_phase_1_success(self):
        payload = {
            "phase": 1,
            "context": {
                "target_keywords": ["keyword research", "search volume", "ranking difficulty"],
                "focus_keyword": "keyword research",
            }
        }
        response = client.post("/api/v1/automation/execute/phase", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "completed"
        assert data["phase"] == 1
        assert data["executed_count"] >= 10

    def test_execute_phase_invalid_phase_number_upper(self):
        response = client.post(
            "/api/v1/automation/execute/phase",
            json={"phase": 10, "context": {}}
        )
        assert response.status_code == 422

    def test_execute_phase_invalid_phase_number_negative(self):
        response = client.post(
            "/api/v1/automation/execute/phase",
            json={"phase": -1, "context": {}}
        )
        assert response.status_code == 422


class TestAutomationAllExecuteEndpoint:
    """Test suite for POST /api/v1/automation/execute/all."""

    def test_execute_all_with_filter(self):
        payload = {
            "context": {
                "target_url": "https://example.com",
                "focus_keyword": "Technical SEO",
            },
            "field_ids": ["001", "002", "003"]
        }
        response = client.post("/api/v1/automation/execute/all", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "completed"
        assert data["executed_count"] == 3
        assert len(data["results"]) == 3
        assert "001" in data["results"]
        assert "002" in data["results"]
        assert "003" in data["results"]
        assert data["pass_rate"] > 0.0

    def test_execute_all_full_framework(self):
        payload = {
            "context": {
                "target_url": "https://example.com",
                "focus_keyword": "Comprehensive Guide",
                "target_keywords": ["SEO", "Content Marketing"],
                "raw_content": "Detailed overview of content marketing methodologies with definitions and data.",
            }
        }
        response = client.post("/api/v1/automation/execute/all", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "completed"
        assert data["executed_count"] >= 200
        assert len(data["results"]) >= 200
        assert data["pass_rate"] >= 0.0
        assert data["average_score"] >= 0.0
