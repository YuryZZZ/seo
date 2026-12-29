"""Verification tests for W9/W10/W11 infrastructure, build gates, and legacy API hardening."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

APP_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
CLOUDBUILD_PATH = APP_ROOT / "infra" / "gcp" / "cloudbuild.waterfall-v2.yaml"
BOOTSTRAP_PS1_PATH = APP_ROOT / "infra" / "gcp" / "bootstrap_isolated_seo_project.ps1"
README_PATH = APP_ROOT / "README.md"
APP_TS_PATH = APP_ROOT / "apps" / "api" / "src" / "app.ts"
APPROVAL_SCRIPT_PATH = APP_ROOT / "scripts" / "run_5agent_prompt_approval.py"


def _load_approval_module():
    spec = importlib.util.spec_from_file_location("wf2_approval_gate_test", str(APPROVAL_SCRIPT_PATH))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestCloudBuildAndInfraGates(unittest.TestCase):
    """Verify Cloud Build CI gates, region consistency, and bootstrap script wiring."""

    def test_cloudbuild_has_pytest_contract_gates_and_europe_west2(self) -> None:
        text = CLOUDBUILD_PATH.read_text(encoding="utf-8")

        self.assertIn("_REGION: europe-west2", text)
        self.assertNotIn("us-central1", text)

        self.assertIn("pip install --quiet --no-cache-dir jsonschema pytest", text)
        self.assertIn("pytest", text)
        self.assertIn("test_enterprise_waterfall_v2.py", text)
        self.assertIn("test_five_model_council.py", text)
        self.assertIn("test_infra_and_build_gates.py", text)
        self.assertIn("patch_and_validate_waterfall_v4_8_spec.py --check-only", text)
        self.assertIn("waterfall-contracts/scripts/validate_contracts.py", text)
        self.assertIn("Structural dry-run validation", text)

        # Validation + pytest gates must execute BEFORE docker build / push / deploy
        pytest_pos = text.index("pytest")
        contract_pos = text.index("validate_contracts.py")
        docker_build_pos = text.index("gcr.io/cloud-builders/docker")
        deploy_pos = text.index("gcr.io/google.com/cloudsdktool/cloud-sdk")
        self.assertLess(contract_pos, docker_build_pos)
        self.assertLess(pytest_pos, docker_build_pos)
        self.assertLess(docker_build_pos, deploy_pos)

    def test_bootstrap_script_uses_europe_west2_and_valid_search_silo_path(self) -> None:
        text = BOOTSTRAP_PS1_PATH.read_text(encoding="utf-8")

        self.assertIn('"europe-west2"', text)
        self.assertNotIn("us-central1", text)
        self.assertIn("legalai", text)
        self.assertIn("-DeploySearchSilo", text)
        self.assertIn(r"..\..\..\..\search-silo\deploy-leadenrich.ps1", text)
        self.assertTrue((REPO_ROOT / "search-silo" / "deploy-leadenrich.ps1").exists())

        # Ensure retired dead variables from W11 are gone
        for dead_param in ("$SiloDbSecret", "$SiloApiService", "$SiloJobName"):
            self.assertNotIn(dead_param, text)

    def test_readme_marks_node_ts_legacy_and_points_to_python_v2_runtime(self) -> None:
        text = README_PATH.read_text(encoding="utf-8")

        self.assertIn("LEGACY", text)
        self.assertIn("seo-waterfall-v2-runner", text)
        self.assertIn("60-column", text)
        self.assertIn("europe-west2", text)
        self.assertIn("waterfall_v2_cloudrun_server.py", text)


class TestLegacyApiSecurityHardening(unittest.TestCase):
    """Verify legacy Fastify app.ts restricts CORS and enforces bearer auth."""

    def test_app_ts_has_restricted_cors_and_fail_closed_bearer_auth(self) -> None:
        text = APP_TS_PATH.read_text(encoding="utf-8")

        self.assertNotIn("origin: true", text)
        self.assertIn("ALLOWED_ORIGINS", text)
        self.assertIn("http://localhost:3000", text)
        self.assertIn("API_AUTH_TOKEN", text)
        self.assertIn("WATERFALL_API_TOKEN", text)
        self.assertIn("503", text)
        self.assertIn("401", text)
        self.assertIn("Bearer", text)
        self.assertIn("timingSafeEqual", text)
        self.assertIn("'/health'", text)
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            self.assertIn(method, text)


class TestPromptApprovalDryRunLabeling(unittest.TestCase):
    """Verify run_5agent_prompt_approval.py distinguishes dry-run vs live approval in JSON output."""

    def test_dry_run_labels_structural_only_and_not_live(self) -> None:
        mod = _load_approval_module()
        summary = mod.run_prompt_approval_batch(field_id="L4-907", dry_run=True)

        self.assertEqual(summary["mode"], "dry_run_structural_only")
        self.assertTrue(summary["dry_run"])
        self.assertFalse(summary["live_llm_evaluated"])
        self.assertEqual(len(summary["results"]), 1)
        col = summary["results"][0]
        self.assertEqual(col["mode"], "dry_run_structural_only")
        self.assertFalse(col["live_llm_evaluated"])

    def test_live_mode_labels_live_council_approved(self) -> None:
        mod = _load_approval_module()
        fake_lf = mod._load_langfuse_client(dry_run=True)

        with (
            mock.patch.object(mod, "_load_langfuse_client", return_value=fake_lf),
            mock.patch.object(mod, "_call_llm_proxy", return_value="APPROVED: verified in test"),
        ):
            summary = mod.run_prompt_approval_batch(field_id="L4-907", dry_run=False)

        self.assertEqual(summary["mode"], "live_council_approved")
        self.assertFalse(summary["dry_run"])
        self.assertTrue(summary["live_llm_evaluated"])
        self.assertEqual(len(summary["results"]), 1)
        col = summary["results"][0]
        self.assertEqual(col["mode"], "live_council_approved")
        self.assertTrue(col["live_llm_evaluated"])

    def test_cli_dry_run_outputs_explicit_mode_json(self) -> None:
        for extra_args in ([], ["--dry-run"]):
            proc = subprocess.run(
                [sys.executable, str(APPROVAL_SCRIPT_PATH), "--field-id", "L4-907", *extra_args],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["mode"], "dry_run_structural_only")
            self.assertTrue(payload["dry_run"])
            self.assertFalse(payload["live_llm_evaluated"])


if __name__ == "__main__":
    unittest.main()
