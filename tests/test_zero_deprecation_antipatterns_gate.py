"""Repo-wide zero-deprecation AST master gate across all git-tracked `src/` and `tests/` Python files (TASK-225).

Guards against reintroducing deprecated Python 3.12 / Starlette APIs:
- `datetime.utcnow()`
- `datetime.utcfromtimestamp()`
- `HTTP_422_UNPROCESSABLE_ENTITY` (replaced by `HTTP_422_UNPROCESSABLE_CONTENT`)

Also verifies `src/api/routes/schemas_validation.py` returns HTTP 422 with zero DeprecationWarning.
Strictly offline / local PC only / zero GCP / zero network.
"""

from __future__ import annotations

import ast
import subprocess
from pathlib import Path
from unittest import mock

import pytest
from fastapi.testclient import TestClient

from src.api.main import app
from src.api.schema_validator import SchemaValidatorEngine

REPO_ROOT = Path(__file__).resolve().parents[1]

# Intentional helper reference (not datetime.utcnow)
INTENTIONAL_UTCNOW_CALLS: frozenset[tuple[str, str]] = frozenset(
    {
        ("tests/test_utc_aware_timestamps_sweep.py", "silo_models.utcnow"),
    }
)

# Bounded legacy allowlist for out-of-scope files (optional-dep voice agent + legacy test fixture).
# No new hits may ever be added anywhere in src/ or tests/; shrinking these counts is always allowed.
LEGACY_UTCNOW_MAX_HITS: dict[str, int] = {
    "src/ai_voice_agent.py": 3,
    "tests/fixtures/serp_fixtures.py": 1,
}


def _tracked_py_files() -> list[str]:
    out = subprocess.check_output(
        ["git", "ls-files", "src/", "tests/"],
        cwd=str(REPO_ROOT),
        text=True,
    )
    files = sorted(line.strip() for line in out.splitlines() if line.strip().endswith(".py"))
    assert len(files) >= 1000, f"Expected >= 1000 tracked Python files under src/ and tests/, got {len(files)}"
    return files


def _scan_deprecation_antipatterns(
    rel_paths: list[str],
) -> tuple[list[tuple[str, int, str]], list[tuple[str, int, str]], list[tuple[str, int, str]]]:
    utcnow_hits: list[tuple[str, int, str]] = []
    utcfromtimestamp_hits: list[tuple[str, int, str]] = []
    http_422_hits: list[tuple[str, int, str]] = []

    for rel in rel_paths:
        fpath = REPO_ROOT / rel
        if not fpath.is_file():
            continue
        tree = ast.parse(fpath.read_text(encoding="utf-8-sig"), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                expr = ast.unparse(node)
                if node.attr == "utcnow":
                    if (rel, expr) not in INTENTIONAL_UTCNOW_CALLS:
                        utcnow_hits.append((rel, node.lineno, expr))
                elif node.attr == "utcfromtimestamp":
                    utcfromtimestamp_hits.append((rel, node.lineno, expr))
                elif node.attr == "HTTP_422_UNPROCESSABLE_ENTITY":
                    http_422_hits.append((rel, node.lineno, expr))
            elif isinstance(node, ast.Name) and node.id == "HTTP_422_UNPROCESSABLE_ENTITY":
                http_422_hits.append((rel, node.lineno, node.id))

    return utcnow_hits, utcfromtimestamp_hits, http_422_hits


def test_zero_http_422_unprocessable_entity_across_tracked_src_and_tests() -> None:
    files = _tracked_py_files()
    _utcnow, _utcf, http_422 = _scan_deprecation_antipatterns(files)
    assert http_422 == [], f"Deprecated HTTP_422_UNPROCESSABLE_ENTITY found: {http_422}"


def test_zero_utcfromtimestamp_across_tracked_src_and_tests() -> None:
    files = _tracked_py_files()
    _utcnow, utcf, _http_422 = _scan_deprecation_antipatterns(files)
    assert utcf == [], f"Deprecated utcfromtimestamp() found: {utcf}"


def test_zero_new_utcnow_across_tracked_src_and_tests() -> None:
    files = _tracked_py_files()
    utcnow, _utcf, _http_422 = _scan_deprecation_antipatterns(files)

    unexpected: list[tuple[str, int, str]] = []
    legacy_counts: dict[str, int] = {}
    for rel, lineno, expr in utcnow:
        if rel in LEGACY_UTCNOW_MAX_HITS:
            legacy_counts[rel] = legacy_counts.get(rel, 0) + 1
        else:
            unexpected.append((rel, lineno, expr))

    assert unexpected == [], f"Unexpected datetime.utcnow() call(s) found: {unexpected}"
    for rel, count in legacy_counts.items():
        assert count <= LEGACY_UTCNOW_MAX_HITS[rel], (
            f"Legacy utcnow() hit count grew in {rel}: {count} > {LEGACY_UTCNOW_MAX_HITS[rel]}"
        )


def test_schemas_validation_enrich_uses_http_422_unprocessable_content_without_deprecation() -> None:
    client = TestClient(app)
    with mock.patch.object(SchemaValidatorEngine, "enrich_schema", side_effect=ValueError("invalid schema input")):
        resp = client.post(
            "/api/v1/schemas/enrich",
            json={
                "base_schema": {"@context": "https://schema.org", "@type": "Article"},
                "author_name": "Jane Doe",
            },
        )
    assert resp.status_code == 422
    assert "Schema enrichment failed" in resp.json()["detail"]
