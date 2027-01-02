"""Unit & CLI tests for `scripts/run_local_test_suite.py` (TASK-216).

Verifies:
- Stdlib-only imports in `scripts/run_local_test_suite.py`
- `--dry-run --json` for `fast` and `full` profiles (zero subprocess execution, strict JSON)
- Zero-GCP / paid-API environment variable stripping (names only, secret values never leaked)
- `PYTHONPATH` unsetting specifically for `search_silo_full` bare-pytest verification
- Success (exit 0), failure (exit 1), `--fail-fast`, timeout (`124`), `OSError`, and unknown `--step` (exit 2)
- Real offline CLI smoke execution (`--profile fast --step local_doctor --json`)
"""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Mapping, Sequence

import pytest

from scripts import run_local_test_suite as runner_mod

REPO_ROOT = Path(__file__).resolve().parents[1]
RUNNER_SCRIPT = REPO_ROOT / "scripts" / "run_local_test_suite.py"


def test_runner_uses_stdlib_only_imports() -> None:
    tree = ast.parse(RUNNER_SCRIPT.read_text(encoding="utf-8"))
    stdlib = set(sys.stdlib_module_names)
    imported_roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported_roots.add(node.module.split(".")[0])

    non_stdlib = sorted(m for m in imported_roots if m not in stdlib)
    assert non_stdlib == [], f"Expected stdlib-only imports, found: {non_stdlib}"


def test_build_zero_gcp_env_strips_cloud_paid_and_optional_pythonpath() -> None:
    secret_val = "sk-super-secret-value-do-not-leak-999"
    base = {
        "PATH": "/usr/bin",
        "HOME": "/tmp/home",
        "PYTHONPATH": "search-silo",
        "GCP_PROJECT": "evil-gcp-proj",
        "GOOGLE_APPLICATION_CREDENTIALS": "/tmp/creds.json",
        "GOOGLE_CLOUD_CUSTOM_FLAG": "1",
        "CLOUDSDK_ACTIVE_CONFIG_NAME": "prod",
        "VERTEX_ENDPOINT_ID": "12345",
        "OPENAI_API_KEY": secret_val,
        "GEMINI_API_KEY": secret_val,
        "LANGFUSE_SECRET_KEY": secret_val,
        "SERPER_API_KEY": secret_val,
        "DATABASE_URL": "postgresql://prod/db",
    }

    env_keep_pp, stripped_keep = runner_mod.build_zero_gcp_env(base, unset_pythonpath=False)
    assert env_keep_pp["PYTHONPATH"] == "search-silo"
    assert env_keep_pp["SEO_LOCAL_OFFLINE"] == "1"
    assert env_keep_pp["WATERFALL_LOCAL_MODE"] == "1"
    for blocked in (
        "GCP_PROJECT",
        "GOOGLE_APPLICATION_CREDENTIALS",
        "GOOGLE_CLOUD_CUSTOM_FLAG",
        "CLOUDSDK_ACTIVE_CONFIG_NAME",
        "VERTEX_ENDPOINT_ID",
        "OPENAI_API_KEY",
        "GEMINI_API_KEY",
        "LANGFUSE_SECRET_KEY",
        "SERPER_API_KEY",
        "DATABASE_URL",
    ):
        assert blocked not in env_keep_pp
        assert blocked in stripped_keep
    assert "PYTHONPATH" not in stripped_keep
    assert all(secret_val not in item for item in stripped_keep)

    env_no_pp, stripped_no_pp = runner_mod.build_zero_gcp_env(base, unset_pythonpath=True)
    assert "PYTHONPATH" not in env_no_pp
    assert "PYTHONPATH" in stripped_no_pp


