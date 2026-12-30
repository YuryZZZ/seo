"""Security, CLI, CORS, Dashboard, and Gate 2 regression tests (TASK-145).

All tests run strictly offline/locally without GCP credentials, network calls,
or paid APIs.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

import seo_cli
from src.api.config import (
    DEFAULT_CORS_ORIGINS,
    Settings,
    cors_allow_credentials,
    parse_cors_origins,
)
from src.api.main import app as api_app
from src.full_scale_cost_contracts import FullScaleCostContractsBuilder
from src.main import app as cli_serve_app
from src.validation_gates import GateRegistry


@pytest.fixture(autouse=True)
def _isolate_local_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep tests strictly local and independent of ambient cloud env vars."""
    for var in (
        "GOOGLE_CLOUD_PROJECT",
        "PROJECT_ID",
        "DATABASE_URL",
        "SEARCH_SILO_LOCAL_URL",
        "WATERFALL_LOCAL_URL",
    ):
        monkeypatch.delenv(var, raising=False)


# ── 1. seo_cli.py: serve --host & pSEO traversal / XSS hardening ──────────────


class TestSEOCliSecurityAndHost:
    def test_serve_help_exposes_host_defaulting_to_loopback(self) -> None:
        proc = subprocess.run(
            [sys.executable, "seo_cli.py", "serve", "--help"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode == 0, proc.stderr
        assert "--host" in proc.stdout
        assert "127.0.0.1" in proc.stdout

    def test_serve_parse_args_defaults_host_to_loopback(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(sys, "argv", ["seo_cli.py", "serve"])
        args = seo_cli.parse_args()
        assert args.command == "serve"
        assert args.host == "127.0.0.1"
        assert args.port == 8080

    def test_serve_parse_args_accepts_custom_host_and_port(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            sys,
            "argv",
            ["seo_cli.py", "serve", "--host", "127.0.0.2", "--port", "8199"],
        )
        args = seo_cli.parse_args()
        assert args.host == "127.0.0.2"
        assert args.port == 8199

    def test_run_serve_defaults_to_loopback_and_accepts_override(self) -> None:
        with patch("uvicorn.run") as mock_run:
            seo_cli.run_serve(8099)
            args, kwargs = mock_run.call_args
            assert args[0] is cli_serve_app
            assert kwargs["host"] == "127.0.0.1"
            assert kwargs["port"] == 8099

        with patch("uvicorn.run") as mock_run:
            seo_cli.run_serve(8099, host="0.0.0.0")
            args, kwargs = mock_run.call_args
            assert args[0] is cli_serve_app
            assert kwargs["host"] == "0.0.0.0"
            assert kwargs["port"] == 8099

    def test_main_passes_host_to_run_serve(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            sys,
            "argv",
            ["seo_cli.py", "serve", "--host", "127.0.0.5", "--port", "8123"],
        )
        with patch("seo_cli.run_serve") as mock_serve:
            seo_cli.main()
            mock_serve.assert_called_once_with(8123, host="127.0.0.5")

    def test_resolve_safe_output_path_blocks_traversal(self, tmp_path: Path) -> None:
        out_dir = tmp_path / "pseo_out"
        out_dir.mkdir()

        safe = seo_cli._resolve_safe_output_path(out_dir, "valid-slug_1.html")
        assert safe.parent == out_dir.resolve()
        assert safe.name == "valid-slug_1.html"

        for dangerous in ("../../outside.html", "../sibling.html", "..\\..\\evil.html", ".", "sub/nested.html"):
            with pytest.raises(ValueError):
                seo_cli._resolve_safe_output_path(out_dir, dangerous)

    def test_sanitize_filename_stem_handles_none_and_seed_key_traversal(self, tmp_path: Path) -> None:
        assert seo_cli._sanitize_filename_stem(None, "page-7") == "page-7"
        assert seo_cli._sanitize_filename_stem("../../../", "page-3", lowercase=True) == "page-3"

        dataset_path = tmp_path / "seed_rows.json"
        out_dir = tmp_path / "seed_out"
        rows = [
            {
                "seed": "../../Escape/Attempt",
                "title": "Seed Title",
                "meta": "Seed Meta",
                "h1": "Seed H1",
                "body": "Seed Body",
            },
            {
                "seed": None,
                "title": "Null Seed",
                "meta": "Meta",
                "h1": "H1",
                "body": "Body",
            },
        ]
        dataset_path.write_text(json.dumps(rows), encoding="utf-8")

        seo_cli.run_pseo(
            data_path=str(dataset_path),
            title_tmpl="{{ title }}",
            meta_tmpl="{{ meta }}",
            h1_tmpl="{{ h1 }}",
            body_tmpl="{{ body }}",
            out_dir=str(out_dir),
            spin=False,
            seed_key="seed",
        )
        assert (out_dir / "escape-attempt.html").is_file()
        assert (out_dir / "page-1.html").is_file()

    def test_run_pseo_sanitizes_filenames_blocks_traversal_and_escapes_html(self, tmp_path: Path) -> None:
        dataset_path = tmp_path / "rows.json"
        out_dir = tmp_path / "nested" / "pseo_out"
        sentinel_parent = tmp_path / "nested"

        rows = [
            {
                "slug": "../../evil",
                "title": "Best <script>alert(1)</script> & Guide",
                "meta": 'Quote "attack" <script>alert(1)</script>',
                "h1": "Heading <script>alert(1)</script>",
                "body": "Line 1 <script>alert(1)</script>\nLine 2 & safe",
            },
            {
                "slug": "../../..",
                "title": "Fallback Slug Page",
                "meta": "Clean meta",
                "h1": "Clean H1",
                "body": "First line\r\nSecond line",
            },
        ]
        dataset_path.write_text(json.dumps(rows), encoding="utf-8")

        seo_cli.run_pseo(
            data_path=str(dataset_path),
            title_tmpl="{{ title }}",
            meta_tmpl="{{ meta }}",
            h1_tmpl="{{ h1 }}",
            body_tmpl="{{ body }}",
            out_dir=str(out_dir),
            spin=False,
            seed_key=None,
        )

        # Ensure nothing was written outside out_dir
        assert not (sentinel_parent / "evil.html").exists()
        assert not (tmp_path / "evil.html").exists()

        generated = sorted(out_dir.iterdir())
        assert len(generated) == 2

        for path in generated:
            assert path.resolve().parent == out_dir.resolve()
            assert path.suffix == ".html"
            assert re.fullmatch(r"[A-Za-z0-9_-]+", path.stem), f"Unsanitized filename: {path.name}"

        escaped_file = out_dir / "evil.html"
        assert escaped_file.is_file()
        html_text = escaped_file.read_text(encoding="utf-8")

        # Raw script tags must never appear unescaped in title/meta/h1/body
        assert "<script>" not in html_text
        assert "</script>" not in html_text

        # Escaped entities and safe <br> line breaks must be present across all four fields
        assert "<title>Best &lt;script&gt;alert(1)&lt;/script&gt; &amp; Guide</title>" in html_text
        assert 'content="Quote &quot;attack&quot; &lt;script&gt;alert(1)&lt;/script&gt;"' in html_text
        assert "<h1>Heading &lt;script&gt;alert(1)&lt;/script&gt;</h1>" in html_text
        assert "Line 1 &lt;script&gt;alert(1)&lt;/script&gt;<br>Line 2 &amp; safe" in html_text

        # Pure traversal slug falls back safely to page-1.html
        fallback_file = out_dir / "page-1.html"
        assert fallback_file.is_file()
        assert "First line<br>Second line" in fallback_file.read_text(encoding="utf-8")


# ── 2. CORS Compliance (config, src/api/main.py, src/main.py) ─────────────────


class TestCORSCompliance:
    def test_default_cors_origins_are_safe_localhost_list(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("SEO_CORS_ORIGINS", raising=False)
        cfg = Settings()
        assert "*" not in cfg.cors_origins
        assert cfg.cors_allow_credentials is True
        for expected in (
            "http://localhost:8080",
            "http://127.0.0.1:8080",
            "http://localhost:8081",
            "http://127.0.0.1:8081",
            "http://localhost:8082",
            "http://127.0.0.1:8082",
            "http://localhost:8088",
            "http://127.0.0.1:8088",
        ):
            assert expected in cfg.cors_origins

    def test_wildcard_origin_disables_allow_credentials(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SEO_CORS_ORIGINS", "*")
        cfg = Settings()
        assert cfg.cors_origins == ["*"]
        assert cfg.cors_allow_credentials is False

        assert cors_allow_credentials(["http://localhost:8080", "*"]) is False
        assert cors_allow_credentials(["http://localhost:8080"]) is True
        assert parse_cors_origins("  ") == [o.strip() for o in DEFAULT_CORS_ORIGINS.split(",")]

    @pytest.mark.parametrize("target_app", [api_app, cli_serve_app])
    def test_app_cors_middleware_never_combines_wildcard_and_credentials(self, target_app) -> None:
        cors_entries = [m for m in target_app.user_middleware if m.cls is CORSMiddleware]
        assert len(cors_entries) == 1
        opts = cors_entries[0].kwargs
        origins = opts.get("allow_origins", [])
        allow_creds = opts.get("allow_credentials", False)
        assert not ("*" in origins and allow_creds is True)

    @pytest.mark.parametrize("target_app", [api_app, cli_serve_app])
    def test_cors_headers_allow_localhost_and_block_untrusted_origin(self, target_app) -> None:
        with TestClient(target_app) as client:
            for allowed_origin in ("http://127.0.0.1:8081", "http://127.0.0.1:8082"):
                ok_resp = client.get("/health", headers={"Origin": allowed_origin})
                assert ok_resp.status_code == 200
                assert ok_resp.headers.get("access-control-allow-origin") == allowed_origin
                assert ok_resp.headers.get("access-control-allow-credentials") == "true"

            blocked_resp = client.get("/health", headers={"Origin": "https://untrusted.example"})
            assert blocked_resp.status_code == 200
            assert "access-control-allow-origin" not in blocked_resp.headers


class TestGlobalExceptionHandlerPreservesWave1Behavior:
    def test_src_main_500_handler_logs_server_side_and_returns_timestamp(self, caplog) -> None:
        err_msg = "simulated profile error"
        with patch(
            "src.api.routes.health.get_runtime_profile",
            side_effect=RuntimeError(err_msg),
        ):
            with caplog.at_level("ERROR", logger="SEO_GEO_Framework"):
                with TestClient(cli_serve_app, raise_server_exceptions=False) as client:
                    resp = client.get("/api/v1/profile")

        assert resp.status_code == 500
        data = resp.json()
        assert data["error"] == "Internal server error"
        assert data["detail"] == "Internal server error"
        assert err_msg not in data["detail"]
        assert data["timestamp"]
        assert any(err_msg in rec.getMessage() for rec in caplog.records)


# ── 3. Local Costs & Contracts Summary Route + Dashboard Card ─────────────────


class TestCostsContractsSummaryAndDashboard:
    @pytest.mark.parametrize("target_app", [api_app, cli_serve_app])
    def test_costs_contracts_summary_without_disk_artifact(
        self, target_app, tmp_path: Path
    ) -> None:
        missing_summary = tmp_path / "output" / "full_scale" / "summary.json"
        patch_target = (
            "src.api.main._FULL_SCALE_SUMMARY_PATH"
            if target_app is api_app
            else "src.main._FULL_SCALE_SUMMARY_PATH"
        )
        with patch(patch_target, missing_summary):
            with TestClient(target_app) as client:
                resp = client.get("/api/v1/local/costs-contracts/summary")
                assert resp.status_code == 200
                data = resp.json()

        assert data["status"] == "ok"
        assert data["mode"] == "local"
        assert data["counts"]["clause_families"] == len(FullScaleCostContractsBuilder.CLAUSE_FAMILIES)
        assert data["counts"]["service_child_page_types"] == len(
            FullScaleCostContractsBuilder.SERVICE_CHILD_PAGE_TYPES
        )
        assert data["counts"]["total_clause_signals"] == sum(
            len(meta["signals"]) for meta in FullScaleCostContractsBuilder.CLAUSE_FAMILIES.values()
        )
        assert data["service_child_page_types"] == list(
            FullScaleCostContractsBuilder.SERVICE_CHILD_PAGE_TYPES
        )
        family_ids = {item["id"] for item in data["clause_families"]}
        assert family_ids == set(FullScaleCostContractsBuilder.CLAUSE_FAMILIES.keys())
        assert data["summary_artifact"]["present"] is False
        assert data["summary_artifact"]["data"] is None
        assert data["local_services"]["search_silo_url"] == "http://127.0.0.1:8081"
        assert data["local_services"]["waterfall_studio_url"] == "http://127.0.0.1:8082/v2/studio"

    def test_costs_contracts_summary_local_service_url_env_overrides_and_scheme_guard(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SEARCH_SILO_LOCAL_URL", "http://127.0.0.1:8181")
        monkeypatch.setenv("WATERFALL_LOCAL_URL", "https://localhost:8282/studio")
        with TestClient(api_app) as client:
            resp = client.get("/api/v1/local/costs-contracts/summary")
            assert resp.status_code == 200
            services = resp.json()["local_services"]
            assert services["search_silo_url"] == "http://127.0.0.1:8181"
            assert services["waterfall_studio_url"] == "https://localhost:8282/studio"

        # Unsafe schemes must fall back to safe 127.0.0.1 defaults
        monkeypatch.setenv("SEARCH_SILO_LOCAL_URL", "javascript:alert(1)")
        monkeypatch.setenv("WATERFALL_LOCAL_URL", "data:text/html,<script>evil()</script>")
        with TestClient(api_app) as client:
            resp = client.get("/api/v1/local/costs-contracts/summary")
            assert resp.status_code == 200
            services = resp.json()["local_services"]
            assert services["search_silo_url"] == "http://127.0.0.1:8081"
            assert services["waterfall_studio_url"] == "http://127.0.0.1:8082/v2/studio"

    def test_costs_contracts_summary_loads_disk_artifact_when_present(self, tmp_path: Path) -> None:
        summary_file = tmp_path / "summary.json"
        expected_payload = {
            "generated_at": "2026-12-30T10:00:00+00:00",
            "counts": {"services": 12, "pages": 120, "topics": 24},
        }
        summary_file.write_text(json.dumps(expected_payload), encoding="utf-8")

        with patch("src.api.main._FULL_SCALE_SUMMARY_PATH", summary_file):
            with TestClient(api_app) as client:
                resp = client.get("/api/v1/local/costs-contracts/summary")
                assert resp.status_code == 200
                data = resp.json()

        assert data["summary_artifact"]["present"] is True
        assert data["summary_artifact"]["data"] == expected_payload

    def test_costs_contracts_summary_handles_corrupt_json_gracefully(self, tmp_path: Path) -> None:
        corrupt_file = tmp_path / "summary.json"
        corrupt_file.write_text("{not-valid-json", encoding="utf-8")

        with patch("src.api.main._FULL_SCALE_SUMMARY_PATH", corrupt_file):
            with TestClient(api_app) as client:
                resp = client.get("/api/v1/local/costs-contracts/summary")
                assert resp.status_code == 200
                data = resp.json()

        assert data["summary_artifact"]["present"] is True
        assert data["summary_artifact"]["data"] is None
        assert data["summary_artifact"]["error"] == "invalid_json"

    @pytest.mark.parametrize("target_app", [api_app, cli_serve_app])
    def test_dashboard_renders_costs_contracts_card_safely_with_studio_links(self, target_app) -> None:
        with TestClient(target_app) as client:
            resp = client.get("/dashboard")
            assert resp.status_code == 200
            html_body = resp.text

        assert "Costs &amp; Contracts Local Research Summary" in html_body
        assert "/api/v1/local/costs-contracts/summary" in html_body
        assert "http://127.0.0.1:8081" in html_body
        assert "http://127.0.0.1:8082/v2/studio" in html_body
        assert "textContent" in html_body
        assert "innerHTML" not in html_body


# ── 4. Gate 2 Schema Fidelity Tightening (src/validation_gates.py) ────────────


class TestGate2VisibleSchemaTightening:
    @pytest.fixture
    def registry(self) -> GateRegistry:
        return GateRegistry()

    @pytest.mark.parametrize(
        "invalid_payload",
        [
            {},
            {"schema": {}},
            {"schema": {"foo": "bar"}},
            {"schema": {"@type": ""}},
            {"schema": {"@type": "   "}},
            {"schema": {"@graph": []}},
            {"schema": {"@graph": [{"foo": "bar"}]}},
            {"schemas": [{"foo": "bar"}]},
            {"results": {"phase_6": {"schema_types_generated": []}}},
        ],
    )
    def test_gate2_rejects_empty_or_non_schema_dicts(
        self, registry: GateRegistry, invalid_payload: dict
    ) -> None:
        res = registry.run_gate("Visible Schema Fidelity", invalid_payload)
        assert res.passed is False
        assert res.details["schema_types"] == []
        assert "No schema markup found" in res.message

    def test_gate2_accepts_valid_type_graph_list_and_phase6(self, registry: GateRegistry) -> None:
        res_type = registry.run_gate("Visible Schema Fidelity", {"schema": {"@type": "Article"}})
        assert res_type.passed is True
        assert res_type.details["schema_types"] == ["Article"]

        res_graph = registry.run_gate(
            "Visible Schema Fidelity",
            {
                "schema": {
                    "@context": "https://schema.org",
                    "@graph": [{"@type": "Organization"}, {"@type": "WebPage"}],
                }
            },
        )
        assert res_graph.passed is True
        assert res_graph.details["schema_types"] == ["Organization", "WebPage"]

        res_list = registry.run_gate(
            "Visible Schema Fidelity",
            {"schemas": [{"@type": "FAQPage"}]},
        )
        assert res_list.passed is True
        assert res_list.details["schema_types"] == ["FAQPage"]

        res_p6 = registry.run_gate(
            "Visible Schema Fidelity",
            {"results": {"phase_6": {"schema_types_generated": ["HowTo"]}}},
        )
        assert res_p6.passed is True
        assert res_p6.details["schema_types"] == ["HowTo"]
