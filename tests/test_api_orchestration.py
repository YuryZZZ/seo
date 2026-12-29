"""Unit and integration tests for Enterprise 10-Phase End-to-End Orchestration Engine API.

Ensures 100% statement coverage on src/api/routes/orchestration.py and validates
all 10 phases, agent registry wiring, dry-run simulation, and error paths.
"""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi.testclient import TestClient
from fastapi import HTTPException

from src.api.main import app
from src.api.routes import orchestration as orch_module


@pytest.fixture
def client():
    """FastAPI TestClient fixture."""
    return TestClient(app)


class TestOrchestrationCatalogEndpoints:
    """Tests for /api/v1/orchestration/phases and /agents catalog endpoints."""

    def test_get_orchestration_phases(self, client):
        """Verify the 10-phase catalog returns correct metadata, agents, and mapped field codes."""
        response = client.get("/api/v1/orchestration/phases")
        assert response.status_code == 200
        data = response.json()

        assert data["framework_version"] == "2.0.0"
        assert data["total_phases"] == 10
        assert len(data["phases"]) == 10
        assert data["total_field_automators"] > 100

        phase_names = [p["name"] for p in data["phases"]]
        assert "Project Initialization & Setup" in phase_names
        assert "Keyword Research & Semantic Search" in phase_names
        assert "SERP Analysis & Competitive Intelligence" in phase_names
        assert "Information Architecture & Outline Design" in phase_names
        assert "Content Optimization & Creation" in phase_names
        assert "Geographic Targeting & Local Optimization" in phase_names
        assert "Schema Generation & Structured Data" in phase_names
        assert "Backlink Analysis & Authority Profiling" in phase_names
        assert "Competitive Gap Analysis & Benchmarking" in phase_names
        assert "Performance Tracking & Validation Gates" in phase_names

        for p in data["phases"]:
            assert 0 <= p["phase_id"] <= 9
            assert len(p["assigned_agents"]) >= 1
            assert isinstance(p["mapped_field_codes"], list)
            assert isinstance(p["typical_inputs"], list)
            assert isinstance(p["key_outputs"], list)

    def test_get_orchestrator_agents_all_wired(self, client):
        """Verify all 12 orchestrator agents are reported with live status and wiring health."""
        response = client.get("/api/v1/orchestration/agents")
        assert response.status_code == 200
        data = response.json()

        assert data["total_agents"] == 12
        assert data["wired_agents_count"] == 12
        assert data["all_wired"] is True
        assert len(data["agents"]) == 12

        agent_ids = {a["agent_id"]: a for a in data["agents"]}
        assert "keyword_researcher" in agent_ids
        assert "geo_targeter" in agent_ids
        assert "gate_registry" in agent_ids
        assert "ai_overview_optimizer" in agent_ids

        for a in data["agents"]:
            assert a["wired"] is True
            assert a["class_name"] is not None
            assert len(a["role"]) > 5

    def test_get_orchestrator_agents_unwired_branch(self, client):
        """Verify agent reporting handles unwired (None) agent components cleanly."""
        mock_orch = MagicMock()
        mock_orch.agents = {
            "keyword_researcher": MagicMock(),
            "geo_targeter": None,  # Simulated unwired agent
        }
        with patch.object(orch_module, "_get_orchestrator", return_value=mock_orch):
            response = client.get("/api/v1/orchestration/agents")
            assert response.status_code == 200
            data = response.json()
            assert data["all_wired"] is False
            geo_info = next((a for a in data["agents"] if a["agent_id"] == "geo_targeter"), None)
            assert geo_info is not None
            assert geo_info["wired"] is False
            assert geo_info["class_name"] is None


