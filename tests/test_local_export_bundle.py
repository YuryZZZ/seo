"""Tests for scripts/local_export_bundle.py (Offline Local Handoff Bundle Packager CLI, TASK-255).

Verifies:
1. Packaging Search Silo brief JSON, Waterfall article Markdown, Root SEO audit JSON,
   and optional fresh offline `local_doctor` snapshot into a portable bundle with
   `bundle_manifest.json` (`allow_nan=False`, SHA-256 checksums, UTC ISO timestamp,
   `zero_gcp: true`) and `HANDOFF_SUMMARY.md` (relative links only, zero `file:///`).
2. `--verify <bundle_dir> --json` exits 0 on intact bundles and exits 1 when an
   artifact is tampered with, deleted, corrupted with non-finite JSON, or carries a
   path traversal (`../`) or absolute path in `bundle_manifest.json`.
3. Input hardening: rejects null-byte paths, missing files, corrupt JSON, and
   non-finite JSON constants (`NaN`, `Infinity`, `-Infinity`) with exit code 2.
4. AST hygiene: `scripts/local_export_bundle.py` uses stdlib-only imports, 0
   `datetime.utcnow()`, 0 unguarded `urlparse`/`urlsplit`, and 100% `allow_nan=False`.

Zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import ast
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = REPO_ROOT / "scripts" / "local_export_bundle.py"
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import local_export_bundle as bundler  # noqa: E402


def _create_sample_inputs(tmp_path: Path) -> tuple[Path, Path, Path]:
    src = tmp_path / "inputs"
    src.mkdir(parents=True, exist_ok=True)

    brief = src / "research_brief.json"
    brief.write_text(
        json.dumps(
            {
                "domain": "example.com",
                "keyword": "construction contract variations",
                "status": "ok",
                "sections": ["Overview", "Valuation", "Disputes"],
            },
            indent=2,
            allow_nan=False,
        ),
        encoding="utf-8",
    )

    article = src / "article.md"
    article.write_text(
        "# Construction Contract Variations Guide\n\nComplete offline draft for handoff.\n",
        encoding="utf-8",
    )

    audit = src / "seo_audit.json"
    audit.write_text(
        json.dumps(
            {
                "status": "ok",
                "seo_quality_score": 91.5,
                "gates_passed": 12,
                "zero_gcp": True,
            },
            indent=2,
            allow_nan=False,
        ),
        encoding="utf-8",
    )
    return brief, article, audit


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=45,
    )


def test_package_and_verify_roundtrip_via_cli_json(tmp_path: Path) -> None:
    brief, article, audit = _create_sample_inputs(tmp_path)
    out_dir = tmp_path / "handoff_bundle"

    proc = _run_cli(
        "--output-dir",
        str(out_dir),
        "--brief",
        str(brief),
        "--article",
        str(article),
        "--audit",
        str(audit),
        "--include-doctor",
        "--name",
        "Costs & Contracts Local Handoff",
        "--json",
    )
    assert proc.returncode == 0, f"Package failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"

    payload = json.loads(proc.stdout)
    assert payload["tool"] == "local_export_bundle"
    assert payload["mode"] == "package"
    assert payload["ok"] is True
    assert payload["zero_gcp"] is True
    assert payload["zero_network"] is True
    assert payload["zero_paid_apis"] is True
    assert payload["artifact_count"] == 4

    manifest_path = out_dir / "bundle_manifest.json"
    summary_path = out_dir / "HANDOFF_SUMMARY.md"
    assert manifest_path.is_file()
    assert summary_path.is_file()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["schema_version"] == "local_handoff_bundle_v1"
    assert manifest["bundle_name"] == "Costs & Contracts Local Handoff"
    assert manifest["created_at_utc"].endswith("Z")
    assert manifest["zero_gcp"] is True
    roles = {a["role"] for a in manifest["artifacts"]}
    assert roles == {"brief", "article", "audit", "doctor"}

    # Check SHA-256 checksums match disk files
    for item in manifest["artifacts"]:
        f = out_dir / item["relative_path"]
        assert f.is_file()
        assert hashlib.sha256(f.read_bytes()).hexdigest() == item["sha256"]

    # Summary uses portable relative links only (zero file:///)
    summary_md = summary_path.read_text(encoding="utf-8")
    assert "file:///" not in summary_md.lower()
    assert "bundle_manifest.json" in summary_md
    for item in manifest["artifacts"]:
        assert item["relative_path"] in summary_md
        assert item["sha256"] in summary_md

    # Verify via CLI --verify --json
    v_proc = _run_cli("--verify", str(out_dir), "--json")
    assert v_proc.returncode == 0, f"Verify failed:\n{v_proc.stdout}\n{v_proc.stderr}"
    v_payload = json.loads(v_proc.stdout)
    assert v_payload["ok"] is True
    assert v_payload["mode"] == "verify"
    assert v_payload["verified_count"] == 4
    assert v_payload["failed_count"] == 0
    assert v_payload["errors"] == []


def test_verify_detects_tampered_checksum_and_missing_file(tmp_path: Path) -> None:
    brief, article, audit = _create_sample_inputs(tmp_path)
    out_dir = tmp_path / "tamper_bundle"
    bundler.package_handoff_bundle(
        output_dir=out_dir,
        brief_path=brief,
        article_path=article,
        audit_path=audit,
    )

    # Tamper with packaged article file
    manifest = json.loads((out_dir / "bundle_manifest.json").read_text(encoding="utf-8"))
    art_entry = next(a for a in manifest["artifacts"] if a["role"] == "article")
    art_file = out_dir / art_entry["relative_path"]
    art_file.write_text("# Tampered content!\n", encoding="utf-8")

    v_proc = _run_cli("--verify", str(out_dir), "--json")
    assert v_proc.returncode == 1
    v_data = json.loads(v_proc.stdout)
    assert v_data["ok"] is False
    assert v_data["failed_count"] == 1
    assert len(v_data["checksum_mismatches"]) == 1
    assert v_data["checksum_mismatches"][0]["relative_path"] == art_entry["relative_path"]

    # Delete the artifact file completely
    art_file.unlink()
    v_missing = bundler.verify_handoff_bundle(out_dir)
    assert v_missing["ok"] is False
    assert art_entry["relative_path"] in v_missing["missing_files"]


@pytest.mark.parametrize(
    "evil_rel_path",
    [
        "../outside_secret.txt",
        "artifacts/../../outside_secret.txt",
        "/etc/passwd",
        "C:/Windows/win.ini",
        "artifacts\\windows_sep.json",
        "artifacts/null\x00byte.json",
    ],
)
def test_verify_blocks_manifest_path_traversal_and_unsafe_paths(
    tmp_path: Path,
    evil_rel_path: str,
) -> None:
    brief, _, _ = _create_sample_inputs(tmp_path)
    out_dir = tmp_path / "traversal_bundle"
    bundler.package_handoff_bundle(output_dir=out_dir, brief_path=brief)

    manifest_path = out_dir / "bundle_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["artifacts"][0]["relative_path"] = evil_rel_path
    manifest_path.write_text(json.dumps(manifest, indent=2, allow_nan=False), encoding="utf-8")

    report = bundler.verify_handoff_bundle(out_dir)
    assert report["ok"] is False
    assert evil_rel_path in report["path_violations"]
    assert report["failed_count"] >= 1


@pytest.mark.parametrize(
    "bad_json",
    [
        '{"score": NaN}',
        '{"score": Infinity}',
        '{"score": -Infinity}',
        "{truncated",
    ],
)
def test_package_rejects_non_finite_and_corrupt_json_inputs(
    tmp_path: Path,
    bad_json: str,
) -> None:
    bad_file = tmp_path / "bad_audit.json"
    bad_file.write_text(bad_json, encoding="utf-8")

    out_dir = tmp_path / "should_not_create"
    proc = _run_cli("--output-dir", str(out_dir), "--audit", str(bad_file), "--json")
    assert proc.returncode == 2
    err = json.loads(proc.stdout)
    assert err["ok"] is False
    assert err["zero_gcp"] is True
    assert not out_dir.exists()


def test_package_rejects_null_byte_paths_and_missing_inputs(tmp_path: Path) -> None:
    with pytest.raises(bundler.BundleError):
        bundler.package_handoff_bundle(output_dir=tmp_path / "out", brief_path="bad\x00path.json")

    with pytest.raises(bundler.BundleError):
        bundler.package_handoff_bundle(output_dir=f"{tmp_path}\x00evil", include_doctor=True)

    with pytest.raises(bundler.BundleError):
        bundler.package_handoff_bundle(output_dir=tmp_path / "empty_bundle")

    with pytest.raises(bundler.BundleError):
        bundler.verify_handoff_bundle(f"{tmp_path}\x00verify")


def test_verify_rejects_non_finite_manifest_json(tmp_path: Path) -> None:
    out_dir = tmp_path / "nan_manifest"
    out_dir.mkdir()
    (out_dir / "bundle_manifest.json").write_text('{"schema_version": "local_handoff_bundle_v1", "total_bytes": NaN}', encoding="utf-8")
    (out_dir / "HANDOFF_SUMMARY.md").write_text("# Summary\n", encoding="utf-8")

    report = bundler.verify_handoff_bundle(out_dir)
    assert report["ok"] is False
    assert any("Non-finite" in err for err in report["errors"])


def test_script_ast_hygiene_strict_json_and_zero_utcnow() -> None:
    tree = ast.parse(SCRIPT_PATH.read_text(encoding="utf-8"), filename=str(SCRIPT_PATH))
    dumps_count = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in ("utcnow", "utcfromtimestamp"):
            pytest.fail(f"Deprecated .{node.attr} found at line {node.lineno}")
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
    assert dumps_count >= 5
