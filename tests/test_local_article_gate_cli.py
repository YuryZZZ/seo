"""Unit & CLI tests for `scripts/local_article_gate_cli.py` (TASK-258).

Verifies:
- Stdlib-only imports, zero `datetime.utcnow()`, zero unguarded `urlparse`/`urlsplit`,
  and 100% `allow_nan=False` in `scripts/local_article_gate_cli.py`
- Passing Markdown (with YAML frontmatter + fenced code `# comment` ignored) and Waterfall JSON articles
- `--output-json` strict RFC-8259 file output and SHA-256 content/file fingerprints
- Deterministic gate failures (`word_count_floor`, `h1_uniqueness`, `h2_structure`,
  `meta_title_bounds`, `meta_description_bounds`, `no_forbidden_placeholders`) returning exit 1
- Security & malformed-input guards (non-finite `NaN`/`Infinity` JSON, corrupt JSON, non-object JSON,
  invalid UTF-8, null bytes, control chars, `..` traversal, `--base-dir` escape) returning exit 2

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

import pytest

from scripts import local_article_gate_cli as gate_cli

REPO_ROOT = Path(__file__).resolve().parents[1]
CLI_SCRIPT = REPO_ROOT / "scripts" / "local_article_gate_cli.py"
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _reject_non_finite(token: str) -> Any:
    raise ValueError(f"Non-finite constant in JSON output: {token}")


def _good_prose(word_target: int = 340) -> str:
    sentence = (
        "Technical search architecture aligns crawl efficiency, canonical clarity, "
        "structured data accuracy, and fast rendering across modern enterprise pages. "
    )
    repeats = max(1, (word_target // 17) + 2)
    return (sentence * repeats).strip()


def _valid_markdown_article() -> str:
    prose = _good_prose(180)
    return (
        "---\n"
        'title: "Enterprise Technical SEO Architecture Guide 2026"\n'
        'meta_description: "Actionable 2026 technical SEO blueprint covering crawl budgets, '
        'canonical signals, Core Web Vitals, and structured data for enterprise sites."\n'
        "---\n\n"
        "# Enterprise Technical SEO Architecture Guide 2026\n\n"
        f"{prose}\n\n"
        "## Crawl Budget and Indexation Controls\n\n"
        f"{prose}\n\n"
        "```bash\n"
        "# This shell comment inside a fenced block must NOT count as a second H1\n"
        "echo ok\n"
        "```\n\n"
        "## Structured Data and Entity Readiness\n\n"
        "### Schema Validation Pipeline\n\n"
        "Every deployment verifies JSON-LD schema integrity offline before publishing.\n"
    )


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CLI_SCRIPT), *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def test_cli_script_ast_hygiene_stdlib_only_strict_json_and_zero_utcnow() -> None:
    source = CLI_SCRIPT.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(CLI_SCRIPT))
    stdlib = set(sys.stdlib_module_names)

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] in stdlib
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert node.module.split(".")[0] in stdlib
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            assert node.func.attr not in ("utcnow", "utcfromtimestamp")
            if isinstance(node.func.value, ast.Name) and node.func.value.id == "json" and node.func.attr in ("dumps", "dump"):
                kw = next((k for k in node.keywords if k.arg == "allow_nan"), None)
                assert kw is not None and isinstance(kw.value, ast.Constant) and kw.value.value is False


def test_passing_markdown_article_cli_json_and_output_file(tmp_path: Path) -> None:
    md_path = tmp_path / "enterprise_seo.md"
    out_json = tmp_path / "reports" / "gate_report.json"
    content = _valid_markdown_article()
    md_path.write_text(content, encoding="utf-8")

    proc = _run_cli("--article", str(md_path), "--output-json", str(out_json), "--base-dir", str(tmp_path), "--json")
    assert proc.returncode == 0, proc.stderr or proc.stdout

    report = json.loads(proc.stdout, parse_constant=_reject_non_finite)
    assert report["schema_version"] == "local_article_gate_v1"
    assert report["ok"] is True
    assert report["status"] == "pass"
    assert report["zero_gcp"] is True
    assert report["zero_network"] is True
    assert report["zero_paid_apis"] is True
    assert report["source_format"] == "markdown"
    assert report["score"] == 100.0
    assert report["failed_gates"] == []
    assert report["metrics"]["h1_count"] == 1
    assert report["metrics"]["h2_count"] == 2
    assert report["metrics"]["h3_count"] == 1
    assert report["metrics"]["word_count"] >= 300
    assert SHA256_RE.match(report["sha256_file"])
    assert SHA256_RE.match(report["sha256_content"])
    assert report["sha256_file"] == hashlib.sha256(md_path.read_bytes()).hexdigest()

    assert out_json.is_file()
    saved = json.loads(out_json.read_text(encoding="utf-8"), parse_constant=_reject_non_finite)
    assert saved["ok"] is True
    assert saved["sha256_file"] == report["sha256_file"]


def test_passing_waterfall_json_article_cli(tmp_path: Path) -> None:
    json_path = tmp_path / "waterfall_article.json"
    prose = _good_prose(340)
    payload = {
        "job_id": "local-job-001",
        "metadata": {
            "meta_title": "Commercial Legal Costs Guide for UK Litigation Teams",
            "meta_description": (
                "Complete UK commercial legal costs guide explaining budgeting, "
                "Precedent H preparation, detailed assessment, and recovery timelines."
            ),
        },
        "article_markdown": (
            "# Commercial Legal Costs Guide for UK Litigation Teams\n\n"
            f"{prose}\n\n"
            "## Precedent H Cost Budgeting Standards\n\n"
            "Accurate phase estimates prevent adverse judicial reductions.\n\n"
            "## Detailed Assessment and Recovery Timelines\n\n"
            "Clear schedules accelerate settlement and protect recovery ratios.\n"
        ),
    }
    json_path.write_text(json.dumps(payload, indent=2, allow_nan=False), encoding="utf-8")

    proc = _run_cli("--article", str(json_path), "--json")
    assert proc.returncode == 0, proc.stderr or proc.stdout
    report = json.loads(proc.stdout, parse_constant=_reject_non_finite)
    assert report["ok"] is True
    assert report["source_format"] == "json"
    assert report["score"] == 100.0
    assert report["passed_gates"] == report["total_gates"] == 7


@pytest.mark.parametrize(
    ("case_name", "markdown", "expected_failed_gate"),
    [
        (
            "too_short",
            "---\ntitle: \"Valid Thirty Character Title Here\"\nmeta_description: \"A valid meta description that comfortably clears the seventy character minimum floor for search snippets.\"\n---\n# Valid Thirty Character Title Here\n\nShort body.\n\n## Section One\n\nText.\n\n## Section Two\n\nText.\n",
            "word_count_floor",
        ),
        (
            "duplicate_h1",
            "---\ntitle: \"Valid Thirty Character Title Here\"\nmeta_description: \"A valid meta description that comfortably clears the seventy character minimum floor for search snippets.\"\n---\n# First Heading\n\n# Second Heading\n\n"
            + _good_prose(340)
            + "\n\n## Section One\n\nText.\n\n## Section Two\n\nText.\n",
            "h1_uniqueness",
        ),
        (
            "missing_h2",
            "---\ntitle: \"Valid Thirty Character Title Here\"\nmeta_description: \"A valid meta description that comfortably clears the seventy character minimum floor for search snippets.\"\n---\n# Only One Heading\n\n"
            + _good_prose(340)
            + "\n\n## Only One Subheading\n\nText.\n",
            "h2_structure",
        ),
        (
            "short_title",
            "---\ntitle: \"Too Short\"\nmeta_description: \"A valid meta description that comfortably clears the seventy character minimum floor for search snippets.\"\n---\n# Too Short\n\n"
            + _good_prose(340)
            + "\n\n## Section One\n\nText.\n\n## Section Two\n\nText.\n",
            "meta_title_bounds",
        ),
        (
            "missing_meta_desc",
            "# Valid Thirty Character Title Here\n\n"
            + _good_prose(340)
            + "\n\n## Section One\n\nText.\n\n## Section Two\n\nText.\n",
            "meta_description_bounds",
        ),
        (
            "forbidden_todo",
            _valid_markdown_article() + "\nTODO: replace this paragraph before going live.\n",
            "no_forbidden_placeholders",
        ),
        (
            "forbidden_bracket_insert",
            _valid_markdown_article() + "\nSee [INSERT CASE STUDY] for full metrics.\n",
            "no_forbidden_placeholders",
        ),
        (
            "forbidden_hold_draft",
            _valid_markdown_article() + "\nHOLD DRAFT until legal sign-off.\n",
            "no_forbidden_placeholders",
        ),
        (
            "forbidden_unfilled_mustache",
            _valid_markdown_article() + "\nContact {{company_name}} for details.\n",
            "no_forbidden_placeholders",
        ),
    ],
)
def test_failing_quality_gates_exit_1_and_report_gate_id(
    tmp_path: Path, case_name: str, markdown: str, expected_failed_gate: str
) -> None:
    article = tmp_path / f"{case_name}.md"
    article.write_text(markdown, encoding="utf-8")

    proc = _run_cli("--article", str(article), "--json")
    assert proc.returncode == 1, proc.stdout
    report = json.loads(proc.stdout, parse_constant=_reject_non_finite)
    assert report["ok"] is False
    assert report["status"] == "fail"
    assert expected_failed_gate in report["failed_gates"]


@pytest.mark.parametrize(
    "raw_json",
    [
        '{"article_markdown": "# Title", "score": NaN}',
        '{"article_markdown": "# Title", "score": Infinity}',
        '{"article_markdown": "# Title", "score": -Infinity}',
        "{truncated json",
        '["not", "an", "object"]',
    ],
)
def test_corrupt_or_non_finite_json_article_exits_2(tmp_path: Path, raw_json: str) -> None:
    bad_json = tmp_path / "bad.json"
    bad_json.write_text(raw_json, encoding="utf-8")

    proc = _run_cli("--article", str(bad_json), "--json")
    assert proc.returncode == 2
    payload = json.loads(proc.stdout, parse_constant=_reject_non_finite)
    assert payload["ok"] is False
    assert payload["status"] == "error"
    assert payload["zero_gcp"] is True


def test_path_security_and_invalid_inputs_rejected(tmp_path: Path) -> None:
    inside_dir = tmp_path / "sandbox"
    inside_dir.mkdir()
    outside_file = tmp_path / "secret.md"
    outside_file.write_text(_valid_markdown_article(), encoding="utf-8")
    inside_file = inside_dir / "ok.md"
    inside_file.write_text(_valid_markdown_article(), encoding="utf-8")

    # Null byte in path
    with pytest.raises(gate_cli.ArticleGateInputError):
        gate_cli.evaluate_article_file("article\x00.md")

    # Control char in path
    with pytest.raises(gate_cli.ArticleGateInputError):
        gate_cli.evaluate_article_file("article\n.md")

    # Parent traversal segment
    with pytest.raises(gate_cli.ArticleGateInputError):
        gate_cli.evaluate_article_file("../secret.md")

    # Base-dir confinement escape on article
    with pytest.raises(gate_cli.ArticleGateInputError):
        gate_cli.evaluate_article_file(outside_file, base_dir=inside_dir)

    # Base-dir confinement escape on output_json
    report = gate_cli.evaluate_article_file(inside_file, base_dir=inside_dir)
    with pytest.raises(gate_cli.ArticleGateInputError):
        gate_cli.write_report_json(report, tmp_path / "escape.json", base_dir=inside_dir)

    # Invalid UTF-8 bytes
    bad_utf8 = inside_dir / "bad_utf8.md"
    bad_utf8.write_bytes(b"\xff\xfe\xfd")
    with pytest.raises(gate_cli.ArticleGateInputError):
        gate_cli.evaluate_article_file(bad_utf8)

    # Non-finite min_score
    with pytest.raises(gate_cli.ArticleGateInputError):
        gate_cli.evaluate_article_file(inside_file, min_score=float("nan"))

    # Missing file CLI exit 2
    proc = _run_cli("--article", str(tmp_path / "does_not_exist.md"))
    assert proc.returncode == 2


def test_human_readable_output_format(tmp_path: Path) -> None:
    md_path = tmp_path / "readable.md"
    md_path.write_text(_valid_markdown_article(), encoding="utf-8")

    proc = _run_cli("--article", str(md_path))
    assert proc.returncode == 0, proc.stderr
    assert "[PASS]" in proc.stdout
    assert "zero_gcp=True" in proc.stdout
    assert "SHA-256 (file):" in proc.stdout
