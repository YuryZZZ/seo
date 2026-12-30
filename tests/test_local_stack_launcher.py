"""Tests for scripts/run_local_stack.py (Local Stack Launcher & Preload Integrator)."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
from pathlib import Path
import socket
import sys
import threading
from contextlib import redirect_stdout
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import run_local_stack as launcher  # noqa: E402


def _unused_localhost_port() -> int:
    """Allocate an ephemeral port on 127.0.0.1 and immediately release it."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class TestCliParsing:
    def test_defaults_to_check_mode_and_standard_ports(self) -> None:
        cfg = launcher.parse_args([], env={})
        assert cfg.mode == "check"
        assert cfg.host == "127.0.0.1"
        assert cfg.root_port == 8080
        assert cfg.search_silo_port == 8081
        assert cfg.waterfall_port == 8082
        assert cfg.runtime_dir == (REPO_ROOT / ".local_runtime").resolve()
        assert cfg.json_output is False
        assert cfg.timeout == pytest.approx(2.0)

    def test_explicit_flags_and_custom_ports(self, tmp_path: Path) -> None:
        rt = tmp_path / "custom_rt"
        cfg = launcher.parse_args(
            [
                "--serve",
                "--host",
                "127.0.0.1",
                "--root-port",
                "9000",
                "--search-silo-port",
                "9001",
                "--waterfall-port",
                "9002",
                "--runtime-dir",
                str(rt),
                "--timeout",
                "1.5",
                "--json",
            ],
            env={},
        )
        assert cfg.mode == "serve"
        assert cfg.root_port == 9000
        assert cfg.search_silo_port == 9001
        assert cfg.waterfall_port == 9002
        assert cfg.runtime_dir == rt.resolve()
        assert cfg.timeout == pytest.approx(1.5)
        assert cfg.json_output is True

    def test_env_var_defaults_are_respected(self, tmp_path: Path) -> None:
        env = {
            "LOCAL_STACK_HOST": "localhost",
            "LOCAL_STACK_ROOT_PORT": "18080",
            "LOCAL_STACK_SEARCH_SILO_PORT": "18081",
            "LOCAL_STACK_WATERFALL_PORT": "18082",
            "LOCAL_STACK_RUNTIME_DIR": str(tmp_path / "env_rt"),
        }
        cfg = launcher.parse_args(["--status"], env=env)
        assert cfg.mode == "status"
        assert cfg.host == "localhost"
        assert cfg.root_port == 18080
        assert cfg.search_silo_port == 18081
        assert cfg.waterfall_port == 18082
        assert cfg.runtime_dir == (tmp_path / "env_rt").resolve()

    def test_rejects_duplicate_or_invalid_ports_and_conflicting_modes(self) -> None:
        with pytest.raises(SystemExit):
            launcher.parse_args(["--root-port", "8081", "--search-silo-port", "8081"], env={})
        with pytest.raises(SystemExit):
            launcher.parse_args(["--root-port", "0"], env={})
        with pytest.raises(SystemExit):
            launcher.parse_args(["--waterfall-port", "70000"], env={})
        with pytest.raises(SystemExit):
            launcher.parse_args(["--timeout", "0"], env={})
        with pytest.raises(SystemExit):
            launcher.parse_args(["--serve", "--status"], env={})


