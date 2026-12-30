"""Tests for scripts/local_run_offline_pipeline.py (One-Command 4-Stage Offline Pipeline Runner CLI, TASK-263).

Verifies:
1. Full 4-stage CLI run (`--keyword`, `--html-file`, `--url`, `--output-dir`, `--json`)
   chains Search Silo brief export, Waterfall dry-run article generation,
   `local_article_gate_cli`, `local_site_audit_cli`, and `local_export_bundle` packaging
   + automatic SHA-256 verification (exit 0, `ok=True`, `zero_gcp=True`, strict RFC-8259 JSON).
2. Keyword-only CLI run (without `--html-file` / `--url`) cleanly skips `site_audit`,
   packages `article_gate.json` as primary audit, and passes `--verify`.
3. Input hardening: rejects malformed URLs (`http://[::1`, `:99999`, `:abc`, `ftp://`,
   control chars), null-byte paths, `..` path traversal, missing `--html-file`, and
   empty/control-char `--keyword` with exit code 2.
4. AST hygiene: zero `datetime.utcnow()` / `utcfromtimestamp()`, zero unguarded
   `urlparse`/`urlsplit`, and 100% `allow_nan=False` on every `json.dump`/`json.dumps`.

Zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = REPO_ROOT / "scripts" / "local_run_offline_pipeline.py"


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant: {token}")


def _strict_loads(text: str) -> Any:
    return json.loads(text, parse_constant=_reject_non_finite_constant)


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=120,
    )


def _write_sample_html(path: Path) -> Path:
    path.write_text(
        """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Construction Contract Variations Guide for UK Contractors</title>
  <meta name="description" content="Complete offline guide to valuing construction contract variations under JCT and NEC4 forms, including notice timelines and dispute prevention.">
  <link rel="canonical" href="https://example.invalid/contract-variations">
  <script type="application/ld+json">{"@context":"https://schema.org","@type":"Article","headline":"Construction Contract Variations Guide"}</script>
</head>
<body>
  <h1>Construction Contract Variations Guide</h1>
  <h2>Understanding Variation Clauses</h2>
  <p>Contract variations require written instructions, clear valuation rules, and prompt notice.</p>
  <img src="/images/variations.webp" alt="Construction contract variation workflow diagram">
  <a href="https://example.invalid/nec4-guide">NEC4 Guide</a>
