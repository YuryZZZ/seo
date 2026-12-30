"""Offline tests for `scripts/local_site_audit_cli.py` (TASK-257).

Covers:
1. Clean high-scoring HTML page audit (title, meta description, canonical, H1-H6,
   300+ words, internal vs external links, JSON-LD @graph, 100% img alt coverage)
   writing strict RFC-8259 `site_audit.json` and portable `SITE_AUDIT_REPORT.md`.
2. Defect-heavy HTML page catching missing/duplicate/out-of-range title & meta desc,
   malformed/multiple canonical, missing/multiple/skipped/empty headings, thin content,
   malformed IPv6/port/javascript/empty/unsafe-blank links, invalid & non-finite JSON-LD,
   and missing/empty image alt attributes.
3. Multi-file repeatable `--html-file` CLI execution with `--url`, `--output-dir`,
   `--json`, and `--min-score` threshold exit codes (0 vs 1).
4. Offline `--url`-only hygiene audit (zero HTTP requests) + malformed URL rejection
   (broken IPv6, out-of-range/non-numeric port, non-HTTP scheme, control chars -> exit 2).
5. Path traversal (`..`), null-byte, control-char, missing-file, and directory guards
   on `--html-file` and `--output-dir` (exit 2, no files created).
6. Direct handoff interoperability with `scripts/local_export_bundle.py --audit` + `--verify`.
7. AST hygiene gate: zero `datetime.utcnow()`/`utcfromtimestamp()`, zero unguarded
   `urlparse`/`urlsplit`, 100% `allow_nan=False` on all `json.dumps()`, zero DeprecationWarnings.

Strictly local PC, zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import warnings
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
CLI_SCRIPT = REPO_ROOT / "scripts" / "local_site_audit_cli.py"
BUNDLE_SCRIPT = REPO_ROOT / "scripts" / "local_export_bundle.py"

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

import local_site_audit_cli as audit_cli  # noqa: E402


def _strict_json_loads(text: str) -> Any:
    def _reject(token: str) -> Any:
        raise ValueError(f"Non-RFC-8259 JSON constant emitted: {token!r}")

    return json.loads(text, parse_constant=_reject)


def _build_clean_html(url: str = "https://acme.example.com/guides/technical-seo") -> str:
    body_words = " ".join(
        f"enterprise technical seo architecture benchmark signal metric{i}" for i in range(60)
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Enterprise Technical SEO Architecture Guide 2026</title>
  <meta name="description" content="Complete enterprise technical SEO architecture guide covering crawlability, structured data, Core Web Vitals, and internal link hygiene for modern teams.">
  <link rel="canonical" href="{url}">
  <script type="application/ld+json">
  {{
    "@context": "https://schema.org",
    "@graph": [
      {{"@type": "Article", "headline": "Enterprise Technical SEO Architecture Guide 2026"}},
      {{"@type": "FAQPage", "mainEntity": []}}
    ]
  }}
  </script>
  <style>.hidden {{ display: none; }} /* ignored css words */</style>
</head>
<body>
  <main>
    <h1>Enterprise Technical SEO Architecture Guide</h1>
    <h2>Crawlability and Canonical Signals</h2>
    <p>{body_words}</p>
    <h3>Internal Linking and Structured Data</h3>
    <p>Explore our <a href="/guides/schema">schema guide</a>, our
       <a href="https://acme.example.com/guides/vitals">vitals checklist</a>, and
       <a href="https://developers.google.com/search" target="_blank" rel="noopener noreferrer">official docs</a>
       or jump to <a href="#summary">summary</a> and <a href="mailto:seo@acme.example.com">contact us</a>.</p>
    <img src="/images/architecture.png" alt="Enterprise technical SEO architecture diagram">
    <img src="/images/crawl-budget.png" alt="Crawl budget optimization flowchart">
  </main>
  <script>var ignored = "script text should not count toward visible words";</script>
</body>
</html>
"""


