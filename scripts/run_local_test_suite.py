#!/usr/bin/env python3
"""Zero-GCP One-Command Local Test Suite Runner (`run_local_test_suite.py`, TASK-216).

Orchestrates offline, zero-GCP, zero-paid-API verification across all 4 local apps:
  1. Root SEO/GEO API & CLI (`scripts/local_doctor.py`, root hardening/security suites)
  2. All 3 Local Web UIs (`tests/test_all_local_web_uis_zero_innerhtml_gate.py`)
  3. Waterfall Contracts (`validate_contracts.py` + `unittest discover -s tests`)
  4. Waterfall Content OS v2 (`test_local_studio_live_loopback_e2e.py`)
  5. Search Silo Studio (`search-silo/tests/` with `PYTHONPATH` explicitly unset)

Profiles:
  --profile fast   Quick cross-app health, UI XSS gate, contracts, loopback E2E & doctor (~15-30s)
  --profile full   Adds cross-app bridge E2E, stack launcher, full Search Silo suite, and core root suites

Safety guarantees:
  - Standard library only (Python 3.10+).
  - Automatically strips GCP, cloud, remote DB, and paid third-party API env vars before
    spawning every subprocess (never prints or logs secret values — names only).
  - Unsets `PYTHONPATH` for Search Silo bare-pytest verification.
  - Emits strict RFC-8259 JSON (`allow_nan=False`) under `--json`.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any, Callable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STEP_TIMEOUT_SECONDS = 600.0
MAX_SUMMARY_CHARS = 320

# Cloud, GCP, remote DB, and paid third-party API environment variables stripped from
# every child subprocess to guarantee strictly local, zero-GCP, zero-spend execution.
BLOCKED_CLOUD_AND_PAID_ENV_VARS: tuple[str, ...] = (
    "GCP_PROJECT",
    "GOOGLE_CLOUD_PROJECT",
    "GOOGLE_CLOUD_QUOTA_PROJECT",
    "PROJECT_ID",
    "VERTEX_PROJECT",
    "VERTEX_LOCATION",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "GCP_ACCESS_TOKEN",
    "CLOUDSDK_CORE_PROJECT",
    "CLOUDSDK_AUTH_ACCESS_TOKEN",
    "CLOUDSDK_AUTH_ACCESS_TOKEN_FILE",
    "K_SERVICE",
    "K_REVISION",
    "CLOUD_RUN_JOB",
    "DATABASE_URL",
    "WATERFALL_GCS_BUCKET",
    "WATERFALL_REQUIRE_DURABLE_LEDGER",
    "WATERFALL_REQUIRE_LEDGER_APPROVAL",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_HOST",
    "LANGFUSE_BASE_URL",
    "SEO_LANGFUSE_PUBLIC_KEY",
    "SEO_LANGFUSE_SECRET_KEY",
    "SEO_LANGFUSE_HOST",
    "SEO_LANGFUSE_BASE_URL",
    "LANGFLOW_URL",
    "DEFAULT_LANGFLOW_FLOW_ID",
    "STATELESS_LLM_PROXY_API_KEY",
    "STATELESS_LLM_PROXY_URL",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "PERPLEXITY_API_KEY",
    "SERPER_API_KEY",
    "SERPAPI_KEY",
    "BRAVE_SEARCH_API_KEY",
    "GOOGLE_API_KEY",
    "DATAFORSEO_LOGIN",
    "DATAFORSEO_PASSWORD",
    "OPEN_PAGERANK_API_KEY",
    "BING_WEBMASTER_API_KEY",
    "GOOGLE_ADS_DEVELOPER_TOKEN",
    "GOOGLE_ADS_CUSTOMER_ID",
    "GOOGLE_ADS_LOGIN_CUSTOMER_ID",
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "BING_CLIENT_ID",
    "BING_CLIENT_SECRET",
    "OAUTH_BROKER_URL",
    "OAUTH_BROKER_BASE_URL",
    "GCS_BRIEF_BUCKET",
    "GCS_BRIEF_UPLOAD",
)

_BLOCKED_EXACT_UPPER: frozenset[str] = frozenset(k.upper() for k in BLOCKED_CLOUD_AND_PAID_ENV_VARS)
_BLOCKED_PREFIXES_UPPER: tuple[str, ...] = (
    "GOOGLE_CLOUD_",
    "CLOUDSDK_",
    "VERTEX_",
)


@dataclass(frozen=True)
class SuiteStep:
    """Declarative definition of a single local verification step."""

    step_id: str
    app: str
    description: str
    command: tuple[str, ...]
    cwd: Path
    unset_pythonpath: bool = False
    profiles: tuple[str, ...] = ("fast", "full")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _is_blocked_cloud_or_paid_env(key: str) -> bool:
    upper = key.upper()
    if upper in _BLOCKED_EXACT_UPPER:
        return True
    return any(upper.startswith(prefix) for prefix in _BLOCKED_PREFIXES_UPPER)


def build_zero_gcp_env(
    base_env: Mapping[str, str] | None = None,
    *,
    unset_pythonpath: bool = False,
) -> tuple[dict[str, str], list[str]]:
    """Build a sanitized child environment with zero GCP / paid-API variables.

    Returns `(env, stripped_var_names)` where `stripped_var_names` contains variable
    names only (never values).
    """
    source = os.environ if base_env is None else base_env
    sanitized: dict[str, str] = {}
    stripped: list[str] = []

    for key, value in source.items():
        if _is_blocked_cloud_or_paid_env(key):
            stripped.append(key)
            continue
        if unset_pythonpath and key.upper() == "PYTHONPATH":
            stripped.append(key)
            continue
        sanitized[key] = value

    sanitized["SEO_LOCAL_OFFLINE"] = "1"
    sanitized["WATERFALL_LOCAL_MODE"] = "1"
    sanitized["NO_PROXY"] = "127.0.0.1,localhost"
    sanitized["PYTHONIOENCODING"] = "utf-8"

    return sanitized, sorted(set(stripped))


def build_steps(
    profile: str,
    *,
    repo_root: Path = REPO_ROOT,
    python_exe: str | None = None,
) -> list[SuiteStep]:
    """Return the ordered list of verification steps for the requested profile."""
    if profile not in ("fast", "full"):
        raise ValueError(f"Unsupported profile {profile!r}; expected 'fast' or 'full'.")

    py = python_exe or sys.executable
    contracts_dir = repo_root / "waterfall-contracts"

    all_steps: list[SuiteStep] = [
        SuiteStep(
            step_id="local_doctor",
            app="root",
            description="Zero-GCP local workstation diagnostics CLI",
            command=(py, "scripts/local_doctor.py", "--json"),
            cwd=repo_root,
            profiles=("fast", "full"),
        ),
        SuiteStep(
            step_id="web_uis_zero_innerhtml",
            app="all-uis",
            description="Zero-innerHTML XSS & JS syntax gate across all 3 local web UIs",
            command=(py, "-m", "pytest", "tests/test_all_local_web_uis_zero_innerhtml_gate.py", "-q"),
            cwd=repo_root,
            profiles=("fast", "full"),
        ),
        SuiteStep(
            step_id="repo_master_ast_gates",
            app="cross-app",
            description="Repo-wide AST & coverage gates (zero unguarded urlparse, zero utcnow/422, local & waterfall scripts, 55/55 API fuzz coverage)",
            command=(
                py,
                "-m",
                "pytest",
                "tests/test_src_zero_unguarded_urlparse_gate.py",
                "tests/test_zero_deprecation_antipatterns_gate.py",
                "tests/test_local_scripts_zero_utcnow_gate.py",
                "tests/test_waterfall_local_strict_json_gate.py",
                "tests/test_all_55_api_routes_fuzz_coverage_gate.py",
                "-q",
            ),
            cwd=repo_root,
            profiles=("fast", "full"),
        ),
        SuiteStep(
            step_id="waterfall_contracts_validate",
            app="waterfall-contracts",
            description="Validate waterfall column contracts against v4.8 audit spec",
            command=(
                py,
                "scripts/validate_contracts.py",
                "--spec",
                "../full_enterprise_waterfall_v4_8_audit_clean.json",
                "--contracts",
                "contracts",
                "--brief",
                "spec/BRIEF_FIELDS.md",
                "--json",
            ),
            cwd=contracts_dir,
            profiles=("fast", "full"),
        ),
        SuiteStep(
            step_id="waterfall_contracts_tests",
            app="waterfall-contracts",
            description="Waterfall Contracts full unittest suite",
            command=(py, "-m", "unittest", "discover", "-s", "tests"),
            cwd=contracts_dir,
            profiles=("fast", "full"),
        ),
        SuiteStep(
            step_id="waterfall_studio_loopback_e2e",
            app="waterfall-content-os",
            description="Waterfall Studio live loopback E2E, HANDOFF APIs & UI panel suites",
            command=(
                py,
                "-m",
                "pytest",
                "waterfall-content-os/waterfall-content-os/tests/test_local_studio_live_loopback_e2e.py",
                "waterfall-content-os/waterfall-content-os/tests/test_local_studio_handoff_panel.py",
                "waterfall-content-os/waterfall-content-os/tests/test_local_waterfall_handoff_api.py",
                "waterfall-content-os/waterfall-content-os/tests/test_cloudrun_handoff_api.py",
                "-q",
            ),
            cwd=repo_root,
            profiles=("fast", "full"),
        ),
        SuiteStep(
            step_id="local_doctor_tests",
            app="root",
            description="Local Doctor CLI unit tests",
            command=(py, "-m", "pytest", "tests/test_local_doctor.py", "-q"),
            cwd=repo_root,
            profiles=("fast", "full"),
        ),
        SuiteStep(
            step_id="offline_product_clis_and_e2e",
            app="cross-app",
            description="Offline local product CLIs (export bundle, site audit, article gate) & 4-stage E2E pipeline",
            command=(
                py,
                "-m",
                "pytest",
                "tests/test_local_export_bundle.py",
                "tests/test_local_site_audit_cli.py",
                "tests/test_local_article_gate_cli.py",
                "tests/test_local_offline_full_pipeline_e2e.py",
                "tests/test_local_offline_pipeline_handoff_file.py",
                "-q",
            ),
            cwd=repo_root,
            profiles=("fast", "full"),
        ),
        SuiteStep(
            step_id="evidence_interview_and_l4_904",
            app="waterfall-content-os",
            description="Per-site evidence discovery, interview Q&A vault, L4-904 gate, Search Silo handoff reader & two-business E2E suites",
            command=(
                py,
                "-m",
                "pytest",
                "waterfall-content-os/waterfall-content-os/tests/test_evidence_interview_engine.py",
                "waterfall-content-os/waterfall-content-os/tests/test_local_state_store_evidence_vault.py",
                "waterfall-content-os/waterfall-content-os/tests/test_local_generate_article_with_evidence.py",
                "waterfall-content-os/waterfall-content-os/tests/test_site_evidence_crawler.py",
                "waterfall-content-os/waterfall-content-os/tests/test_l4_904_evidence_gate.py",
                "waterfall-content-os/waterfall-content-os/tests/test_local_evidence_interview_api.py",
                "waterfall-content-os/waterfall-content-os/tests/test_search_silo_pages.py",
                "tests/test_evidence_to_publishable_article_e2e.py",
                "-q",
            ),
            cwd=repo_root,
            profiles=("fast", "full"),
        ),
        SuiteStep(
            step_id="local_bridge_e2e",
            app="cross-app",
            description="3-app cross-app local bridge E2E & Search Silo handoff bridge suites",
            command=(
                py,
                "-m",
                "pytest",
                "tests/test_local_bridge_e2e.py",
                "tests/test_local_bridge_handoff_e2e.py",
                "waterfall-content-os/waterfall-content-os/tests/test_local_search_silo_bridge_handoff.py",
                "search-silo/tests/test_handoff_export.py",
                "-q",
            ),
            cwd=repo_root,
            profiles=("full",),
        ),
        SuiteStep(
            step_id="local_stack_launcher",
            app="cross-app",
            description="Unified local stack launcher & preload tests",
            command=(py, "-m", "pytest", "tests/test_local_stack_launcher.py", "-q"),
            cwd=repo_root,
            profiles=("full",),
        ),
        SuiteStep(
            step_id="search_silo_full",
            app="search-silo",
            description="Full Search Silo bare-pytest suite (PYTHONPATH unset)",
            command=(py, "-m", "pytest", "search-silo/tests/", "-q"),
            cwd=repo_root,
            unset_pythonpath=True,
            profiles=("full",),
        ),
        SuiteStep(
            step_id="root_core_and_security",
            app="root",
            description="Root API engine hardening, 500 error sanitization & CLI validation suites",
            command=(
                py,
                "-m",
                "pytest",
                "tests/test_api_engines_malformed_url_hardening.py",
                "tests/test_api_engines_malformed_input_wave2.py",
                "tests/test_api_main_parity_and_error_sanitization.py",
                "tests/test_api_routes_error_sanitization_wave2.py",
                "tests/test_api_routes_error_sanitization_wave3.py",
                "tests/test_api_routes_error_sanitization_wave4.py",
                "tests/test_api_routes_error_sanitization_wave5.py",
                "tests/test_api_routes_error_sanitization_wave6.py",
                "tests/test_api_routes_error_sanitization_wave7.py",
                "tests/test_api_routes_error_sanitization_wave8.py",
                "tests/test_validate_costs_contracts_outputs.py",
                "tests/test_seo_cli_and_cost_contracts_hardening.py",
                "tests/test_prepare_shards_urlsplit.py",
                "tests/test_validate_cloud_search_silo.py",
                "-q",
            ),
            cwd=repo_root,
            profiles=("full",),
        ),
    ]

    return [step for step in all_steps if profile in step.profiles]


def _extract_concise_summary(stdout: str, stderr: str) -> str:
    """Return a concise single-line summary from subprocess output."""
    combined = (stdout or "").strip()
    if combined.startswith("{") and combined.endswith("}"):
        try:
            payload = json.loads(combined)
            if isinstance(payload, dict):
                if "tool" in payload and "status" in payload:
                    return f"{payload['tool']}: status={payload['status']} ok={payload.get('ok')}"
                if "summary" in payload and isinstance(payload["summary"], dict):
                    s = payload["summary"]
                    return f"contracts: passed={s.get('passed')} failed={s.get('failed')}"
        except (ValueError, TypeError):
            pass

    lines = [line.strip() for line in (stdout or "").splitlines() if line.strip()]
    err_lines = [line.strip() for line in (stderr or "").splitlines() if line.strip()]
    candidate = lines[-1] if lines else (err_lines[-1] if err_lines else "")
    if len(candidate) > MAX_SUMMARY_CHARS:
        return candidate[: MAX_SUMMARY_CHARS - 3] + "..."
    return candidate


def _default_subprocess_runner(
    command: Sequence[str],
    cwd: Path,
    env: Mapping[str, str],
    timeout: float,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(command),
        cwd=str(cwd),
        env=dict(env),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )


def run_suite(
    *,
    profile: str = "fast",
    dry_run: bool = False,
    fail_fast: bool = False,
    only_steps: Sequence[str] | None = None,
    timeout_seconds: float = DEFAULT_STEP_TIMEOUT_SECONDS,
    repo_root: Path = REPO_ROOT,
    python_exe: str | None = None,
    base_env: Mapping[str, str] | None = None,
    runner: Callable[
        [Sequence[str], Path, Mapping[str, str], float],
        subprocess.CompletedProcess[str],
    ]
    | None = None,
) -> dict[str, Any]:
    """Execute (or plan in dry-run mode) the local verification suite and return a report."""
    started = time.perf_counter()
    active_runner = _default_subprocess_runner if runner is None else runner
    steps = build_steps(profile, repo_root=repo_root, python_exe=python_exe)

    if only_steps:
        requested = list(only_steps)
        valid_ids = {s.step_id for s in steps}
        unknown = [sid for sid in requested if sid not in valid_ids]
        if unknown:
            raise ValueError(
                f"Unknown step id(s) for profile {profile!r}: {', '.join(unknown)}. "
                f"Available: {', '.join(s.step_id for s in steps)}"
            )
        requested_set = set(requested)
        steps = [s for s in steps if s.step_id in requested_set]

    _, global_stripped = build_zero_gcp_env(base_env, unset_pythonpath=False)
    all_stripped: set[str] = set(global_stripped)

    step_results: list[dict[str, Any]] = []
    passed_steps = 0
    failed_steps = 0
    skipped_steps = 0
    aborted_by_fail_fast = False

    for step in steps:
        step_env, step_stripped = build_zero_gcp_env(
            base_env,
            unset_pythonpath=step.unset_pythonpath,
        )
        all_stripped.update(step_stripped)

        if dry_run:
            step_results.append(
                {
                    "id": step.step_id,
                    "app": step.app,
                    "description": step.description,
                    "command": list(step.command),
                    "cwd": str(step.cwd),
                    "unset_pythonpath": step.unset_pythonpath,
                    "status": "planned",
                    "ok": True,
                    "exit_code": None,
                    "elapsed_ms": 0.0,
                    "summary": "dry-run (not executed)",
                }
            )
            continue

        if aborted_by_fail_fast:
            skipped_steps += 1
            step_results.append(
                {
                    "id": step.step_id,
                    "app": step.app,
                    "description": step.description,
                    "command": list(step.command),
                    "cwd": str(step.cwd),
                    "unset_pythonpath": step.unset_pythonpath,
                    "status": "skipped",
                    "ok": False,
                    "exit_code": None,
                    "elapsed_ms": 0.0,
                    "summary": "skipped due to --fail-fast",
                }
            )
            continue

        step_start = time.perf_counter()
        try:
            proc = active_runner(step.command, step.cwd, step_env, timeout_seconds)
            elapsed_ms = round((time.perf_counter() - step_start) * 1000.0, 2)
            step_ok = proc.returncode == 0
            status = "passed" if step_ok else "failed"
            exit_code: int | None = int(proc.returncode)
            summary = _extract_concise_summary(proc.stdout, proc.stderr)
        except subprocess.TimeoutExpired:
            elapsed_ms = round((time.perf_counter() - step_start) * 1000.0, 2)
            step_ok = False
            status = "timeout"
            exit_code = 124
            summary = f"timed out after {timeout_seconds:.1f}s"
        except OSError as exc:
            elapsed_ms = round((time.perf_counter() - step_start) * 1000.0, 2)
            step_ok = False
            status = "failed"
            exit_code = 1
            summary = f"OS error launching step: {exc}"

        if step_ok:
            passed_steps += 1
        else:
            failed_steps += 1
            if fail_fast:
                aborted_by_fail_fast = True

        step_results.append(
            {
                "id": step.step_id,
                "app": step.app,
                "description": step.description,
                "command": list(step.command),
                "cwd": str(step.cwd),
                "unset_pythonpath": step.unset_pythonpath,
                "status": status,
                "ok": step_ok,
                "exit_code": exit_code,
                "elapsed_ms": elapsed_ms,
                "summary": summary,
            }
        )

    total_elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    overall_ok = True if dry_run else (failed_steps == 0 and skipped_steps == 0)
    overall_status = "dry_run" if dry_run else ("ok" if overall_ok else "failed")

    return {
        "tool": "run_local_test_suite",
        "profile": profile,
        "dry_run": dry_run,
        "ok": overall_ok,
        "status": overall_status,
        "zero_gcp": True,
        "zero_network": True,
        "zero_paid_apis": True,
        "timestamp_utc": _utc_now_iso(),
        "python_executable": python_exe or sys.executable,
        "repo_root": str(repo_root),
        "stripped_env_vars": sorted(all_stripped),
        "total_steps": len(step_results),
        "passed_steps": passed_steps,
        "failed_steps": failed_steps,
        "skipped_steps": skipped_steps,
        "elapsed_ms": total_elapsed_ms,
        "steps": step_results,
    }


def format_human_report(report: Mapping[str, Any]) -> str:
    """Format a suite report as a clean operator-friendly text table."""
    lines: list[str] = [
        f"Local Test Suite Runner — profile={report['profile']} status={report['status']} "
        f"zero_gcp={report['zero_gcp']} elapsed_ms={report['elapsed_ms']}",
    ]
    stripped = report.get("stripped_env_vars") or []
    if stripped:
        lines.append(f"Stripped cloud/paid/path env var names: {', '.join(stripped)}")

    for item in report.get("steps", []):
        tag = {
            "passed": "PASS",
            "failed": "FAIL",
            "timeout": "TIME",
            "planned": "PLAN",
            "skipped": "SKIP",
        }.get(str(item.get("status")), "INFO")
        code = "-" if item.get("exit_code") is None else str(item.get("exit_code"))
        lines.append(
            f"  [{tag}] {item['id']:<30} ({item['app']:<20}) "
            f"rc={code:<3} {item['elapsed_ms']:>8.1f}ms  {item.get('summary', '')}"
        )

    lines.append(
        f"Summary: total={report['total_steps']} passed={report['passed_steps']} "
        f"failed={report['failed_steps']} skipped={report['skipped_steps']} ok={report['ok']}"
    )
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Zero-GCP one-command local test suite runner across all 4 apps.",
    )
    parser.add_argument(
        "--profile",
        choices=("fast", "full"),
        default="fast",
        help="Verification profile to execute (default: fast).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit strict RFC-8259 JSON report.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List planned commands and exit 0 without executing subprocesses.",
    )
    parser.add_argument(
        "--fail-fast",
        action="store_true",
        help="Stop executing remaining steps after the first failure.",
    )
    parser.add_argument(
        "--step",
        action="append",
        dest="steps",
        default=None,
        help="Run only the specified step id(s) (may be repeated).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_STEP_TIMEOUT_SECONDS,
        help=f"Per-step timeout in seconds (default: {int(DEFAULT_STEP_TIMEOUT_SECONDS)}).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error("--timeout must be a positive number.")

    try:
        report = run_suite(
            profile=args.profile,
            dry_run=args.dry_run,
            fail_fast=args.fail_fast,
            only_steps=args.steps,
            timeout_seconds=args.timeout,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json_output:
        print(json.dumps(report, indent=2, allow_nan=False))
    else:
        print(format_human_report(report))

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
