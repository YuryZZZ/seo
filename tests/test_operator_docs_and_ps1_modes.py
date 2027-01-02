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
SITE_AUDIT_SCRIPT_PATH = REPO_ROOT / "scripts" / "local_site_audit_cli.py"
ARTICLE_GATE_SCRIPT_PATH = REPO_ROOT / "scripts" / "local_article_gate_cli.py"
INTERVIEW_SCRIPT_PATH = REPO_ROOT / "scripts" / "local_evidence_interview_cli.py"
PIPELINE_SCRIPT_PATH = REPO_ROOT / "scripts" / "local_run_offline_pipeline.py"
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
    assert declared_modes == {
        "Doctor",
        "Check",
        "Bridge",
        "Serve",
        "Status",
        "TestFast",
        "TestFull",
        "Bundle",
        "SiteAudit",
        "ArticleGate",
        "Interview",
        "Pipeline",
        "Handoff",
    }
    assert "[switch]$BridgeCheck" in content
    assert "[switch]$Json" in content
    assert "[switch]$DryRun" in content
    assert "[string]$OutputDir" in content
    assert "[string]$Brief" in content
    assert "[string]$Article" in content
    assert "[string]$Audit" in content
    assert "[string]$VerifyBundle" in content
    assert "[switch]$IncludeDoctor" in content
    assert "[string[]]$HtmlFile" in content
    assert "[string]$Url" in content
    assert "[string]$SiteUrl" in content
    assert "[string]$Keyword" in content
    assert "[string[]]$LocalFiles" in content
    assert "[string]$AnswersFile" in content
    assert "[string]$EvidenceFile" in content
    assert "[string]$HandoffFile" in content
    assert "[string]$HandoffZip" in content
    assert "[string]$HandoffPageId" in content
    assert "[string]$ExportEvidence" in content
    assert "[string]$MinScore" in content
    assert "[string]$OutputJson" in content
    assert "local_doctor.py" in content
    assert "run_local_stack.py" in content
    assert "run_local_test_suite.py" in content
    assert "local_export_bundle.py" in content
    assert "local_site_audit_cli.py" in content
    assert "local_article_gate_cli.py" in content
    assert "local_evidence_interview_cli.py" in content
    assert "local_run_offline_pipeline.py" in content
    assert "--profile" in content
    assert "--json" in content
    assert "--bridge-check" in content
    assert "--verify" in content
    assert "--include-doctor" in content
    assert "--html-file" in content
    assert "--min-score" in content
    assert "--output-json" in content
    assert "--site-url" in content
    assert "--local-files" in content
    assert "--answers-file" in content
    assert "--evidence-file" in content
    assert "--handoff-file" in content
    assert "--handoff-zip" in content
    assert "--handoff-page-id" in content
    assert "--export-evidence" in content
    assert TEST_SUITE_SCRIPT_PATH.is_file(), f"Missing {TEST_SUITE_SCRIPT_PATH}"
    assert BUNDLE_SCRIPT_PATH.is_file(), f"Missing {BUNDLE_SCRIPT_PATH}"
    assert SITE_AUDIT_SCRIPT_PATH.is_file(), f"Missing {SITE_AUDIT_SCRIPT_PATH}"
    assert ARTICLE_GATE_SCRIPT_PATH.is_file(), f"Missing {ARTICLE_GATE_SCRIPT_PATH}"
    assert INTERVIEW_SCRIPT_PATH.is_file(), f"Missing {INTERVIEW_SCRIPT_PATH}"
    assert PIPELINE_SCRIPT_PATH.is_file(), f"Missing {PIPELINE_SCRIPT_PATH}"