class TestOrchestrationPhaseExecution:
    """Tests for POST /api/v1/orchestration/phase/{phase_id}."""

    def test_execute_phase_0_success(self, client):
        """Execute Phase 0 initialization with valid task data."""
        payload = {
            "phase_id": 0,
            "task_data": {
                "target_url": "https://example.com/test",
                "target_keywords": ["fastapi", "seo"],
                "geo_locations": ["London, UK"],
            },
            "run_field_automations": True,
        }
        response = client.post("/api/v1/orchestration/phase/0", json=payload)
        assert response.status_code == 200
        data = response.json()

        assert data["phase_id"] == 0
        assert data["phase_name"] == "Project Initialization & Setup"
        assert data["status"] == "completed"
        assert data["duration_ms"] >= 0.0
        assert data["result"]["status"] == "completed"

    def test_execute_phase_without_body(self, client):
        """Execute phase without an explicit request body."""
        response = client.post("/api/v1/orchestration/phase/0")
        assert response.status_code == 200
        data = response.json()
        assert data["phase_id"] == 0
        assert data["status"] == "completed"

    def test_execute_phase_no_field_automations(self, client):
        """Execute phase with field automations disabled."""
        payload = {
            "phase_id": 0,
            "task_data": {"target_url": "https://example.com"},
            "run_field_automations": False,
        }
        response = client.post("/api/v1/orchestration/phase/0", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["field_automations"] is None

    def test_execute_phase_out_of_bounds_400(self, client):
        """Path parameter out of bounds raises 400 bad request error."""
        response = client.post("/api/v1/orchestration/phase/15", json={})
        assert response.status_code == 400
        assert "Invalid phase_id: 15" in response.json()["detail"]

        neg_resp = client.post("/api/v1/orchestration/phase/-1", json={})
        assert neg_resp.status_code == 400
        assert "Invalid phase_id: -1" in neg_resp.json()["detail"]

    def test_execute_phase_internal_failure_500(self, client):
        """Phase execution exception raises 500."""
        mock_orch = MagicMock()
        mock_orch.execute_phase = AsyncMock(side_effect=RuntimeError("Phase crash"))
        with patch.object(orch_module, "_get_orchestrator", return_value=mock_orch):
            response = client.post("/api/v1/orchestration/phase/0", json={})
            assert response.status_code == 500
            assert "Phase 0 execution failed" in response.json()["detail"]


class TestOrchestrationPipelineExecution:
    """Tests for POST /api/v1/orchestration/pipeline."""

    def test_execute_pipeline_dry_run_all_phases(self, client):
        """Simulated dry run across all 10 phases without executing live operations."""
        payload = {
            "target_url": "https://example.com/dry-run",
            "focus_keyword": "enterprise seo",
            "dry_run": True,
        }
        response = client.post("/api/v1/orchestration/pipeline", json=payload)
        assert response.status_code == 200
        data = response.json()

        assert data["overall_status"] == "completed"
        assert data["phases_executed"] == 10
        assert data["failed_phases"] == []
        assert len(data["results"]) == 10
        assert data["results"]["phase_0"]["status"] == "dry_run"
        assert data["automation_summary"]["status"] == "dry_run"
        assert data["validation_quality_score"] == 95.0

    def test_execute_pipeline_dry_run_subset_phases(self, client):
        """Simulated dry run across a designated subset of phases."""
        payload = {
            "target_url": "https://example.com",
            "phases": [0, 1, 2],
            "dry_run": True,
        }
        response = client.post("/api/v1/orchestration/pipeline", json=payload)
        assert response.status_code == 200
        data = response.json()

        assert data["phases_executed"] == 3
        assert "phase_0" in data["results"]
        assert "phase_1" in data["results"]
        assert "phase_2" in data["results"]
        assert "phase_9" not in data["results"]
        assert data["validation_quality_score"] is None

    def test_execute_pipeline_invalid_phases_list(self, client):
        """Specifying invalid phase IDs returns 400."""
        payload = {
            "target_url": "https://example.com",
            "phases": [0, 99],
        }
        response = client.post("/api/v1/orchestration/pipeline", json=payload)
        assert response.status_code == 400
        assert "Invalid phase ID 99" in response.json()["detail"]

    def test_execute_pipeline_full_execution(self, client):
        """Execute full 10-phase pipeline via execute_full_pipeline."""
        mock_orch = MagicMock()
        mock_orch.execute_full_pipeline = AsyncMock(return_value={
            "overall_status": "completed",
            "phases_executed": 10,
            "failed_phases": [],
            "results": {
                f"phase_{i}": {"status": "completed"} for i in range(9)
            } | {
                "phase_9": {
                    "status": "completed",
                    "validation_gates_run": 12,
                    "validation_gates_passed": 11,
                    "validation_gates_failed": 1,
                }
            },
            "automation_summary": {"executed_count": 222, "valid_count": 220},
        })

        with patch.object(orch_module, "_get_orchestrator", return_value=mock_orch):
            payload = {
                "target_url": "https://example.com",
                "focus_keyword": "construction seo",
                "run_field_automations": True,
            }
            response = client.post("/api/v1/orchestration/pipeline", json=payload)
            assert response.status_code == 200
            data = response.json()

            assert data["overall_status"] == "completed"
            assert data["phases_executed"] == 10
            assert data["validation_quality_score"] == round((11 / 12) * 100.0, 1)

    def test_execute_pipeline_full_failure_500(self, client):
        """Full pipeline execution error raises 500."""
        mock_orch = MagicMock()
        mock_orch.execute_full_pipeline = AsyncMock(side_effect=RuntimeError("Pipeline crash"))

        with patch.object(orch_module, "_get_orchestrator", return_value=mock_orch):
            response = client.post("/api/v1/orchestration/pipeline", json={})
            assert response.status_code == 500
            assert "Full pipeline execution failed" in response.json()["detail"]

    def test_execute_pipeline_subset_phases_success(self, client):
        """Execute targeted subset of phases (e.g. phases 0 and 5)."""
        mock_orch = MagicMock()
        mock_orch.execute_phase = AsyncMock(side_effect=[
            {"status": "completed", "phase": 0},
            {"status": "completed", "phase": 5, "geo_signals_added": True},
        ])
        mock_orch.automation_registry = MagicMock()
        mock_orch.automate_all_fields = MagicMock(return_value={"status": "completed", "executed_count": 222})

        with patch.object(orch_module, "_get_orchestrator", return_value=mock_orch):
            payload = {
                "target_url": "https://example.com",
                "phases": [0, 5],
                "run_field_automations": True,
            }
            response = client.post("/api/v1/orchestration/pipeline", json=payload)
            assert response.status_code == 200
            data = response.json()

            assert data["overall_status"] == "completed"
            assert data["phases_executed"] == 2
            assert data["failed_phases"] == []
            assert "phase_0" in data["results"]
            assert "phase_5" in data["results"]
            assert data["automation_summary"]["executed_count"] == 222

    def test_execute_pipeline_subset_with_phase_9_quality_score(self, client):
        """Execute subset including Phase 9 and compute quality score."""
        mock_orch = MagicMock()
        mock_orch.execute_phase = AsyncMock(return_value={
            "status": "completed",
            "phase": 9,
            "validation_gates_run": 10,
            "validation_gates_passed": 10,
            "validation_gates_failed": 0,
        })
        mock_orch.automation_registry = None

        with patch.object(orch_module, "_get_orchestrator", return_value=mock_orch):
            payload = {
                "phases": [9],
                "run_field_automations": False,
            }
            response = client.post("/api/v1/orchestration/pipeline", json=payload)
            assert response.status_code == 200
            data = response.json()

            assert data["overall_status"] == "completed"
            assert data["validation_quality_score"] == 100.0

    def test_execute_pipeline_subset_partial_failure(self, client):
        """Subset execution where one phase passes and one fails produces partial_failure."""
        mock_orch = MagicMock()
        mock_orch.execute_phase = AsyncMock(side_effect=[
            {"status": "completed", "phase": 0},
            RuntimeError("Phase 3 outline failure"),
        ])
        mock_orch.automation_registry = None

        with patch.object(orch_module, "_get_orchestrator", return_value=mock_orch):
            payload = {"phases": [0, 3]}
            response = client.post("/api/v1/orchestration/pipeline", json=payload)
            assert response.status_code == 200
            data = response.json()

            assert data["overall_status"] == "partial_failure"
            assert data["phases_executed"] == 2
            assert data["failed_phases"] == [3]
            assert data["results"]["phase_3"]["status"] == "failed"

    def test_execute_pipeline_subset_total_failure(self, client):
        """Subset execution where all requested phases fail produces overall 'failed'."""
        mock_orch = MagicMock()
        mock_orch.execute_phase = AsyncMock(side_effect=RuntimeError("Phase 1 error"))
        mock_orch.automation_registry = None

        with patch.object(orch_module, "_get_orchestrator", return_value=mock_orch):
            payload = {"phases": [1]}
            response = client.post("/api/v1/orchestration/pipeline", json=payload)
            assert response.status_code == 200
            data = response.json()

            assert data["overall_status"] == "failed"
            assert data["failed_phases"] == [1]

    def test_execute_pipeline_automation_summary_exception(self, client):
        """Gracefully handle exceptions during post-pipeline automation execution."""
        mock_orch = MagicMock()
        mock_orch.execute_phase = AsyncMock(return_value={"status": "completed", "phase": 0})
        mock_orch.automation_registry = MagicMock()
        mock_orch.automate_all_fields = MagicMock(side_effect=RuntimeError("Automation engine memory error"))

        with patch.object(orch_module, "_get_orchestrator", return_value=mock_orch):
            payload = {"phases": [0], "run_field_automations": True}
            response = client.post("/api/v1/orchestration/pipeline", json=payload)
            assert response.status_code == 200
            data = response.json()

            assert data["automation_summary"]["status"] == "error"
            assert "Automation engine memory error" in data["automation_summary"]["error"]


class TestOrchestratorInitializationError:
    """Tests for error handling during orchestrator initialization."""

    def test_get_orchestrator_failure_raises_503(self):
        """Verify _get_orchestrator raises 503 if SEOGEOOrchestrator import or init fails."""
        with patch.object(orch_module, "_orchestrator", None):
            with patch("src.orchestrator.SEOGEOOrchestrator", side_effect=RuntimeError("Init boom")):
                with pytest.raises(HTTPException) as exc_info:
                    orch_module._get_orchestrator()
                assert exc_info.value.status_code == 503
                assert "Orchestrator unavailable" in exc_info.value.detail
