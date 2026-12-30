"""Local runnability and hardening regression tests for the Root SEO/GEO Framework (TASK-140).

Verifies both FastAPI entrypoints (src.api.main:app and src.main:app) and seo_cli.py
operate locally without GCP billing, external databases, Redis, psutil, or paid API keys.
"""

from __future__ import annotations

import builtins
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from src.api.main import app as api_app
from src.api.routes import health as health_routes
from src.main import app as cli_serve_app


@pytest.fixture(autouse=True)
def _isolate_local_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure tests run strictly in local/offline mode without cloud credentials."""
    for var in ("GOOGLE_CLOUD_PROJECT", "PROJECT_ID", "DATABASE_URL"):
        monkeypatch.delenv(var, raising=False)


class TestPrimaryFastAPILocalRunnability:
    """In-process TestClient checks for src.api.main:app (Dockerfile / primary entrypoint)."""

    def test_core_health_docs_openapi_and_dashboard(self) -> None:
        with TestClient(api_app) as client:
            root = client.get("/")
            assert root.status_code == 200
            root_data = root.json()
            assert root_data["docs"] == "/docs"
            assert root_data["openapi"] == "/openapi.json"
            assert root_data["dashboard"] == "/dashboard"

            health = client.get("/health")
            assert health.status_code == 200
            assert health.json()["status"] == "healthy"
            assert health.json()["service"] == "seo-geo-framework"

            ready = client.get("/ready")
            assert ready.status_code == 200
            assert ready.json()["status"] == "ready"

            docs = client.get("/docs")
            assert docs.status_code == 200
            assert "swagger" in docs.text.lower()

            openapi = client.get("/openapi.json")
            assert openapi.status_code == 200
            schema = openapi.json()
            assert schema["openapi"].startswith("3.")
            assert len(schema["paths"]) >= 150

            dash = client.get("/dashboard")
            assert dash.status_code == 200
            assert "text/html" in dash.headers["content-type"]
            assert "/api/v1/profile" in dash.text

            dash_html = client.get("/dashboard.html")
            assert dash_html.status_code == 200
            assert "SEO/GEO API Dashboard" in dash_html.text

    def test_dashboard_returns_clean_404_when_file_missing(self, tmp_path: Path) -> None:
        missing = tmp_path / "missing_dashboard.html"
        with patch("src.api.main._DASHBOARD_PATH", missing):
            with TestClient(api_app) as client:
                resp = client.get("/dashboard")
                assert resp.status_code == 404
                assert resp.json()["detail"] == "Dashboard UI file not found"

    def test_profile_endpoint_works_with_and_without_psutil(self) -> None:
        with TestClient(api_app) as client:
            resp = client.get("/api/v1/profile")
            assert resp.status_code == 200
            data = resp.json()
            assert isinstance(data["cpu_percent"], (int, float))
            assert isinstance(data["memory_rss_mb"], (int, float))
            assert isinstance(data["memory_vms_mb"], (int, float))
            assert isinstance(data["threads"], int) and data["threads"] >= 1
            assert isinstance(data["pid"], int)

        real_import = builtins.__import__

        def _block_psutil(name, *args, **kwargs):
            if name == "psutil":
                raise ImportError("No module named 'psutil'")
            return real_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=_block_psutil):
            fallback = health_routes.get_runtime_profile()
            assert fallback["psutil_available"] is False
            assert isinstance(fallback["cpu_percent"], float)
            assert isinstance(fallback["memory_rss_mb"], float)
            assert fallback["threads"] >= 1

    def test_representative_routers_run_locally_without_paid_apis(self) -> None:
        with TestClient(api_app) as client:
            assert client.get("/api/v1/health").status_code == 200
            assert client.get("/api/v1/ready").status_code == 200
            assert client.get("/api/v1/metrics").status_code == 200

            agents = client.get("/api/v1/agents")
            assert agents.status_code == 200
            assert len(agents.json()) >= 6

            missing_agent = client.get("/api/v1/agents/nonexistent")
            assert missing_agent.status_code == 404
            assert missing_agent.json()["error_code"] == "ERR_NOT_FOUND"

            phases = client.get("/api/v1/orchestration/phases")
            assert phases.status_code == 200
            assert phases.json()["total_phases"] == 10

            orch_agents = client.get("/api/v1/orchestration/agents")
            assert orch_agents.status_code == 200
            assert orch_agents.json()["all_wired"] is True

            pipeline = client.post(
                "/api/v1/orchestration/pipeline",
                json={
                    "target_url": "https://example.com",
                    "focus_keyword": "local seo",
                    "dry_run": True,
                },
            )
            assert pipeline.status_code == 200
            assert pipeline.json()["overall_status"] == "completed"
            assert pipeline.json()["phases_executed"] == 10

            framework = client.post(
                "/api/v1/framework/seo",
                json={
                    "topic": "local seo",
                    "enable_live": False,
                    "write_artifacts": False,
                },
            )
            assert framework.status_code == 200
            assert framework.json()["status"] == "success"
            assert framework.json()["keywords"] > 0

            analytics = client.get("/api/v1/analytics", params={"url": "https://example.com"})
            assert analytics.status_code == 200
            assert analytics.json()["status"] == "success"

    def test_malformed_and_edge_case_inputs_return_4xx_not_500(self) -> None:
        with TestClient(api_app, raise_server_exceptions=False) as client:
            bad_json = client.post(
                "/api/v1/jobs",
                content="{bad json",
                headers={"Content-Type": "application/json"},
            )
            assert bad_json.status_code == 422

            bad_uuid = client.get("/api/v1/jobs/not-a-uuid")
            assert bad_uuid.status_code == 422

            neg_limit = client.get("/api/v1/jobs", params={"limit": -1, "offset": 0})
            assert neg_limit.status_code == 422

            neg_offset = client.get("/api/v1/jobs", params={"limit": 10, "offset": -5})
            assert neg_offset.status_code == 422

            zero_limit = client.get("/api/v1/jobs", params={"limit": 0})
            assert zero_limit.status_code == 422

            bad_audit = client.post("/api/v1/audit/content", json={})
            assert bad_audit.status_code == 422

            bad_phase = client.post("/api/v1/orchestration/phase/99", json={})
            assert bad_phase.status_code == 400


class TestSrcMainHardening:
    """Regression tests for src.main:app (invoked by `python seo_cli.py serve`)."""

    def test_health_ready_profile_docs_and_dashboard(self) -> None:
        with TestClient(cli_serve_app) as client:
            root = client.get("/")
            assert root.status_code == 200
            assert root.json()["dashboard"] == "/dashboard"
            assert root.headers["content-security-policy"] == "default-src 'self'"

            health = client.get("/health")
            assert health.status_code == 200
            assert health.json()["status"] == "healthy"

            ready = client.get("/ready")
            assert ready.status_code == 200
            ready_data = ready.json()
            assert ready_data["ready"] is True
            assert ready_data["mode"] == "local"
            assert ready_data["checks"]["database"] == "local_fallback"
            assert ready_data["checks"]["job_store"] == "ok"

            profile = client.get("/api/v1/profile")
            assert profile.status_code == 200
            prof_data = profile.json()
            assert isinstance(prof_data["cpu_percent"], (int, float))
            assert isinstance(prof_data["memory_rss_mb"], (int, float))
            assert isinstance(prof_data["threads"], int)

            docs = client.get("/docs")
            assert docs.status_code == 200
            assert "cdn.jsdelivr.net" in docs.headers["content-security-policy"]

            dash = client.get("/dashboard")
            assert dash.status_code == 200
            assert "'unsafe-inline'" in dash.headers["content-security-policy"]
            assert "SEO/GEO API Dashboard" in dash.text

    def test_seo_api_exception_returns_404_not_500(self) -> None:
        with TestClient(cli_serve_app, raise_server_exceptions=False) as client:
            resp = client.get("/api/v1/agents/nonexistent")
            assert resp.status_code == 404
            data = resp.json()
            assert data["error_code"] == "ERR_NOT_FOUND"
            assert "nonexistent" in data["message"]

    def test_global_exception_handler_does_not_crash_on_request_state(self) -> None:
        with patch(
            "src.api.routes.health.get_runtime_profile",
            side_effect=RuntimeError("simulated profile boom"),
        ):
            with TestClient(cli_serve_app, raise_server_exceptions=False) as client:
                resp = client.get("/api/v1/profile")
                assert resp.status_code == 500
                data = resp.json()
                assert data["error"] == "Internal server error"
                assert data["detail"] == "Internal server error"
                assert "simulated profile boom" not in data["detail"]
                assert data["timestamp"]


class TestSEOCliLocalCommands:
    """Verify seo_cli.py local commands work offline."""

    def test_sitemap_command_outputs_valid_xml(self) -> None:
        proc = subprocess.run(
            [sys.executable, "seo_cli.py", "sitemap", "https://example.com"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode == 0, proc.stderr
        assert "<?xml version=\"1.0\" encoding=\"UTF-8\"?>" in proc.stdout
        assert "<loc>https://example.com</loc>" in proc.stdout

    def test_sitemap_command_writes_output_file(self, tmp_path: Path) -> None:
        out_file = tmp_path / "sitemap.xml"
        proc = subprocess.run(
            [
                sys.executable,
                "seo_cli.py",
                "sitemap",
                "https://example.com",
                "--output",
                str(out_file),
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode == 0, proc.stderr
        assert out_file.is_file()
        content = out_file.read_text(encoding="utf-8")
        assert "<loc>https://example.com</loc>" in content

    def test_serve_command_wires_src_main_app(self) -> None:
        import seo_cli

        with patch("uvicorn.run") as mock_run:
            seo_cli.run_serve(8099)
            mock_run.assert_called_once()
            args, kwargs = mock_run.call_args
            assert args[0] is cli_serve_app
            assert kwargs["port"] == 8099