def test_start_local_seo_stack_ps1_site_audit_and_article_gate_modes(tmp_path: Path) -> None:
    pwsh = _pwsh_executable()

    # 1. Live -Mode SiteAudit test
    html_file = tmp_path / "sample.html"
    audit_out_dir = tmp_path / "site_audit_out"
    body_words = " ".join(f"section{i}" for i in range(340))
    html_file.write_text(
        "<!doctype html><html lang='en'><head>"
        "<title>Enterprise Local SEO Audit Guide for Technical Teams</title>"
        "<meta name='description' content='Comprehensive offline local technical SEO audit guide covering metadata, headings, schema, and link hygiene for engineering teams.'>"
        "<link rel='canonical' href='https://example.com/guide'>"
        '<script type="application/ld+json">{"@context":"https://schema.org","@type":"Article","headline":"Enterprise Local SEO Audit Guide"}</script>'
        "</head><body>"
        "<h1>Enterprise Local SEO Audit Guide</h1>"
        "<h2>Core Architecture</h2>"
        f"<p>{body_words}</p>"
        "<a href='/docs'>Internal Docs</a>"
        "<img src='/diagram.webp' alt='Architecture diagram'>"
        "</body></html>",
        encoding="utf-8",
    )

    audit_proc = subprocess.run(
        [
            pwsh,
            "-NoProfile",
            "-File",
            str(PS1_PATH),
            "-Mode",
            "SiteAudit",
            "-HtmlFile",
            str(html_file),
            "-Url",
            "https://example.com/guide",
            "-OutputDir",
            str(audit_out_dir),
            "-MinScore",
            "60",
            "-Json",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert audit_proc.returncode == 0, f"SiteAudit mode failed (rc={audit_proc.returncode}):\n{audit_proc.stdout}\n{audit_proc.stderr}"
    audit_payload = json.loads(audit_proc.stdout)
    assert audit_payload["status"] == "ok"
    assert audit_payload["zero_gcp"] is True
    assert audit_payload["summary"]["pages_audited"] == 1
    assert audit_payload["summary"]["overall_score"] >= 60
    assert (audit_out_dir / "site_audit.json").is_file()
    assert (audit_out_dir / "SITE_AUDIT_REPORT.md").is_file()

    # 2. Live -Mode ArticleGate test
    article_md = tmp_path / "article.md"
    gate_json = tmp_path / "gate_report.json"
    prose = " ".join(f"benchmark{i}" for i in range(340))
    article_md.write_text(
        "---\n"
        "title: Offline Waterfall Article Quality Gate Benchmark\n"
        "description: Deterministic offline SEO and GEO quality gate benchmark verifying structure, metadata bounds, word depth, and placeholder hygiene.\n"
        "---\n\n"
        "# Offline Waterfall Article Quality Gate Benchmark\n\n"
        "## Overview\n\n"
        f"{prose}\n\n"
        "## Implementation Checklist\n\n"
        "Verified locally with zero GCP dependencies.\n",
        encoding="utf-8",
    )

    gate_proc = subprocess.run(
        [
            pwsh,
            "-NoProfile",
            "-File",
            str(PS1_PATH),
            "-Mode",
            "ArticleGate",
            "-Article",
            str(article_md),
            "-MinScore",
            "70",
            "-OutputJson",
            str(gate_json),
            "-Json",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert gate_proc.returncode == 0, f"ArticleGate mode failed (rc={gate_proc.returncode}):\n{gate_proc.stdout}\n{gate_proc.stderr}"
    gate_payload = json.loads(gate_proc.stdout)
    assert gate_payload["tool"] == "local_article_gate_cli"
    assert gate_payload["ok"] is True
    assert gate_payload["zero_gcp"] is True
    assert gate_payload["score"] >= 70
    assert gate_json.is_file()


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


def test_start_local_seo_stack_ps1_interview_and_pipeline_modes(tmp_path: Path) -> None:
    pwsh = _pwsh_executable()

    site_dir = tmp_path / "site_drop"
    site_dir.mkdir(parents=True, exist_ok=True)
    about_html = site_dir / "about.html"
    about_html.write_text(
        "<!doctype html><html><head><title>CloudLedger FinOps Platform</title></head>"
        "<body><h1>CloudLedger Kubernetes FinOps</h1>"
        "<p>SOC 2 Type II certified cloud cost platform with 99.98% measured API uptime across 2025.</p>"
        "</body></html>",
        encoding="utf-8",
    )

    answers_path = tmp_path / "answers.json"
    answers_path.write_text(
        json.dumps(
            [
                {
                    "category": "measurement",
                    "answer": "Measured 34% average Kubernetes cluster spend reduction within 60 days across 18 enterprise accounts.",
                    "source": "https://cloudledger.example.io/benchmarks/q1-2026",
                },
                {
                    "category": "credential",
                    "answer": "SOC 2 Type II and ISO 27001:2022 audited annually by independent assessors.",
                    "source": "https://cloudledger.example.io/trust",
                },
                {
                    "category": "case_study",
                    "answer": "Acme Logistics cut idle GKE node spend by $42,000/month after namespace chargeback rollout.",
                    "source": "https://cloudledger.example.io/case-studies/acme-logistics",
                },
            ]
        ),
        encoding="utf-8",
    )

    vault_dir = tmp_path / "vault"
    exported_evidence = tmp_path / "verified_evidence.json"

    # 1. Live -Mode Interview test
    iv_proc = subprocess.run(
        [
            pwsh,
            "-NoProfile",
            "-File",
            str(PS1_PATH),
            "-Mode",
            "Interview",
            "-SiteUrl",
            "https://cloudledger.example.io",
            "-Keyword",
            "kubernetes finops audit",
            "-LocalFiles",
            str(about_html),
            "-AnswersFile",
            str(answers_path),
            "-VerifyExtracted",
            "-VaultDir",
            str(vault_dir),
            "-ExportEvidence",
            str(exported_evidence),
            "-Json",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert iv_proc.returncode == 0, f"Interview mode failed (rc={iv_proc.returncode}):\n{iv_proc.stdout}\n{iv_proc.stderr}"
    iv_payload = json.loads(iv_proc.stdout)
    assert iv_payload["domain"] == "cloudledger.example.io"
    assert iv_payload["l4_904_gate"]["l4_904_status"] == "PASS"
    assert iv_payload["l4_904_gate"]["l6_502_status"] == "READY_FOR_HUMAN_REVIEW"
    assert exported_evidence.is_file()

    # 2. Live -Mode Pipeline test consuming exported evidence file
    pipe_out = tmp_path / "pipeline_out"
    pipe_proc = subprocess.run(
        [
            pwsh,
            "-NoProfile",
            "-File",
            str(PS1_PATH),
            "-Mode",
            "Pipeline",
            "-Keyword",
            "kubernetes finops audit",
            "-SiteUrl",
            "https://cloudledger.example.io",
            "-EvidenceFile",
            str(exported_evidence),
            "-OutputDir",
            str(pipe_out),
            "-Json",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=90,
    )
    assert pipe_proc.returncode == 0, f"Pipeline mode failed (rc={pipe_proc.returncode}):\n{pipe_proc.stdout}\n{pipe_proc.stderr}"
    pipe_payload = json.loads(pipe_proc.stdout)
    assert pipe_payload["ok"] is True
    assert pipe_payload["zero_gcp"] is True
    assert (pipe_out / "pipeline_report.json").is_file()
    assert (pipe_out / "handoff_bundle" / "bundle_manifest.json").is_file()


def test_start_local_seo_stack_ps1_pipeline_handoff_zip_wiring_and_mutual_exclusion() -> None:
    content = PS1_PATH.read_text(encoding="utf-8")
    assert "$HandoffZip" in content
    assert "$HandoffPageId" in content
    assert "--handoff-zip" in content
    assert "--handoff-page-id" in content
    assert "$HandoffZip.Trim()" in content
    assert "$HandoffPageId.Trim()" in content
    assert "Cannot specify both -HandoffFile and -HandoffZip" in content
    assert "-HandoffPageId requires -HandoffZip" in content

    pwsh = _pwsh_executable()
    rejection_cases = [
        (
            [
                "-Mode",
                "Pipeline",
                "-HandoffFile",
                "page.json",
                "-HandoffZip",
                "bundle.zip",
            ],
            "-HandoffFile and -HandoffZip",
        ),
        (
            [
                "-Mode",
                "Pipeline",
                "-HandoffPageId",
                "page-1",
                "-Keyword",
                "construction adjudication",
            ],
            "-HandoffPageId requires -HandoffZip",
        ),
        (
            [
                "-Mode",
                "Pipeline",
            ],
            "-HandoffZip",
        ),
    ]
    for extra_args, expected_msg in rejection_cases:
        proc = subprocess.run(
            [pwsh, "-NoProfile", "-File", str(PS1_PATH), *extra_args],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode != 0, f"Expected non-zero exit for {extra_args}, got 0:\n{proc.stdout}\n{proc.stderr}"
        combined = f"{proc.stdout}\n{proc.stderr}"
        assert expected_msg in combined, f"Expected {expected_msg!r} in error output for {extra_args}:\n{combined}"


def test_docs_document_bundle_site_audit_and_article_gate_modes() -> None:
    for doc_path in (README_PATH, QUICKSTART_PATH):
        text = doc_path.read_text(encoding="utf-8")
        for token in (
            "-Mode Bundle",
            "scripts/local_export_bundle.py",
            "-VerifyBundle",
            "-IncludeDoctor",
            "-Mode SiteAudit",
            "scripts/local_site_audit_cli.py",
            "-Mode ArticleGate",
            "scripts/local_article_gate_cli.py",
            "-Mode Interview",
            "scripts/local_evidence_interview_cli.py",
            "-Mode Pipeline",
            "scripts/local_run_offline_pipeline.py",
            "L4-904",
            "READY_FOR_HUMAN_REVIEW",
        ):
            assert token in text, f"{doc_path.relative_to(REPO_ROOT)} missing operator mode token: {token}"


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
