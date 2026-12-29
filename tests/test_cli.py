import pytest
import sys
import os
import json
import tempfile
from click.testing import CliRunner
from unittest.mock import patch, MagicMock

from src.cli import (
    cli,
    process_row,
    batch_process,
    validate_payload,
    automation_stats,
    automate_field,
    automate_phase,
    automate_all,
)


class TestCLI:
    @pytest.fixture
    def runner(self):
        return CliRunner()

    def test_cli_group_exists(self, runner):
        result = runner.invoke(cli, ["--help"])
        assert result.exit_code == 0
        output_lower = result.output.lower()
        for expected in ["process-row", "batch", "validate", "automation-stats", "automate-field", "automate-phase", "automate-all"]:
            assert expected in output_lower

    def test_process_row_command(self, runner):
        mock_orch = MagicMock()
        mock_orch.process.return_value = {"status": "completed", "score": 92.5}
        mock_orch_mod = MagicMock()
        mock_orch_mod.SEOGEOOrchestrator = MagicMock(return_value=mock_orch)

        with patch.dict(sys.modules, {"src.orchestrator": mock_orch_mod}):
            result = runner.invoke(process_row, ["--post-id", "post-101", "--keyword", "technical seo"])
            assert result.exit_code == 0
            assert "Row post-101 processed successfully" in result.output

    def test_batch_process_command(self, runner):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as tf:
            tf.write(json.dumps([{"keyword": "seo test"}]))
            temp_path = tf.name

        try:
            mock_orch = MagicMock()
            mock_orch.batch_process.return_value = [{"input": temp_path, "status": "done"}]
            mock_orch_mod = MagicMock()
            mock_orch_mod.SEOGEOOrchestrator = MagicMock(return_value=mock_orch)

            with patch.dict(sys.modules, {"src.orchestrator": mock_orch_mod}):
                result = runner.invoke(batch_process, ["--input", temp_path])
                assert result.exit_code == 0
                assert "Batch processing completed" in result.output
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def test_batch_process_missing_file(self, runner):
        result = runner.invoke(batch_process, ["--input", "nonexistent_file.csv"])
        assert result.exit_code == 1
        assert "not found" in result.output.lower()

    def test_validate_payload_command_success(self, runner):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as tf:
            tf.write(json.dumps({"title": "Test Title", "content": "Sample content"}))
            temp_path = tf.name

        try:
            with patch("src.validation_gates.GateRegistry") as mock_gates_cls:
                mock_gates = MagicMock()
                mock_gates.run_all_gates.return_value = {"gate_1": True}
                mock_gates.get_failed_gates.return_value = []
                mock_gates_cls.return_value = mock_gates

                result = runner.invoke(validate_payload, ["--file", temp_path])
                assert result.exit_code == 0
                assert "Validation passed" in result.output
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def test_validate_payload_command_failure(self, runner):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as tf:
            tf.write(json.dumps({"title": ""}))
            temp_path = tf.name

        try:
            with patch("src.validation_gates.GateRegistry") as mock_gates_cls:
                mock_gates = MagicMock()
                mock_gates.run_all_gates.return_value = {"gate_1": False}
                mock_gates.get_failed_gates.return_value = ["gate_1"]
                mock_gates_cls.return_value = mock_gates

                result = runner.invoke(validate_payload, ["--file", temp_path])
                assert result.exit_code == 1
                assert "Validation failed" in result.output
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def test_automation_stats_command(self, runner):
        mock_orch_mod = MagicMock()
        mock_orch_mod.SEOGEOOrchestrator = MagicMock(PHASE_FIELD_MAP={i: [] for i in range(10)})

        with patch.dict(sys.modules, {"src.orchestrator": mock_orch_mod}):
            # Text format
            res_text = runner.invoke(automation_stats, ["--format", "text"])
            assert res_text.exit_code == 0
            assert "SEO/GEO Automation Framework Statistics" in res_text.output
            assert "Registered Automators" in res_text.output

            # JSON format
            res_json = runner.invoke(automation_stats, ["--format", "json"])
            assert res_json.exit_code == 0
            data = json.loads(res_json.output)
            assert data["registered_automators"] >= 200
            assert data["coverage_percentage"] >= 100.0
            assert data["phases_mapped"] == 10

    def test_automate_field_command(self, runner):
        # Text output
        res = runner.invoke(automate_field, ["--field-id", "001", "--keyword", "seo optimization", "--format", "text"])
        assert res.exit_code == 0
        assert "Field [001]" in res.output

        # JSON output with numeric id "1"
        res_json = runner.invoke(automate_field, ["--field-id", "1", "--keyword", "technical seo", "--format", "json"])
        assert res_json.exit_code == 0
        data = json.loads(res_json.output)
        assert data["field_id"] == "001"
        assert data["success"] is True

    def test_automate_field_not_found(self, runner):
        res = runner.invoke(automate_field, ["--field-id", "nonexistent_field_999"])
        assert res.exit_code == 1
        assert "not found" in res.output.lower()

    def test_automate_phase_command(self, runner):
        mock_orch = MagicMock()
        mock_orch.build_automation_context.return_value = {"keyword": "test"}
        mock_orch.automate_phase_fields.return_value = {
            "status": "completed",
            "executed_count": 20,
            "valid_count": 20,
            "pass_rate": 1.0,
            "average_score": 1.0,
            "fields": {"001": {"is_valid": True}},
        }
        mock_orch_mod = MagicMock()
        mock_orch_mod.SEOGEOOrchestrator = MagicMock(return_value=mock_orch)

        with patch.dict(sys.modules, {"src.orchestrator": mock_orch_mod}):
            res = runner.invoke(automate_phase, ["--phase", "0", "--keyword", "best practices", "--format", "json"])
            assert res.exit_code == 0
            data = json.loads(res.output)
            assert data["phase"] == 0
            assert data["executed_count"] == 20
            assert "fields" in data

    def test_automate_phase_invalid_number(self, runner):
        res = runner.invoke(automate_phase, ["--phase", "15"])
        assert res.exit_code == 1
        assert "Phase must be an integer between 0 and 9" in res.output

    def test_automate_all_with_filter(self, runner):
        mock_orch = MagicMock()
        mock_orch.build_automation_context.return_value = {"keyword": "geo search"}
        mock_orch_mod = MagicMock()
        mock_orch_mod.SEOGEOOrchestrator = MagicMock(return_value=mock_orch)

        with patch.dict(sys.modules, {"src.orchestrator": mock_orch_mod}):
            res = runner.invoke(automate_all, ["--field-ids", "001,002", "--keyword", "geo search", "--format", "json"])
            assert res.exit_code == 0
            data = json.loads(res.output)
            assert data["executed_count"] == 2
            assert "001" in data["fields"]
            assert "002" in data["fields"]

    def test_automate_all_full_framework(self, runner):
        mock_orch = MagicMock()
        mock_orch.build_automation_context.return_value = {}
        mock_orch.automate_all_fields.return_value = {
            "status": "completed",
            "executed_count": 200,
            "valid_count": 200,
            "pass_rate": 1.0,
            "average_score": 1.0,
            "fields": {"001": {"is_valid": True}},
        }
        mock_orch_mod = MagicMock()
        mock_orch_mod.SEOGEOOrchestrator = MagicMock(return_value=mock_orch)

        with patch.dict(sys.modules, {"src.orchestrator": mock_orch_mod}):
            res = runner.invoke(automate_all, ["--format", "json"])
            assert res.exit_code == 0
            data = json.loads(res.output)
            assert data["executed_count"] == 200
            assert data["status"] == "completed"

    def test_cli_error_handling(self, runner):
        result = runner.invoke(cli, ["invalid-subcommand-xyz"])
        assert result.exit_code != 0