class TestLocalEnvAndSpecs:
    def test_build_local_env_strips_all_gcp_and_paid_vars(self, tmp_path: Path) -> None:
        poisoned_env = {
            "PATH": "/usr/bin",
            "GCP_PROJECT": "prod-gcp-project",
            "GOOGLE_CLOUD_PROJECT": "prod-gcp-project",
            "PROJECT_ID": "prod-gcp-project",
            "VERTEX_PROJECT": "prod-vertex",
            "GOOGLE_APPLICATION_CREDENTIALS": "/tmp/fake-sa.json",
            "K_SERVICE": "cloud-run-prod",
            "DATABASE_URL": "postgresql://user:pass@10.0.0.1:5432/prod",
            "WATERFALL_GCS_BUCKET": "prod-bucket",
            "OPENAI_API_KEY": "sk-fake-openai",
            "ANTHROPIC_API_KEY": "sk-ant-fake",
            "GEMINI_API_KEY": "AIza-fake",
            "SERPER_API_KEY": "serper-fake",
            "LANGFUSE_SECRET_KEY": "lf-secret-fake",
            "SEO_LANGFUSE_SECRET_KEY": "seo-lf-secret-fake",
            "STATELESS_LLM_PROXY_API_KEY": "proxy-fake",
        }

        for key in ("root_seo_api", "search_silo_studio", "waterfall_v2_runner"):
            built = launcher.build_local_env(
                key,
                runtime_dir=tmp_path,
                base_env=poisoned_env,
                ephemeral_secrets=True,
            )
            for blocked in launcher.BLOCKED_CLOUD_AND_PAID_ENV_VARS:
                assert blocked not in built, f"{blocked} leaked into {key} env"
            assert built["LOCAL_STACK_MODE"] == "1"

        root_env = launcher.build_local_env("root_seo_api", runtime_dir=tmp_path, base_env=poisoned_env)
        assert root_env["JOB_STORE_TYPE"] == "sqlite"
        assert str(tmp_path / "root_api") in root_env["JOB_DB_PATH"]
        assert root_env["AUTO_START_WORKER_POOL"] == "false"

        silo_env = launcher.build_local_env(
            "search_silo_studio",
            runtime_dir=tmp_path,
            base_env=poisoned_env,
            ephemeral_secrets=True,
        )
        assert str(tmp_path / "search_silo") in silo_env["SEARCH_SILO_DB"]
        assert silo_env["SEARCH_SILO_DATA_DIR"] == str(tmp_path / "search_silo")
        assert silo_env["SEARCH_SILO_ENV"] == "local"
        assert len(silo_env["SEARCH_SILO_API_TOKEN"]) >= 16

        wf_env = launcher.build_local_env("waterfall_v2_runner", runtime_dir=tmp_path, base_env=poisoned_env)
        assert wf_env["WATERFALL_LOCAL_STATE_DIR"] == str(tmp_path / "waterfall_state")
        assert wf_env["WATERFALL_OFFLINE_LOCAL"] == "1"

    def test_build_service_specs_and_redaction(self, tmp_path: Path) -> None:
        cfg = launcher.parse_args(["--serve", "--runtime-dir", str(tmp_path)], env={})
        specs = launcher.build_service_specs(cfg, base_env={"PATH": "/usr/bin"})
        assert [s.key for s in specs] == [
            "root_seo_api",
            "search_silo_studio",
            "waterfall_v2_runner",
        ]
        assert specs[0].port == 8080
        assert specs[0].health_url == "http://127.0.0.1:8080/health"
        assert "uvicorn" in specs[0].command
        assert "src.api.main:app" in specs[0].command

        assert specs[1].port == 8081
        assert specs[1].health_url == "http://127.0.0.1:8081/health"
        assert "uvicorn" in specs[1].command
        assert "search_silo.api:app" in specs[1].command

        assert specs[2].port == 8082
        assert specs[2].health_url == "http://127.0.0.1:8082/health"
        assert specs[2].ui_url == "http://127.0.0.1:8082/v2/studio"
        assert str(launcher.WATERFALL_LOCAL_SERVER_SCRIPT) in specs[2].command

        redacted = launcher.redact_env_summary(specs[1].env)
        assert redacted["SEARCH_SILO_API_TOKEN"] == "<redacted>"
        assert redacted["SESSION_SECRET_KEY"] == "<redacted>"
        assert redacted["VAULT_ENCRYPTION_KEY"] == "<redacted>"
        assert specs[1].env["SEARCH_SILO_API_TOKEN"] not in json.dumps(redacted)


