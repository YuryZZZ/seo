"""Tests for scripts/local_bridge_e2e.py and scripts/run_local_stack.py cross-service & --bridge-check integration."""

from __future__ import annotations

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
        for secret_val in ("sk-forbidden-key", "sk-ant-forbidden", "AIza-forbidden", "lf-forbidden-secret"):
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

        # Human-readable formatter sanity check
        table = bridge.format_bridge_table(report)
        assert "ALL 3 BRIDGE STAGES PASSED" in table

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
        assert report["bridge_e2e"]["stages"]["step1_search_silo_brief"]["ok"] is True
        assert report["bridge_e2e"]["stages"]["step2_waterfall_generate"]["ok"] is True
        assert report["bridge_e2e"]["stages"]["step3_root_seo_validation"]["ok"] is True

        table = launcher.format_report_table(report)
        assert "3-App Local E2E Bridge" in table
        assert "ALL 3 SERVICES PASSED" in table
