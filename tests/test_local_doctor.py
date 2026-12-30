"""Tests for scripts/local_doctor.py — Zero-GCP local PC operator diagnostics CLI (TASK-201)."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import socket
import sys
from unittest.mock import patch
import urllib.request

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import local_doctor as doctor  # noqa: E402


class TestLocalDoctorHealthyAndCli:
    def test_cli_json_healthy_exit_zero_and_zero_gcp_zero_network(self) -> None:
        poisoned_env = {
            "GCP_PROJECT": "secret-gcp-project-should-not-leak",
            "OPENAI_API_KEY": "sk-secret-key-should-never-appear",
            "LANGFUSE_SECRET_KEY": "lf-secret-should-never-appear",
        }
        buf = io.StringIO()
        with (
            patch.dict(os.environ, poisoned_env, clear=False),
            patch.object(urllib.request, "urlopen", side_effect=AssertionError("unexpected external network call")),
            redirect_stdout(buf),
        ):
            rc = doctor.main(["--json", "--ports", "8000,8081,8082"])

        assert rc == 0
        raw_out = buf.getvalue()
        for secret in (
            "secret-gcp-project-should-not-leak",
            "sk-secret-key-should-never-appear",
            "lf-secret-should-never-appear",
        ):
            assert secret not in raw_out

        report = json.loads(raw_out)
        assert report["tool"] == "local_doctor"
        assert report["status"] == "ok"
        assert report["ok"] is True
        assert report["zero_gcp"] is True
        assert report["zero_network"] is True
        assert report["zero_paid_apis"] is True

        checks = report["checks"]
        assert set(checks.keys()) == {
            "python_runtime",
            "packages",
            "loopback_ports",
            "sqlite_temp",
            "pytest_config",
            "entrypoints",
            "local_clis_and_gates",
            "zero_gcp_env",
        }
        assert checks["python_runtime"]["ok"] is True
        assert checks["packages"]["ok"] is True
        assert checks["packages"]["missing"] == []
        assert set(checks["packages"]["installed"].keys()) == {
            "fastapi",
            "httpx",
            "pytest",
            "uvicorn",
            "pydantic",
            "sqlalchemy",
            "yaml",
        }
        assert checks["loopback_ports"]["ok"] is True
        assert set(checks["loopback_ports"]["ports"].keys()) == {"8000", "8081", "8082"}
        for state in checks["loopback_ports"]["ports"].values():
            assert state in ("free", "in_use")
        assert checks["sqlite_temp"]["ok"] is True
        assert checks["sqlite_temp"]["temp_cleaned"] is True
        assert checks["pytest_config"]["ok"] is True
        assert checks["pytest_config"]["pytest_ini_exists"] is True
        assert checks["pytest_config"]["pyproject_shadowed"] is False
        assert checks["entrypoints"]["ok"] is True
        assert checks["entrypoints"]["missing"] == []
        assert checks["local_clis_and_gates"]["ok"] is True
        assert checks["local_clis_and_gates"]["clis_checked"] == 8
        assert checks["local_clis_and_gates"]["gates_checked"] == 6
        assert checks["local_clis_and_gates"]["clis_missing"] == []
        assert checks["local_clis_and_gates"]["gates_missing"] == []
        assert checks["local_clis_and_gates"]["syntax_errors"] == []
        assert checks["local_clis_and_gates"]["hygiene_violations"] == []
        # Env audit records names only (never values)
        assert "OPENAI_API_KEY" in checks["zero_gcp_env"]["cloud_or_paid_env_names_in_shell"]

    def test_human_readable_table_output(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = doctor.main([])
        assert rc == 0
        out = buf.getvalue()
        assert "LOCAL PC OPERATOR DIAGNOSTICS" in out
        assert "OVERALL: HEALTHY" in out
        assert "zero_gcp=True" in out


class TestLocalDoctorFailureAndEdgePaths:
    def test_missing_entrypoints_and_shadowed_pytest_config_fail_with_exit_one(self, tmp_path: Path) -> None:
        # Empty repo dir missing pytest.ini and all entrypoints
        (tmp_path / "pyproject.toml").write_text(
            "[project]\nname = 'probe'\n\n[tool.pytest.ini_options]\naddopts = '-q'\n",
            encoding="utf-8",
        )
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = doctor.main(["--json", "--repo-root", str(tmp_path)])
        assert rc == 1
        report = json.loads(buf.getvalue())
        assert report["ok"] is False
        assert report["status"] == "error"
        assert report["zero_gcp"] is True
        assert report["checks"]["pytest_config"]["ok"] is False
        assert report["checks"]["pytest_config"]["pytest_ini_exists"] is False
        assert report["checks"]["pytest_config"]["pyproject_shadowed"] is True
        assert report["checks"]["entrypoints"]["ok"] is False
        assert len(report["checks"]["entrypoints"]["missing"]) == len(doctor.KEY_LOCAL_ENTRYPOINTS)

    def test_loopback_port_probe_detects_in_use_and_free_without_failing(self) -> None:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        busy_port = srv.getsockname()[1]

        free_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        free_sock.bind(("127.0.0.1", 0))
        free_port = free_sock.getsockname()[1]
        free_sock.close()

        try:
            res = doctor.check_loopback_ports([busy_port, free_port], host="127.0.0.1")
            assert res["ok"] is True
            assert res["ports"][str(busy_port)] == "in_use"
            assert res["ports"][str(free_port)] == "free"
            assert busy_port in res["in_use_ports"]
            assert free_port in res["free_ports"]
        finally:
            srv.close()

    def test_rejects_non_loopback_host_and_invalid_ports(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc_host = doctor.main(["--json", "--host", "example.com"])
        assert rc_host == 2
        assert json.loads(buf.getvalue())["ok"] is False

        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            rc_port = doctor.main(["--json", "--ports", "99999"])
        assert rc_port == 2
        assert json.loads(buf2.getvalue())["ok"] is False

        with pytest.raises(ValueError):
            doctor.parse_ports("abc")

    def test_local_clis_and_gates_detects_syntax_and_hygiene_violations(self, tmp_path: Path) -> None:
        (tmp_path / "scripts").mkdir()
        (tmp_path / "tests").mkdir()

        bad_cli = tmp_path / "scripts" / "bad_cli.py"
        bad_cli.write_text(
            "import json\nfrom datetime import datetime\n"
            "x = datetime.utcnow()\n"
            "y = json.dumps({'a': 1})\n",
            encoding="utf-8",
        )
        broken_gate = tmp_path / "tests" / "broken_gate.py"
        broken_gate.write_text("def oops(:\n    pass\n", encoding="utf-8")

        res = doctor.check_local_clis_and_gates(
            repo_root=tmp_path,
            clis=("scripts/bad_cli.py", "scripts/missing_cli.py"),
            gates=("tests/broken_gate.py", "tests/missing_gate.py"),
        )
        assert res["ok"] is False
        assert res["status"] == "error"
        assert res["clis_missing"] == ["scripts/missing_cli.py"]
        assert res["gates_missing"] == ["tests/missing_gate.py"]
        assert any("broken_gate.py" in e for e in res["syntax_errors"])
        assert any("utcnow" in v for v in res["hygiene_violations"])
        assert any("allow_nan=False" in v for v in res["hygiene_violations"])