def _build_defective_html() -> str:
    return """<!DOCTYPE html>
<html>
<head>
  <title>Short</title>
  <title>Duplicate</title>
  <meta name="description" content="Too short.">
  <link rel="canonical" href="http://[::1">
  <link rel="canonical" href="http://insecure.example.com/page">
  <script type="application/ld+json">{"@type": "Article", "score": NaN}</script>
</head>
<body>
  <h1>Primary</h1>
  <h1>Second H1</h1>
  <h3>Skipped H2</h3>
  <h4>   </h4>
  <p>Thin content only.</p>
  <a href="http://[::1">Broken IPv6</a>
  <a href="http://example.com:99999/bad-port">Bad port</a>
  <a href="javascript:void(0)">JS link</a>
  <a href="">Empty href</a>
  <a href="https://external.example.org/out" target="_blank"></a>
  <img src="/no-alt.png">
  <img src="/empty-alt.png" alt="">
  <img src="/good.png" alt="Good diagram">
</body>
</html>
"""


def test_clean_html_audit_and_report_files(tmp_path: Path) -> None:
    html_file = tmp_path / "clean_guide.html"
    html_file.write_text(_build_clean_html(), encoding="utf-8")
    out_dir = tmp_path / "audit_out"

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        payload = audit_cli.run_offline_site_audit(
            html_files=[html_file],
            target_url="https://acme.example.com/guides/technical-seo",
            output_dir=out_dir,
        )

    assert payload["schema_version"] == "local_site_audit_v1"
    assert payload["zero_gcp"] is True
    assert payload["zero_network"] is True
    assert payload["zero_paid_apis"] is True
    assert payload["generated_at"].endswith("Z")
    assert payload["summary"]["pages_audited"] == 1
    assert payload["summary"]["overall_score"] == 100
    assert payload["summary"]["overall_grade"] == "A"
    assert payload["summary"]["total_issues"] == 0

    page = payload["pages"][0]
    assert page["word_count"] >= 300
    assert page["headings"]["counts"]["h1"] == 1
    assert page["headings"]["skipped_transitions"] == []
    assert page["links"]["internal"] == 2
    assert page["links"]["external"] == 1
    assert page["links"]["anchor"] == 1
    assert page["links"]["special"] == 1
    assert page["links"]["malformed"] == 0
    assert page["json_ld"]["valid_blocks"] == 1
    assert page["json_ld"]["invalid_blocks"] == 0
    assert page["json_ld"]["types"] == ["Article", "FAQPage"]
    assert page["images"]["total"] == 2
    assert page["images"]["with_alt"] == 2
    assert page["images"]["alt_coverage_pct"] == 100.0

    # Check written artifacts
    audit_json_path = out_dir / "site_audit.json"
    report_md_path = out_dir / "SITE_AUDIT_REPORT.md"
    assert audit_json_path.is_file()
    assert report_md_path.is_file()

    reloaded = _strict_json_loads(audit_json_path.read_text(encoding="utf-8"))
    assert reloaded["summary"]["overall_score"] == 100
    report_text = report_md_path.read_text(encoding="utf-8")
    assert "file:///" not in report_text.lower()
    assert "100/100 (Grade A)" in report_text
    assert "clean_guide.html" in report_text


def test_defective_html_catches_all_seo_and_malformed_url_issues(tmp_path: Path) -> None:
    bad_file = tmp_path / "broken.html"
    bad_file.write_text(_build_defective_html(), encoding="utf-8")

    payload = audit_cli.run_offline_site_audit(html_files=[bad_file])
    page = payload["pages"][0]
    codes = {iss["code"] for iss in page["issues"]}

    expected_codes = {
        "duplicate_title",
        "title_too_short",
        "meta_description_too_short",
        "multiple_canonicals",
        "malformed_canonical",
        "multiple_h1",
        "heading_level_skipped",
        "empty_heading",
        "thin_content",
        "malformed_links",
        "javascript_links",
        "empty_href_links",
        "unsafe_target_blank_links",
        "empty_anchor_text_links",
        "invalid_json_ld",
        "images_missing_alt",
        "images_empty_alt",
    }
    assert expected_codes.issubset(codes), f"Missing expected codes: {expected_codes - codes}"
    assert page["links"]["malformed"] == 2
    assert page["links"]["javascript"] == 1
    assert page["links"]["empty_href"] == 1
    assert page["links"]["unsafe_target_blank"] == 1
    assert page["json_ld"]["invalid_blocks"] == 1
    assert page["images"]["total"] == 3
    assert page["images"]["missing_alt"] == 1
    assert page["images"]["empty_alt"] == 1
    assert page["images"]["alt_coverage_pct"] == pytest.approx(33.33, abs=0.01)
    assert page["score"] < 50
    assert page["grade"] == "F"