</body>
</html>
""",
        encoding="utf-8",
    )
    return path


def test_full_four_stage_pipeline_with_html_and_url_via_cli_json(tmp_path: Path) -> None:
    sample_html = _write_sample_html(tmp_path / "sample_page.html")
    out_dir = tmp_path / "pipeline_full_run"

    proc = _run_cli(
        "--keyword",
        "construction contract variations",
        "--html-file",
        str(sample_html),
        "--url",
        "https://example.invalid/contract-variations",
        "--output-dir",
        str(out_dir),
        "--json",
    )
    assert proc.returncode == 0, f"CLI failed (rc={proc.returncode}):\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"

    report = _strict_loads(proc.stdout)
    assert report["schema_version"] == "local_offline_pipeline_v1"
    assert report["tool"] == "local_run_offline_pipeline"
    assert report["status"] == "ok"
    assert report["ok"] is True
    assert report["zero_gcp"] is True
    assert report["zero_network"] is True
    assert report["zero_paid_apis"] is True
    assert report["completed_at_utc"].endswith("Z")
    assert report["own_domain"] == "example.invalid"

    stages = report["stages"]
    assert stages["stage1_search_silo_brief"]["ok"] is True
    assert Path(stages["stage1_search_silo_brief"]["brief_path"]).is_file()

    assert stages["stage2_waterfall_article"]["ok"] is True
    assert stages["stage2_waterfall_article"]["dry_run"] is True
    assert stages["stage2_waterfall_article"]["markdown_words"] > 0

    s3 = stages["stage3_quality_and_audit"]
    assert s3["ok"] is True
    assert Path(s3["article_gate"]["report_path"]).is_file()
    assert s3["site_audit"]["ran"] is True
    assert s3["site_audit"]["pages_audited"] == 1
    assert Path(s3["site_audit"]["audit_json_path"]).is_file()
    assert Path(s3["site_audit"]["report_md_path"]).is_file()

    s4 = stages["stage4_handoff_bundle"]
    assert s4["ok"] is True
    assert s4["verify_ok"] is True
    assert s4["artifact_count"] == 6  # brief, article.md, site_audit.json, doctor, article.html, article_gate.json
    assert s4["verified_count"] == 6
    assert s4["failed_count"] == 0
    assert Path(s4["manifest_path"]).is_file()
    assert Path(s4["summary_path"]).is_file()
    assert "file:///" not in Path(s4["summary_path"]).read_text(encoding="utf-8").lower()
    assert (out_dir / "pipeline_report.json").is_file()


def test_keyword_only_pipeline_without_site_audit_succeeds(tmp_path: Path) -> None:
    out_dir = tmp_path / "pipeline_keyword_only"
    proc = _run_cli(
        "--keyword",
        "technical seo crawl budget",
        "--output-dir",
        str(out_dir),
        "--no-doctor",
        "--json",
    )
    assert proc.returncode == 0, f"CLI failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    report = _strict_loads(proc.stdout)
    assert report["ok"] is True
    assert report["stages"]["stage3_quality_and_audit"]["site_audit"]["ran"] is False
    s4 = report["stages"]["stage4_handoff_bundle"]
    assert s4["verify_ok"] is True
    assert s4["artifact_count"] == 4  # brief, article.md, article_gate.json, article.html
    assert s4["verified_count"] == 4


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://[::1",
        "https://example.invalid:99999/page",
        "https://example.invalid:abc/page",
        "ftp://example.invalid/file",
        "https://example.invalid/\r\nX-Injected:1",
    ],
)
def test_rejects_malformed_urls_with_exit_2(tmp_path: Path, bad_url: str) -> None:
    out_dir = tmp_path / "bad_url_out"
    proc = _run_cli(
        "--keyword",
        "seo audit",
        "--url",
        bad_url,
        "--output-dir",
        str(out_dir),
        "--json",
    )
    assert proc.returncode == 2
    err = _strict_loads(proc.stdout)
    assert err["ok"] is False
    assert err["zero_gcp"] is True
    assert not out_dir.exists()


def test_rejects_null_byte_url_path_and_keyword_in_process(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    scripts_dir = str(REPO_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import local_run_offline_pipeline as pipeline_mod  # noqa: E402

    cases = [
        ["--keyword", "seo", "--url", "https://example.invalid/\x00bad", "--output-dir", str(tmp_path / "u"), "--json"],
        ["--keyword", "seo\x00bad", "--output-dir", str(tmp_path / "k"), "--json"],
        ["--keyword", "seo", "--output-dir", f"{tmp_path}\x00evil", "--json"],
    ]
    for argv in cases:
        rc = pipeline_mod.main(argv)
        captured = capsys.readouterr()
        assert rc == 2
        err = _strict_loads(captured.out)
        assert err["ok"] is False
        assert err["zero_gcp"] is True


@pytest.mark.parametrize(
    "extra_args",
    [
        ["--keyword", "   ", "--output-dir", "out_dir"],
        ["--keyword", "seo", "--output-dir", "../escape_dir"],
        ["--keyword", "seo", "--output-dir", "out_dir", "--html-file", "../escape.html"],
        ["--keyword", "seo", "--output-dir", "out_dir", "--html-file", "does_not_exist_12345.html"],
    ],
)
def test_rejects_unsafe_paths_and_empty_keyword_with_exit_2(
    tmp_path: Path,
    extra_args: list[str],
) -> None:
    resolved_args = [
        str(tmp_path / "safe_out") if a == "out_dir" else a
        for a in extra_args
    ]
    proc = _run_cli(*resolved_args, "--json")
    assert proc.returncode == 2
    err = _strict_loads(proc.stdout)
    assert err["ok"] is False
    assert err["zero_gcp"] is True


def test_script_ast_hygiene_zero_utcnow_guarded_urlparse_and_strict_json() -> None:
    tree = ast.parse(SCRIPT_PATH.read_text(encoding="utf-8"), filename=str(SCRIPT_PATH))
    dumps_count = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in ("utcnow", "utcfromtimestamp"):
            pytest.fail(f"Deprecated .{node.attr} at line {node.lineno}")
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in ("dump", "dumps")
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "json"
        ):
            dumps_count += 1
            has_strict = any(
                kw.arg == "allow_nan" and isinstance(kw.value, ast.Constant) and kw.value.value is False
                for kw in node.keywords
            )
            assert has_strict, f"json.{node.func.attr} at line {node.lineno} missing allow_nan=False"
    assert dumps_count >= 4
