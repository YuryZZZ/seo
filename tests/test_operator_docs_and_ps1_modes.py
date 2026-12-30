"""Offline verification for unified local operator docs & Start-LocalSEOStack.ps1 modes (TASK-208).

Verifies:
1. `scripts/Start-LocalSEOStack.ps1` parses cleanly with 0 PowerShell AST errors.
2. `scripts/Start-LocalSEOStack.ps1` declares `Doctor`, `Check`, `Bridge`, `Serve`, `Status`
   modes, delegates `-Mode Doctor` to `scripts/local_doctor.py`, and preserves `-BridgeCheck` / `-Json`.
3. Running `pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Doctor -Json`
   exits 0 and emits valid zero-GCP `local_doctor` JSON covering ports 8080/8081/8082.
4. `README.md`, `waterfall-content-os/waterfall-content-os/docs/LOCAL_PC_QUICKSTART.md`,
   and `search-silo/README.md` document the unified zero-GCP local PC operator runbooks
   (`Start-LocalSEOStack.ps1` modes `Doctor`/`Check`/`Bridge`/`Serve`/`Status`,
   `local_doctor.py`, `run_local_stack.py`, `local_bridge_e2e.py`, `/v2/site-discovery`,
   and `/v2/local-graphs`), contain zero machine-specific `file:///` links, and have no
   broken relative markdown links.

Zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
PS1_PATH = REPO_ROOT / "scripts" / "Start-LocalSEOStack.ps1"
DOCTOR_SCRIPT_PATH = REPO_ROOT / "scripts" / "local_doctor.py"
TEST_SUITE_SCRIPT_PATH = REPO_ROOT / "scripts" / "run_local_test_suite.py"
BUNDLE_SCRIPT_PATH = REPO_ROOT / "scripts" / "local_export_bundle.py"
README_PATH = REPO_ROOT / "README.md"
QUICKSTART_PATH = REPO_ROOT / "waterfall-content-os" / "waterfall-content-os" / "docs" / "LOCAL_PC_QUICKSTART.md"

OPERATOR_DOCS: tuple[Path, ...] = (
    REPO_ROOT / "README.md",
    REPO_ROOT / "waterfall-content-os" / "waterfall-content-os" / "docs" / "LOCAL_PC_QUICKSTART.md",
    REPO_ROOT / "search-silo" / "README.md",
)

REQUIRED_DOC_TOKENS: tuple[str, ...] = (
    "Start-LocalSEOStack.ps1",
    "Doctor",
    "Check",
    "Bridge",
    "Serve",
    "Status",
    "local_doctor.py",
    "run_local_stack.py",
    "local_bridge_e2e.py",
    "/v2/site-discovery",
    "/v2/local-graphs",
)

_MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


def _pwsh_executable() -> str:
    exe = shutil.which("pwsh") or shutil.which("powershell")
    if not exe:
        pytest.skip("PowerShell (pwsh/powershell) executable not available on PATH")
    return exe


def test_start_local_seo_stack_ps1_ast_has_zero_parse_errors() -> None:
    assert PS1_PATH.is_file(), f"Missing {PS1_PATH}"
    assert DOCTOR_SCRIPT_PATH.is_file(), f"Missing {DOCTOR_SCRIPT_PATH}"

    pwsh = _pwsh_executable()
    ps_cmd = (
        "$errors = $null; "
        "$tokens = $null; "
        f"[void][System.Management.Automation.Language.Parser]::ParseFile('{PS1_PATH}', [ref]$tokens, [ref]$errors); "
        "$out = @{ error_count = $errors.Count; errors = @($errors | ForEach-Object { $_.Message }) }; "
        "$out | ConvertTo-Json -Compress"
    )
    proc = subprocess.run(
        [pwsh, "-NoProfile", "-Command", ps_cmd],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, f"AST parse command failed:\n{proc.stdout}\n{proc.stderr}"
    parsed = json.loads(proc.stdout.strip())
    assert parsed["error_count"] == 0, f"PowerShell AST errors: {parsed['errors']}"


def test_start_local_seo_stack_ps1_declares_all_modes_and_doctor_delegation() -> None:
    content = PS1_PATH.read_text(encoding="utf-8")
    validate_match = re.search(r"\[ValidateSet\(([^)]+)\)\]", content)
    assert validate_match is not None, "Missing [ValidateSet(...)] for -Mode"

    declared_modes = set(re.findall(r"'([^']+)'", validate_match.group(1)))
    assert declared_modes == {"Doctor", "Check", "Bridge", "Serve", "Status", "TestFast", "TestFull", "Bundle"}
    assert "[switch]$BridgeCheck" in content
    assert "[switch]$Json" in content
    assert "[switch]$DryRun" in content
    assert "[string]$OutputDir" in content
    assert "[string]$Brief" in content
    assert "[string]$Article" in content
    assert "[string]$Audit" in content
    assert "[string]$VerifyBundle" in content
    assert "[switch]$IncludeDoctor" in content
    assert "local_doctor.py" in content
    assert "run_local_stack.py" in content
    assert "run_local_test_suite.py" in content
    assert "local_export_bundle.py" in content
    assert "--profile" in content
    assert "--json" in content
    assert "--bridge-check" in content
    assert "--verify" in content
    assert "--include-doctor" in content
    assert TEST_SUITE_SCRIPT_PATH.is_file(), f"Missing {TEST_SUITE_SCRIPT_PATH}"
    assert BUNDLE_SCRIPT_PATH.is_file(), f"Missing {BUNDLE_SCRIPT_PATH}"


def test_start_local_seo_stack_ps1_bundle_mode_packages_and_verifies(tmp_path: Path) -> None:
    pwsh = _pwsh_executable()

    brief_path = tmp_path / "brief.json"
    article_path = tmp_path / "article.md"
    audit_path = tmp_path / "audit.json"
    out_dir = tmp_path / "handoff_bundle"

    brief_path.write_text(json.dumps({"keyword": "uk adjudication", "status": "ok"}), encoding="utf-8")
    article_path.write_text("# UK Adjudication Guide\n\nStructured offline draft.\n", encoding="utf-8")
    audit_path.write_text(json.dumps({"score": 94.5, "passed": True}), encoding="utf-8")

    pack_proc = subprocess.run(
        [
            pwsh,
            "-NoProfile",
            "-File",
            str(PS1_PATH),
            "-Mode",
            "Bundle",
            "-OutputDir",
            str(out_dir),
            "-Brief",
            str(brief_path),
            "-Article",
            str(article_path),
            "-Audit",
            str(audit_path),
            "-IncludeDoctor",
            "-Json",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert pack_proc.returncode == 0, f"Bundle package failed (rc={pack_proc.returncode}):\n{pack_proc.stdout}\n{pack_proc.stderr}"
    pack_payload = json.loads(pack_proc.stdout)
    assert pack_payload["tool"] == "local_export_bundle"
    assert pack_payload["mode"] == "package"
    assert pack_payload["ok"] is True
    assert pack_payload["zero_gcp"] is True
    assert pack_payload["artifact_count"] == 4
    assert (out_dir / "bundle_manifest.json").is_file()
    assert (out_dir / "HANDOFF_SUMMARY.md").is_file()

    verify_proc = subprocess.run(
        [
            pwsh,
            "-NoProfile",
            "-File",
            str(PS1_PATH),
            "-Mode",
            "Bundle",
            "-VerifyBundle",
            str(out_dir),
            "-Json",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert verify_proc.returncode == 0, f"Bundle verify failed (rc={verify_proc.returncode}):\n{verify_proc.stdout}\n{verify_proc.stderr}"
    verify_payload = json.loads(verify_proc.stdout)
    assert verify_payload["tool"] == "local_export_bundle"
    assert verify_payload["mode"] == "verify"
    assert verify_payload["ok"] is True
    assert verify_payload["zero_gcp"] is True
    assert verify_payload["verified_count"] == 4
    assert verify_payload["failed_count"] == 0


def test_docs_document_bundle_mode_and_local_export_bundle() -> None:
    for doc_path in (README_PATH, QUICKSTART_PATH):
        text = doc_path.read_text(encoding="utf-8")
        for token in ("-Mode Bundle", "scripts/local_export_bundle.py", "-VerifyBundle", "-IncludeDoctor"):
            assert token in text, f"{doc_path.relative_to(REPO_ROOT)} missing TASK-256 token: {token}"


@pytest.mark.parametrize(
    ("mode", "expected_profile", "expected_min_steps"),
    [
        ("TestFast", "fast", 7),
        ("TestFull", "full", 11),
    ],
)
def test_start_local_seo_stack_ps1_test_modes_delegate_to_run_local_test_suite(
    mode: str,
    expected_profile: str,
    expected_min_steps: int,
) -> None:
    pwsh = _pwsh_executable()
    proc = subprocess.run(
        [
            pwsh,
            "-NoProfile",
            "-File",
            str(PS1_PATH),
            "-Mode",
            mode,
            "-DryRun",
            "-Json",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert proc.returncode == 0, f"{mode} dry-run failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}"

    payload = json.loads(proc.stdout)
    assert payload["tool"] == "run_local_test_suite"
    assert payload["profile"] == expected_profile
    assert payload["dry_run"] is True
    assert payload["ok"] is True
    assert payload["status"] == "dry_run"
    assert payload["zero_gcp"] is True
    assert payload["total_steps"] >= expected_min_steps
    assert "repo_master_ast_gates" in [s["id"] for s in payload["steps"]]


def test_readme_documents_test_fast_test_full_and_run_local_test_suite() -> None:
    text = README_PATH.read_text(encoding="utf-8")
    for token in (
        "TestFast",
        "TestFull",
        "scripts/run_local_test_suite.py",
        "--profile fast",
        "--profile full",
    ):
        assert token in text, f"README.md missing expected TASK-221 token: {token}"


def test_start_local_seo_stack_ps1_doctor_mode_json_exits_zero() -> None:
    pwsh = _pwsh_executable()
    proc = subprocess.run(
        [
            pwsh,
            "-NoProfile",
            "-File",
            str(PS1_PATH),
            "-Mode",
            "Doctor",
            "-Json",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert proc.returncode == 0, f"Doctor mode failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}"

    payload = json.loads(proc.stdout)
    assert payload["tool"] == "local_doctor"
    assert payload["status"] == "ok"
    assert payload["ok"] is True
    assert payload["zero_gcp"] is True
    assert payload["zero_network"] is True
    assert payload["zero_paid_apis"] is True

    checks = payload["checks"]
    for check_name in (
        "python_runtime",
        "packages",
        "loopback_ports",
        "sqlite_temp",
        "pytest_config",
        "entrypoints",
        "zero_gcp_env",
    ):
        assert check_name in checks, f"Missing doctor check: {check_name}"
        assert checks[check_name]["ok"] is True, f"Doctor check failed: {check_name} -> {checks[check_name]}"

    probed_ports = set(checks["loopback_ports"]["ports"].keys())
    assert {"8080", "8081", "8082"}.issubset(probed_ports)


@pytest.mark.parametrize("doc_path", OPERATOR_DOCS, ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_operator_docs_cover_zero_gcp_runbook_and_have_valid_links(doc_path: Path) -> None:
    assert doc_path.is_file(), f"Missing operator doc: {doc_path}"
    text = doc_path.read_text(encoding="utf-8")

    missing_tokens = [tok for tok in REQUIRED_DOC_TOKENS if tok not in text]
    assert not missing_tokens, f"{doc_path.relative_to(REPO_ROOT)} missing tokens: {missing_tokens}"

    assert not re.search(r"file:///", text, flags=re.IGNORECASE), f"Machine-specific file:/// link in {doc_path}"

    broken_links: list[str] = []
    for raw_target in _MD_LINK_RE.findall(text):
        target = raw_target.strip()
        if not target or target.startswith(("#", "http://", "https://", "mailto:")):
            continue
        rel_part = target.split("#", 1)[0].split("?", 1)[0]
        if not rel_part:
            continue
        resolved = (doc_path.parent / rel_part).resolve()
        if not resolved.exists():
            broken_links.append(f"{target} -> {resolved}")
    assert not broken_links, f"Broken relative markdown links in {doc_path}: {broken_links}"