def test_cli_multi_file_output_and_min_score_threshold(tmp_path: Path) -> None:
    f1 = tmp_path / "clean.html"
    f2 = tmp_path / "defective.html"
    f1.write_text(_build_clean_html(), encoding="utf-8")
    f2.write_text(_build_defective_html(), encoding="utf-8")
    out_dir = tmp_path / "multi_out"

    proc = subprocess.run(
        [
            sys.executable,
            str(CLI_SCRIPT),
            "--html-file",
            str(f1),
            "--html-file",
            str(f2),
            "--url",
            "https://acme.example.com/guides/technical-seo",
            "--output-dir",
            str(out_dir),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    data = _strict_json_loads(proc.stdout)
    assert data["status"] == "ok"
    assert data["summary"]["pages_audited"] == 2
    assert (out_dir / "site_audit.json").is_file()
    assert (out_dir / "SITE_AUDIT_REPORT.md").is_file()

    # Enforce --min-score above average -> exit code 1 with status="below_threshold"
    proc_fail = subprocess.run(
        [
            sys.executable,
            str(CLI_SCRIPT),
            "--html-file",
            str(f2),
            "--min-score",
            "80",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_fail.returncode == 1
    fail_data = _strict_json_loads(proc_fail.stdout)
    assert fail_data["status"] == "below_threshold"


def test_url_only_offline_audit_and_malformed_url_rejection(tmp_path: Path) -> None:
    out_dir = tmp_path / "url_only"
    proc = subprocess.run(
        [
            sys.executable,
            str(CLI_SCRIPT),
            "--url",
            "http://example.com/A/B/C/D/E/F//Bad_Slug",
            "--output-dir",
            str(out_dir),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    data = _strict_json_loads(proc.stdout)
    assert data["zero_network"] is True
    assert data["summary"]["pages_audited"] == 0
    url_codes = {iss["code"] for iss in data["target_url_audit"]["issues"]}
    assert {
        "url_not_https",
        "url_uppercase_path",
        "url_underscores_in_path",
        "url_double_slash_path",
        "url_deep_path",
    }.issubset(url_codes)

    for bad_url in (
        "http://[::1",
        "http://example.com:99999/page",
        "http://example.com:abc/page",
        "ftp://example.com/file",
        "https://example.com/\x07bad",
        "not-a-url",
    ):
        rc = audit_cli.main(["--url", bad_url, "--json"])
        assert rc == 2, f"Expected exit 2 for malformed URL {bad_url!r}, got {rc}"


@pytest.mark.parametrize(
    "argv",
    [
        ["--json"],  # neither --html-file nor --url
        ["--html-file", "../outside.html", "--json"],
        ["--html-file", "nested/../../outside.html", "--json"],
        ["--html-file", "bad\x00file.html", "--json"],
        ["--html-file", "bad\x1ffile.html", "--json"],
        ["--html-file", "does_not_exist_xyz_257.html", "--json"],
        ["--url", "https://acme.example.com", "--output-dir", "../escape_out", "--json"],
        ["--url", "https://acme.example.com", "--output-dir", "bad\x00out", "--json"],
        ["--url", "https://acme.example.com", "--min-score", "150", "--json"],
    ],
)
def test_path_traversal_null_byte_and_invalid_arg_guards(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    rc = audit_cli.main(argv)
    assert rc == 2
    out = capsys.readouterr().out
    parsed = _strict_json_loads(out)
    assert parsed["status"] == "error"


def test_directory_passed_as_html_file_is_rejected(tmp_path: Path) -> None:
    rc = audit_cli.main(["--html-file", str(tmp_path), "--json"])
    assert rc == 2


def test_site_audit_json_integrates_with_local_export_bundle_cli(tmp_path: Path) -> None:
    html_file = tmp_path / "landing.html"
    html_file.write_text(_build_clean_html(), encoding="utf-8")
    audit_dir = tmp_path / "audit_out"
    bundle_dir = tmp_path / "handoff_bundle"

    rc_audit = audit_cli.main(
        [
            "--html-file",
            str(html_file),
            "--url",
            "https://acme.example.com/guides/technical-seo",
            "--output-dir",
            str(audit_dir),
            "--json",
        ]
    )
    assert rc_audit == 0
    audit_json = audit_dir / "site_audit.json"
    assert audit_json.is_file()

    # Package site_audit.json via scripts/local_export_bundle.py --audit and verify
    pkg_proc = subprocess.run(
        [
            sys.executable,
            str(BUNDLE_SCRIPT),
            "--output-dir",
            str(bundle_dir),
            "--audit",
            str(audit_json),
            "--extra",
            str(audit_dir / "SITE_AUDIT_REPORT.md"),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert pkg_proc.returncode == 0, pkg_proc.stderr
    pkg_data = _strict_json_loads(pkg_proc.stdout)
    assert pkg_data["zero_gcp"] is True

    ver_proc = subprocess.run(
        [
            sys.executable,
            str(BUNDLE_SCRIPT),
            "--verify",
            str(bundle_dir),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ver_proc.returncode == 0, ver_proc.stderr
    ver_data = _strict_json_loads(ver_proc.stdout)
    assert ver_data["ok"] is True


def test_ast_hygiene_zero_utcnow_allow_nan_and_guarded_urlparse() -> None:
    source = CLI_SCRIPT.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(CLI_SCRIPT))

    # 1. Zero datetime.utcnow / utcfromtimestamp / HTTP_422_UNPROCESSABLE_ENTITY
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            assert node.attr not in ("utcnow", "utcfromtimestamp"), f"Found .{node.attr} at line {node.lineno}"
            assert node.attr != "HTTP_422_UNPROCESSABLE_ENTITY", f"Deprecated 422 at line {node.lineno}"

    # 2. All json.dumps() calls must specify allow_nan=False
    dumps_count = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "dumps":
            dumps_count += 1
            kw = {k.arg: k.value for k in node.keywords if k.arg}
            assert "allow_nan" in kw, f"json.dumps at line {node.lineno} missing allow_nan=False"
            assert isinstance(kw["allow_nan"], ast.Constant) and kw["allow_nan"].value is False
    assert dumps_count >= 1

    # 3. Every urlparse/urlsplit call must be inside a try block catching ValueError/Exception
    def _catches_value_err(h: ast.ExceptHandler) -> bool:
        if h.type is None:
            return True
        if isinstance(h.type, ast.Name):
            return h.type.id in ("ValueError", "Exception", "BaseException")
        if isinstance(h.type, ast.Tuple):
            return any(isinstance(e, ast.Name) and e.id in ("ValueError", "Exception", "BaseException") for e in h.type.elts)
        return False

    unguarded: list[int] = []

    def _walk(node: ast.AST, guarded: bool) -> None:
        if isinstance(node, ast.Try):
            inner_guarded = guarded or any(_catches_value_err(h) for h in node.handlers)
            for s in node.body:
                _walk(s, inner_guarded)
            for h in node.handlers:
                _walk(h, guarded)
            for s in node.orelse:
                _walk(s, guarded)
            for s in node.finalbody:
                _walk(s, guarded)
            return
        if isinstance(node, ast.Call):
            fn = node.func
            name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
            if name in ("urlparse", "urlsplit") and not guarded:
                unguarded.append(node.lineno)
        for child in ast.iter_child_nodes(node):
            _walk(child, guarded)

    _walk(tree, False)
    assert unguarded == [], f"Unguarded urlparse/urlsplit at lines: {unguarded}"
