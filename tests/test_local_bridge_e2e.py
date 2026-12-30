"""Tests for scripts/local_bridge_e2e.py and scripts/run_local_stack.py cross-service & --bridge-check integration."""

from __future__ import annotations

import ast
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import local_bridge_e2e as bridge  # noqa: E402
import run_local_stack as launcher  # noqa: E402


class TestLocalBridgeE2E:
    def test_full_3app_local_e2e_bridge_zero_gcp_and_persisted_artifacts(self, tmp_path: Path) -> None:
        poisoned_env = {
            "GCP_PROJECT": "should-never-be-used",
            "GOOGLE_CLOUD_PROJECT": "should-never-be-used",
            "GOOGLE_APPLICATION_CREDENTIALS": "/nonexistent/sa.json",
            "WATERFALL_GCS_BUCKET": "forbidden-bucket",
            "GCS_BRIEF_BUCKET": "forbidden-brief-bucket",
            "GCS_BRIEF_UPLOAD": "1",
            "OPENAI_API_KEY": "sk-forbidden-key",
            "ANTHROPIC_API_KEY": "sk-ant-forbidden",
            "GEMINI_API_KEY": "AIza-forbidden",
            "SERPER_API_KEY": "serper-forbidden",
            "LANGFUSE_SECRET_KEY": "lf-forbidden-secret",
        }
        rt_dir = tmp_path / "bridge_runtime"

        with patch.dict(os.environ, poisoned_env, clear=False):
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = bridge.main(["--json", "--runtime-dir", str(rt_dir)])

        assert rc == 0
        raw_out = buf.getvalue()
        for secret_val in (
            "sk-forbidden-key",
            "sk-ant-forbidden",
            "AIza-forbidden",
            "lf-forbidden-secret",
            "sk-bridge-sentinel-redact-111111",
            "lf-bridge-sentinel-redact-222222",
            "bridge-sentinel-token-333333",
            "tok-bridge-sentinel-redact-444444",
            "BRIDGE_TRAVERSAL_SENTINEL_DO_NOT_LEAK",
        ):
            assert secret_val not in raw_out

        report = json.loads(raw_out)
        assert report["bridge"] == "local_3app_e2e"
        assert report["status"] == "ok"
        assert report["ok"] is True
        assert report["all_ok"] is True
        assert report["zero_gcp"] is True
        assert report["zero_paid_apis"] is True
        assert report["synthetic_demo"] is True
        assert report["temp_runtime_cleaned"] is False
        assert report["runtime_dir"] == str(rt_dir.resolve())

        stages = report["stages"]
        assert set(stages.keys()) == {
            "step1_search_silo_brief",
            "step2_waterfall_generate",
            "step3_root_seo_validation",
        }

        # Step 1: Search Silo brief export + SHA-256 + schema validation
        s1 = stages["step1_search_silo_brief"]
        assert s1["ok"] is True
        assert s1["synthetic_demo"] is True
        assert s1["seed"]["synthetic_demo"] is True
        assert s1["seed"]["seeded"] is True
        assert s1["sha256_verified"] is True
        assert len(s1["research_brief_sha256"]) == 64
        assert s1["schema_validation"]["ok"] is True
        assert s1["schema_validation"]["missing_keys"] == []
        assert s1["schema_validation"]["extra_keys"] == []
        assert s1["data_completeness"] == {
            "serp": True,
            "competitor_pages": True,
            "owned_metrics": True,
            "ai_citations": True,
        }

        brief_file = Path(s1["research_brief_path"])
        assert brief_file.is_file()
        assert hashlib.sha256(brief_file.read_bytes()).hexdigest() == s1["research_brief_sha256"]

        # Step 1b: Search Silo Studio cross-app navigation (GET /)
        silo_nav = s1["studio_cross_nav"]
        assert silo_nav["ok"] is True
        assert silo_nav["endpoint"] == "/"
        assert silo_nav["http_status"] == 200
        assert "text/html" in silo_nav["content_type"].lower()
        assert silo_nav["html_bytes"] > 200
        assert silo_nav["zero_innerhtml"] is True
        assert silo_nav["has_waterfall_studio_link"] is True
        assert silo_nav["has_btn_open_waterfall"] is True
        assert silo_nav["has_waterfall_studio_url"] is True
        assert silo_nav["has_btn_export_brief"] is True

        # Re-running Step 1 on the same populated runtime dir must NOT re-seed
        s1_second = bridge.run_step1_search_silo_brief(rt_dir)
        assert s1_second["ok"] is True
        assert s1_second["seed"]["synthetic_demo"] is True
        assert s1_second["seed"]["seeded"] is False
        assert s1_second["seed"]["already_populated"] is True

        # Step 2: Waterfall Content OS v2 local generation + LocalStateStore persistence
        s2 = stages["step2_waterfall_generate"]
        assert s2["ok"] is True
        assert s2["http_status"] == 200
        assert s2["dry_run"] is True
        assert s2["defer_media"] is True
        assert s2["research_brief_sha256"] == s1["research_brief_sha256"]
        assert s2["research_brief_loaded"] is True
        assert "masterpiece_page_ssr_html" in s2["deliverable_keys"]
        assert "masterpiece_page_md" in s2["deliverable_keys"]
        assert s2["ssr_html_bytes"] > 200
        assert s2["markdown_bytes"] > 100

        lss = s2["local_state_store"]
        assert set(lss["persisted_files_verified"]) == {
            "masterpiece_page.html",
            "masterpiece_page.md",
            "deliverable_manifest.json",
        }
        assert lss["published_artifact_count"] >= 3
        out_dir = Path(lss["local_output"]["output_dir"])
        assert (out_dir / "masterpiece_page.html").is_file()
        assert (out_dir / "masterpiece_page.md").is_file()
        assert (out_dir / "deliverable_manifest.json").is_file()
        assert not (Path(lss["state_dir"]) / "bridge_traversal_sentinel.txt").exists()

        # Step 2 loopback HTTP checks: /v2/studio, /v2/local-traces, /v2/published-artifacts/file
        http_eps = s2["local_http_endpoints"]
        assert http_eps["ok"] is True
        assert http_eps["loopback_host"] == "127.0.0.1"

        studio_ep = http_eps["studio"]
        assert studio_ep["ok"] is True
        assert studio_ep["http_status"] == 200
        assert "text/html" in studio_ep["content_type"].lower()
        assert studio_ep["html_bytes"] > 500
        assert studio_ep["has_doctype_html"] is True
        assert studio_ep["has_studio_links"] is True
        assert studio_ep["zero_innerhtml"] is True
        assert studio_ep["has_nav_root_dashboard"] is True
        assert studio_ep["has_nav_search_silo_studio"] is True
        assert studio_ep["has_cross_nav_links"] is True

        traces_ep = http_eps["local_traces"]
        assert traces_ep["ok"] is True
        assert traces_ep["http_status"] == 200
        assert "application/json" in traces_ep["content_type"].lower()
        assert traces_ep["source"] == "local_jsonl"
        assert traces_ep["redaction_verified"] is True
        assert traces_ep["non_secret_tokens_preserved"] is True

        art_file_ep = http_eps["published_artifact_file"]
        assert art_file_ep["ok"] is True
        assert art_file_ep["valid_artifact"]["ok"] is True
        assert art_file_ep["valid_artifact"]["http_status"] == 200
        assert "text/html" in art_file_ep["valid_artifact"]["content_type"].lower()
        assert art_file_ep["valid_artifact"]["nosniff"] is True
        assert art_file_ep["valid_artifact"]["matches_persisted_file"] is True
        assert art_file_ep["download_artifact"]["ok"] is True
        assert art_file_ep["download_artifact"]["http_status"] == 200
        assert 'attachment; filename="deliverable_manifest.json"' in art_file_ep["download_artifact"]["content_disposition"]
        assert art_file_ep["traversal_all_rejected"] is True
        assert len(art_file_ep["traversal_checks"]) >= 4
        for tr_chk in art_file_ep["traversal_checks"]:
            assert tr_chk["http_status"] == 400
            assert tr_chk["rejected"] is True
            assert tr_chk["sentinel_leaked"] is False

        sd_ep = http_eps["site_discovery"]
        assert sd_ep["ok"] is True
        assert sd_ep["http_status"] == 200
        assert "application/json" in sd_ep["content_type"].lower()
        assert sd_ep["schema_version"] == "site_discovery_v1"
        assert sd_ep["zero_gcp"] is True
        assert sd_ep["zero_network"] is True
        assert sd_ep["deterministic"] is True
        assert sd_ep["has_non_empty_plan"] is True
        assert sd_ep["malformed_all_rejected"] is True
        assert len(sd_ep["malformed_checks"]) >= 3
        for bad_chk in sd_ep["malformed_checks"]:
            assert bad_chk["http_status"] == 400
            assert bad_chk["rejected"] is True

        lg_ep = http_eps["local_graphs"]
        assert lg_ep["ok"] is True
        assert lg_ep["http_status"] == 200
        assert "application/json" in lg_ep["content_type"].lower()
        assert lg_ep["status"] == "ok"
        assert lg_ep["read_only"] is True
        assert lg_ep["graph_count"] >= 2
        assert lg_ep["all_ready"] is True
        assert {"article_masterpiece", "five_model_council"}.issubset(set(lg_ep["graph_ids"]))

        # Step 3: Root SEO/GEO Framework validation on generated SSR HTML
        s3 = stages["step3_root_seo_validation"]
        assert s3["ok"] is True
        eps = s3["endpoints"]
        assert eps["health"]["ok"] is True
        assert eps["health"]["http_status"] == 200
        assert eps["health"]["status"] == "healthy"
        assert eps["validation_audit"]["ok"] is True
        assert eps["validation_audit"]["http_status"] == 200
        assert isinstance(eps["validation_audit"]["seo_quality_score"], (int, float))
        assert eps["validation_audit"]["total_gates_evaluated"] >= 12

        assert eps["geo_optimizer_audit"]["ok"] is True
        assert eps["geo_optimizer_audit"]["http_status"] == 200
        assert isinstance(eps["geo_optimizer_audit"]["composite_geo_score"], (int, float))
        assert eps["geo_optimizer_audit"]["total_word_count"] > 0

        assert eps["content_audit"]["ok"] is True
        assert eps["content_audit"]["http_status"] == 200
        assert isinstance(eps["content_audit"]["overall_score"], (int, float))
        assert eps["content_audit"]["grade"]
        assert eps["content_audit"]["word_count"] > 0

        # Step 3d: Root Dashboard cross-app navigation (GET /dashboard)
        dash_nav = eps["dashboard_cross_nav"]
        assert dash_nav["ok"] is True
        assert dash_nav["endpoint"] == "/dashboard"
        assert dash_nav["http_status"] == 200
        assert "text/html" in dash_nav["content_type"].lower()
        assert dash_nav["html_bytes"] > 200
        assert dash_nav["zero_innerhtml"] is True
        assert dash_nav["has_search_silo_link"] is True
        assert dash_nav["has_waterfall_studio_link"] is True
        assert dash_nav["has_blueprint_builder_card"] is True

        # Top-level aggregated 3-app cross-navigation summary
        cross_nav = report["cross_app_navigation"]
        assert cross_nav["ok"] is True
        assert cross_nav["root_dashboard"]["ok"] is True
        assert cross_nav["search_silo_studio"]["ok"] is True
        assert cross_nav["waterfall_studio"]["ok"] is True

        # Human-readable formatter sanity check
        table = bridge.format_bridge_table(report)
        assert "ALL 3 BRIDGE STAGES PASSED" in table
        assert "cross_nav_ok=True" in table

    def test_default_temp_runtime_dir_is_cleaned_up(self) -> None:
        report = bridge.run_bridge_e2e()
        assert report["ok"] is True
        assert report["all_ok"] is True
        assert report["zero_gcp"] is True
        assert report["temp_runtime_cleaned"] is True
        assert report["runtime_dir"] is None

    def test_cli_parser_accepts_work_dir_and_runtime_dir(self, tmp_path: Path) -> None:
        parsed_work = bridge.build_parser().parse_args(["--json", "--work-dir", str(tmp_path)])
        assert parsed_work.json_output is True
        assert parsed_work.runtime_dir == str(tmp_path)
        parsed_rt = bridge.build_parser().parse_args(["--runtime-dir", str(tmp_path)])
        assert parsed_rt.runtime_dir == str(tmp_path)

    def test_waterfall_local_http_endpoints_studio_traces_and_artifact_traversal(self, tmp_path: Path) -> None:
        """Directly verify loopback /v2/studio, /v2/local-traces redaction, and /v2/published-artifacts/file."""
        import types

        bridge._ensure_sys_path(bridge.WATERFALL_SCRIPTS_DIR)
        wf_local = bridge._load_module_from_path(
            "test_bridge_wf_local_endpoints",
            bridge.WATERFALL_LOCAL_SERVER_SCRIPT,
        )
        state_dir = tmp_path / "wf_state"
        store = wf_local.LocalStateStore(state_dir)
        job_id = "bridge-unit-ep-check"
        html_body = "<!DOCTYPE html><html><body><h1>Bridge Artifact</h1></body></html>"
        store.save_published_deliverables(
            job_id,
            {
                "masterpiece_page.html": html_body,
                "deliverable_manifest.json": {"job_id": job_id, "status": "ok"},
            },
        )
        # Seed a real local trace file containing a secret key to verify live redaction as well
        trace_file = state_dir / "traces" / "langfuse_local_traces.jsonl"
        trace_file.parent.mkdir(parents=True, exist_ok=True)
        live_secret = "sk-live-trace-must-be-redacted-999999"
        trace_file.write_text(
            json.dumps({"trace_id": "t-1", "api_key": live_secret, "total_tokens": 55}) + "\n",
            encoding="utf-8",
        )
        dummy_server = types.SimpleNamespace(
            dispatch_request=lambda *a, **kw: (404, {"error": "unexpected fallback"}),
            _effective_max_request_body_bytes=lambda: 1024 * 1024,
        )

        report, errors = bridge.verify_waterfall_local_http_endpoints(
            wf_local,
            dummy_server,
            store,
            job_id=job_id,
            expected_html_bytes=html_body.encode("utf-8"),
        )
        assert errors == []
        assert report["ok"] is True
        assert report["studio"]["http_status"] == 200
        assert report["studio"]["has_doctype_html"] is True
        assert report["studio"]["zero_innerhtml"] is True
        assert report["studio"]["has_nav_root_dashboard"] is True
        assert report["studio"]["has_nav_search_silo_studio"] is True
        assert report["studio"]["has_cross_nav_links"] is True
        assert report["local_traces"]["http_status"] == 200
        assert report["local_traces"]["exists"] is True
        assert report["local_traces"]["count"] == 1
        assert report["local_traces"]["redaction_verified"] is True
        assert report["published_artifact_file"]["valid_artifact"]["http_status"] == 200
        assert report["published_artifact_file"]["valid_artifact"]["matches_persisted_file"] is True
        assert report["published_artifact_file"]["download_artifact"]["http_status"] == 200
        assert report["published_artifact_file"]["traversal_all_rejected"] is True
        assert report["site_discovery"]["ok"] is True
        assert report["site_discovery"]["http_status"] == 200
        assert report["site_discovery"]["schema_version"] == "site_discovery_v1"
        assert report["site_discovery"]["zero_gcp"] is True
        assert report["site_discovery"]["zero_network"] is True
        assert report["site_discovery"]["deterministic"] is True
        assert report["site_discovery"]["has_non_empty_plan"] is True
        assert report["site_discovery"]["malformed_all_rejected"] is True
        assert report["local_graphs"]["ok"] is True
        assert report["local_graphs"]["http_status"] == 200
        assert report["local_graphs"]["all_ready"] is True
        assert report["local_graphs"]["graph_count"] >= 2
        assert live_secret not in json.dumps(report)
        assert not (state_dir / "bridge_traversal_sentinel.txt").exists()