@pytest.mark.parametrize("profile", ["fast", "full"])
def test_dry_run_json_cli_does_not_execute_and_strips_secrets_safely(profile: str) -> None:
    secret_sentinel = "SECRET_SENTINEL_NEVER_PRINT_42"
    env = dict(os.environ)
    env["GCP_PROJECT"] = "demo-gcp-project"
    env["OPENAI_API_KEY"] = secret_sentinel
    env["PYTHONPATH"] = "search-silo"

    proc = subprocess.run(
        [sys.executable, str(RUNNER_SCRIPT), "--profile", profile, "--dry-run", "--json"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert secret_sentinel not in proc.stdout
    assert secret_sentinel not in proc.stderr

    payload = json.loads(proc.stdout)
    assert payload["tool"] == "run_local_test_suite"
    assert payload["profile"] == profile
    assert payload["dry_run"] is True
    assert payload["ok"] is True
    assert payload["status"] == "dry_run"
    assert payload["zero_gcp"] is True
    assert payload["zero_network"] is True
    assert payload["zero_paid_apis"] is True
    assert "GCP_PROJECT" in payload["stripped_env_vars"]
    assert "OPENAI_API_KEY" in payload["stripped_env_vars"]

    step_ids = [s["id"] for s in payload["steps"]]
    assert "local_doctor" in step_ids
    assert "web_uis_zero_innerhtml" in step_ids
    assert "repo_master_ast_gates" in step_ids
    assert "waterfall_contracts_validate" in step_ids
    assert "waterfall_contracts_tests" in step_ids
    assert "waterfall_studio_loopback_e2e" in step_ids
    assert "local_doctor_tests" in step_ids
    assert "offline_product_clis_and_e2e" in step_ids
    assert "evidence_interview_and_l4_904" in step_ids
    ast_gate_step = next(s for s in payload["steps"] if s["id"] == "repo_master_ast_gates")
    for gate_file in (
        "tests/test_src_zero_unguarded_urlparse_gate.py",
        "tests/test_zero_deprecation_antipatterns_gate.py",
        "tests/test_local_scripts_zero_utcnow_gate.py",
        "tests/test_waterfall_local_strict_json_gate.py",
        "tests/test_all_55_api_routes_fuzz_coverage_gate.py",
    ):
        assert gate_file in ast_gate_step["command"]
    cli_e2e_step = next(s for s in payload["steps"] if s["id"] == "offline_product_clis_and_e2e")
    for cli_test_file in (
        "tests/test_local_export_bundle.py",
        "tests/test_local_site_audit_cli.py",
        "tests/test_local_article_gate_cli.py",
        "tests/test_local_offline_full_pipeline_e2e.py",
    ):
        assert cli_test_file in cli_e2e_step["command"]
    ev_step = next(s for s in payload["steps"] if s["id"] == "evidence_interview_and_l4_904")
    for ev_test_file in (
        "waterfall-content-os/waterfall-content-os/tests/test_evidence_interview_engine.py",
        "waterfall-content-os/waterfall-content-os/tests/test_local_state_store_evidence_vault.py",
        "waterfall-content-os/waterfall-content-os/tests/test_local_generate_article_with_evidence.py",
        "waterfall-content-os/waterfall-content-os/tests/test_site_evidence_crawler.py",
        "waterfall-content-os/waterfall-content-os/tests/test_l4_904_evidence_gate.py",
        "waterfall-content-os/waterfall-content-os/tests/test_local_evidence_interview_api.py",
        "tests/test_evidence_to_publishable_article_e2e.py",
    ):
        assert ev_test_file in ev_step["command"]
    studio_step = next(s for s in payload["steps"] if s["id"] == "waterfall_studio_loopback_e2e")
    for studio_test_file in (
        "waterfall-content-os/waterfall-content-os/tests/test_local_studio_live_loopback_e2e.py",
        "waterfall-content-os/waterfall-content-os/tests/test_local_studio_handoff_panel.py",
        "waterfall-content-os/waterfall-content-os/tests/test_local_waterfall_handoff_api.py",
        "waterfall-content-os/waterfall-content-os/tests/test_cloudrun_handoff_api.py",
    ):
        assert studio_test_file in studio_step["command"]
    assert all(s["status"] == "planned" and s["exit_code"] is None for s in payload["steps"])

    if profile == "full":
        assert payload["total_steps"] == 13
        assert "local_bridge_e2e" in step_ids
        assert "local_stack_launcher" in step_ids
        assert "search_silo_full" in step_ids
        assert "root_core_and_security" in step_ids
        assert "PYTHONPATH" in payload["stripped_env_vars"]
        silo_step = next(s for s in payload["steps"] if s["id"] == "search_silo_full")
        assert silo_step["unset_pythonpath"] is True
        bridge_step = next(s for s in payload["steps"] if s["id"] == "local_bridge_e2e")
        assert "tests/test_local_bridge_handoff_e2e.py" in bridge_step["command"]
        root_step = next(s for s in payload["steps"] if s["id"] == "root_core_and_security")
        assert "tests/test_prepare_shards_urlsplit.py" in root_step["command"]
        assert "tests/test_validate_cloud_search_silo.py" in root_step["command"]
    else:
        assert payload["total_steps"] == 9
        assert "search_silo_full" not in step_ids


def test_run_suite_full_mocked_passes_and_unsets_pythonpath_for_search_silo() -> None:
    observed: list[dict[str, Any]] = []

    def fake_runner(
        command: Sequence[str],
        cwd: Path,
        env: Mapping[str, str],
        timeout: float,
    ) -> subprocess.CompletedProcess[str]:
        observed.append({"command": list(command), "cwd": cwd, "env": dict(env), "timeout": timeout})
        return subprocess.CompletedProcess(command, 0, stdout="5 passed in 0.12s\n", stderr="")

    base_env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": "search-silo",
        "GCP_PROJECT": "forbidden-gcp",
        "ANTHROPIC_API_KEY": "forbidden-key",
    }
    report = runner_mod.run_suite(
        profile="full",
        base_env=base_env,
        runner=fake_runner,
    )
    assert report["ok"] is True
    assert report["status"] == "ok"
    assert report["zero_gcp"] is True
    assert report["failed_steps"] == 0
    assert report["skipped_steps"] == 0
    assert report["passed_steps"] == report["total_steps"] == len(observed)

    for call, step_report in zip(observed, report["steps"]):
        assert "GCP_PROJECT" not in call["env"]
        assert "ANTHROPIC_API_KEY" not in call["env"]
        assert call["env"]["SEO_LOCAL_OFFLINE"] == "1"
        if step_report["id"] == "search_silo_full":
            assert "PYTHONPATH" not in call["env"]
        else:
            assert call["env"].get("PYTHONPATH") == "search-silo"

    # Strict RFC-8259 JSON serialization check
    encoded = json.dumps(report, allow_nan=False)
    assert json.loads(encoded)["ok"] is True

    human = runner_mod.format_human_report(report)
    assert "[PASS]" in human
    assert "zero_gcp=True" in human


def test_run_suite_failure_returns_nonzero_and_fail_fast_skips_remaining(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0

    def failing_runner(
        command: Sequence[str],
        cwd: Path,
        env: Mapping[str, str],
        timeout: float,
    ) -> subprocess.CompletedProcess[str]:
        nonlocal calls
        calls += 1
        if calls == 2:
            return subprocess.CompletedProcess(command, 1, stdout="", stderr="1 failed in 0.05s\n")
        return subprocess.CompletedProcess(command, 0, stdout="ok\n", stderr="")

    report_all = runner_mod.run_suite(profile="fast", fail_fast=False, runner=failing_runner)
    assert report_all["ok"] is False
    assert report_all["status"] == "failed"
    assert report_all["failed_steps"] == 1
    assert report_all["skipped_steps"] == 0
    assert report_all["passed_steps"] == report_all["total_steps"] - 1

    calls = 0
    report_ff = runner_mod.run_suite(profile="fast", fail_fast=True, runner=failing_runner)
    assert report_ff["ok"] is False
    assert report_ff["failed_steps"] == 1
    assert report_ff["passed_steps"] == 1
    assert report_ff["skipped_steps"] == report_ff["total_steps"] - 2
    assert calls == 2

    # Verify CLI main() exits 1 on failure
    monkeypatch.setattr(runner_mod, "_default_subprocess_runner", failing_runner)
    calls = 0
    assert runner_mod.main(["--profile", "fast", "--fail-fast", "--json"]) == 1


def test_run_suite_handles_timeout_and_oserror_cleanly() -> None:
    def timeout_runner(
        command: Sequence[str],
        cwd: Path,
        env: Mapping[str, str],
        timeout: float,
    ) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(cmd=list(command), timeout=timeout)

    t_report = runner_mod.run_suite(
        profile="fast",
        only_steps=["local_doctor"],
        timeout_seconds=1.5,
        runner=timeout_runner,
    )
    assert t_report["ok"] is False
    assert t_report["failed_steps"] == 1
    assert t_report["steps"][0]["status"] == "timeout"
    assert t_report["steps"][0]["exit_code"] == 124

    def oserror_runner(
        command: Sequence[str],
        cwd: Path,
        env: Mapping[str, str],
        timeout: float,
    ) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError("no such binary")

    o_report = runner_mod.run_suite(
        profile="fast",
        only_steps=["local_doctor"],
        runner=oserror_runner,
    )
    assert o_report["ok"] is False
    assert o_report["steps"][0]["status"] == "failed"
    assert o_report["steps"][0]["exit_code"] == 1
    assert "OS error" in o_report["steps"][0]["summary"]


def test_unknown_step_returns_exit_code_2() -> None:
    assert runner_mod.main(["--profile", "fast", "--step", "does_not_exist"]) == 2


def test_real_cli_fast_local_doctor_step_smoke() -> None:
    proc = subprocess.run(
        [sys.executable, str(RUNNER_SCRIPT), "--profile", "fast", "--step", "local_doctor", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert payload["zero_gcp"] is True
    assert payload["passed_steps"] == 1
    assert payload["steps"][0]["id"] == "local_doctor"
    assert payload["steps"][0]["exit_code"] == 0