class TestCheckModeInProcess:
    def test_check_returns_ok_for_all_three_apps_without_gcp(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            exit_code = launcher.main(["--check", "--json"])
        assert exit_code == 0

        report = json.loads(buf.getvalue())
        assert report["mode"] == "check"
        assert report["status"] == "ok"
        assert report["all_ok"] is True
        assert report["zero_gcp"] is True

        services = report["services"]
        assert set(services.keys()) == {
            "root_seo_api",
            "search_silo_studio",
            "waterfall_v2_runner",
        }

        # 1. Root SEO/GEO Framework API
        root = services["root_seo_api"]
        assert root["ok"] is True
        assert root["checks"]["health"]["http_status"] == 200
        assert root["checks"]["ready"]["http_status"] == 200
        assert root["checks"]["openapi"]["route_count"] > 0
        assert root["details"]["job_store_backend"] == "sqlite"

        # 2. Search Silo Studio & Costs & Contracts preload
        silo = services["search_silo_studio"]
        assert silo["ok"] is True
        assert silo["checks"]["health"]["http_status"] == 200
        assert silo["checks"]["studio_html"]["has_preset_preload"] is True
        assert silo["checks"]["ui_config"]["zero_gcp_project"] is True
        dev_check = silo["checks"]["costs_contracts_developments"]
        assert dev_check["ok"] is True
        assert dev_check["available"] is True
        assert dev_check["brand"] == "Costs & Contracts"
        assert dev_check["roadmap_steps"] == 8
        assert dev_check["documented_artifacts"] == 11
        assert silo["checks"]["costs_contracts_content_pack"]["ok"] is True

        # 3. Waterfall Content OS v2 Runner
        wf = services["waterfall_v2_runner"]
        assert wf["ok"] is True
        assert wf["checks"]["health"]["runtime_mode"] == "local"
        assert wf["checks"]["health"]["state_store"] == "LocalStateStore"
        assert wf["checks"]["health"]["active_fields"] >= 60
        assert wf["checks"]["system_readiness"]["wiring_audit_passed"] is True
        assert wf["checks"]["system_readiness"]["endpoint_count"] >= 28
        assert wf["checks"]["manifest"]["ok"] is True
        assert wf["checks"]["studio_html"]["ok"] is True
        sd_check = wf["checks"]["site_discovery"]
        assert sd_check["ok"] is True
        assert sd_check["http_status"] == 200
        assert sd_check["schema_version"] == "site_discovery_v1"
        assert sd_check["site_type"] == "local_service"
        assert sd_check["deterministic"] is True
        assert sd_check["zero_gcp"] is True
        assert sd_check["zero_network"] is True
        lg_check = wf["checks"]["local_graphs"]
        assert lg_check["ok"] is True
        assert lg_check["http_status"] == 200
        assert lg_check["all_ready"] is True
        assert lg_check["graph_count"] >= 2
        assert {"article_masterpiece", "five_model_council"}.issubset(set(lg_check["graph_ids"]))
        assert wf["details"]["site_discovery_ok"] is True
        assert wf["details"]["local_graphs_all_ready"] is True
        assert wf["details"]["local_graph_count"] >= 2

        # Verify table formatter handles check report cleanly
        table = launcher.format_report_table(report)
        assert "ALL 3 SERVICES PASSED" in table
        assert "Root SEO/GEO Framework API" in table
        assert "Search Silo Studio & API" in table
        assert "Waterfall Content OS v2 Runner" in table


class TestStatusMode:
    def test_status_handles_unreachable_ports_cleanly(self, tmp_path: Path) -> None:
        ports: set[int] = set()
        while len(ports) < 3:
            ports.add(_unused_localhost_port())
        p_root, p_silo, p_wf = sorted(ports)

        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = launcher.main(
                [
                    "--status",
                    "--json",
                    "--host",
                    "127.0.0.1",
                    "--root-port",
                    str(p_root),
                    "--search-silo-port",
                    str(p_silo),
                    "--waterfall-port",
                    str(p_wf),
                    "--runtime-dir",
                    str(tmp_path),
                    "--timeout",
                    "0.3",
                ]
            )
        assert rc == 1
        report = json.loads(buf.getvalue())
        assert report["mode"] == "status"
        assert report["all_up"] is False
        assert report["status"] == "down"
        for key in ("root_seo_api", "search_silo_studio", "waterfall_v2_runner"):
            svc = report["services"][key]
            assert svc["state"] == "DOWN"
            assert svc["up"] is False
            assert svc["error"]

        table = launcher.format_report_table(report)
        assert "DOWN" in table
        assert "DEGRADED / DOWN" in table

    def test_probe_service_health_reports_up_for_live_server(self, tmp_path: Path) -> None:
        class _HealthHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                body = json.dumps({"status": "ok"}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

        server = HTTPServer(("127.0.0.1", 0), _HealthHandler)
        live_port = int(server.server_address[1])
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            spec = launcher.ServiceSpec(
                key="root_seo_api",
                name="Root SEO/GEO Framework API",
                host="127.0.0.1",
                port=live_port,
                base_url=f"http://127.0.0.1:{live_port}",
                health_url=f"http://127.0.0.1:{live_port}/health",
                ui_url=f"http://127.0.0.1:{live_port}/docs",
                server_type="uvicorn",
                command=("python",),
                cwd=REPO_ROOT,
                data_dir=tmp_path,
                env={},
            )
            probe = launcher.probe_service_health(spec, timeout=1.0)
            assert probe["state"] == "UP"
            assert probe["up"] is True
            assert probe["http_status"] == 200
            assert probe["health_status"] == "ok"
            assert probe["error"] is None
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