class TestRunLocalStackCrossServiceUrlsAndBridgeCheck:
    def test_cross_service_local_urls_injected_in_build_local_env_and_specs(self, tmp_path: Path) -> None:
        # Default ports via build_local_env()
        for key in ("root_seo_api", "search_silo_studio", "waterfall_v2_runner"):
            env = launcher.build_local_env(key, runtime_dir=tmp_path, base_env={"PATH": "/usr/bin"})
            assert env["ROOT_SEO_LOCAL_URL"] == "http://127.0.0.1:8080"
            assert env["SEARCH_SILO_LOCAL_URL"] == "http://127.0.0.1:8081"
            assert env["WATERFALL_LOCAL_URL"] == "http://127.0.0.1:8082"

        # Custom host & ports propagated via build_service_specs()
        cfg = launcher.parse_args(
            [
                "--serve",
                "--host",
                "127.0.0.1",
                "--root-port",
                "9180",
                "--search-silo-port",
                "9181",
                "--waterfall-port",
                "9182",
                "--runtime-dir",
                str(tmp_path),
            ],
            env={},
        )
        specs = launcher.build_service_specs(cfg, base_env={"PATH": "/usr/bin"})
        assert len(specs) == 3
        for spec in specs:
            assert spec.env["ROOT_SEO_LOCAL_URL"] == "http://127.0.0.1:9180"
            assert spec.env["SEARCH_SILO_LOCAL_URL"] == "http://127.0.0.1:9181"
            assert spec.env["WATERFALL_LOCAL_URL"] == "http://127.0.0.1:9182"

    def test_bridge_check_flag_parsing_and_integration(self) -> None:
        default_cfg = launcher.parse_args(["--check"], env={})
        assert default_cfg.bridge_check is False

        bridge_cfg = launcher.parse_args(["--check", "--bridge-check", "--json"], env={})
        assert bridge_cfg.mode == "check"
        assert bridge_cfg.bridge_check is True
        assert bridge_cfg.json_output is True

        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = launcher.main(["--check", "--bridge-check", "--json"])
        assert rc == 0

        report = json.loads(buf.getvalue())
        assert report["mode"] == "check"
        assert report["all_ok"] is True
        assert report["bridge_check"] is True
        assert set(report["services"].keys()) == {
            "root_seo_api",
            "search_silo_studio",
            "waterfall_v2_runner",
        }
        assert "bridge_e2e" in report
        assert report["bridge_e2e"]["ok"] is True
        assert report["bridge_e2e"]["cross_app_navigation"]["ok"] is True
        assert report["bridge_e2e"]["stages"]["step1_search_silo_brief"]["ok"] is True
        assert report["bridge_e2e"]["stages"]["step2_waterfall_generate"]["ok"] is True
        assert report["bridge_e2e"]["stages"]["step3_root_seo_validation"]["ok"] is True

        table = launcher.format_report_table(report)
        assert "3-App Local E2E Bridge" in table
        assert "ALL 3 SERVICES PASSED" in table


class TestFiveCoreLocalOperatorClisStrictJsonGate:
    CORE_OPERATOR_CLIS = (
        "scripts/local_doctor.py",
        "scripts/run_local_test_suite.py",
        "scripts/validate_costs_contracts_outputs.py",
        "scripts/local_bridge_e2e.py",
        "scripts/run_local_stack.py",
    )

    def test_all_five_core_local_operator_clis_enforce_allow_nan_false(self) -> None:
        """AST gate: every json.dumps(...) across all 5 core local operator CLIs must pass allow_nan=False."""
        violations: list[str] = []
        counts: dict[str, int] = {}

        for rel_path in self.CORE_OPERATOR_CLIS:
            file_path = REPO_ROOT / rel_path
            assert file_path.is_file(), f"Missing core local operator CLI: {rel_path}"
            tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=rel_path)
            dumps_calls = 0
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                is_json_dumps = (
                    isinstance(node.func, ast.Attribute)
                    and node.func.attr == "dumps"
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "json"
                )
                if not is_json_dumps:
                    continue
                dumps_calls += 1
                allow_nan_kw = next(
                    (kw for kw in node.keywords if kw.arg == "allow_nan"),
                    None,
                )
                if (
                    allow_nan_kw is None
                    or not isinstance(allow_nan_kw.value, ast.Constant)
                    or allow_nan_kw.value.value is not False
                ):
                    violations.append(f"{rel_path}:{node.lineno}")
            counts[rel_path] = dumps_calls
            assert dumps_calls >= 1, f"Expected >= 1 json.dumps call in {rel_path}"

        assert violations == [], (
            f"Found json.dumps() calls missing strict allow_nan=False in core local operator CLIs: {violations}"
        )
        assert counts["scripts/local_bridge_e2e.py"] >= 4

    def test_local_bridge_e2e_cli_rejects_non_finite_json_output(self) -> None:
        """Runtime proof: local_bridge_e2e.main(['--json']) rejects NaN/Inf via strict RFC-8259 JSON."""
        with patch.object(
            bridge,
            "run_local_bridge_e2e",
            return_value={"ok": True, "elapsed_ms": float("nan")},
        ):
            with pytest.raises(ValueError):
                bridge.main(["--json"])
