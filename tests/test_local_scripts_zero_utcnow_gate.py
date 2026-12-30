"""AST regression gate enforcing zero deprecated utcnow/422 antipatterns across committed scripts & Search Silo (TASK-227).

Verifies:
1. All 5 core local operator scripts under `scripts/` (`local_doctor.py`,
   `run_local_test_suite.py`, `local_bridge_e2e.py`, `run_local_stack.py`,
   `validate_costs_contracts_outputs.py`) parse cleanly and contain:
     - 0 `datetime.utcnow()` / `datetime.utcfromtimestamp()` calls
     - 0 `HTTP_422_UNPROCESSABLE_ENTITY` references
2. Every other git-tracked `scripts/**/*.py` file (outside the 2 explicit legacy
   exemptions tracked for Wave 19 cleanup: `scripts/generate_tania_ad_campaign.py`
   and `scripts/coverage_report.py`) also parses cleanly and has 0 `utcnow()`,
   0 `utcfromtimestamp()`, and 0 `HTTP_422_UNPROCESSABLE_ENTITY` references.
3. All git-tracked `search-silo/search_silo/**/*.py` modules parse cleanly and
   contain 0 `datetime.utcnow()`, 0 `datetime.utcfromtimestamp()`, and
   0 `HTTP_422_UNPROCESSABLE_ENTITY` references.

Zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import ast
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

CORE_LOCAL_OPERATOR_SCRIPTS: tuple[str, ...] = (
    "scripts/local_doctor.py",
    "scripts/run_local_test_suite.py",
    "scripts/local_bridge_e2e.py",
    "scripts/run_local_stack.py",
    "scripts/validate_costs_contracts_outputs.py",
)

# Explicit Wave 19 legacy exemptions in scripts/ (cannot grow; shrinking passes).
LEGACY_SCRIPTS_UTCNOW_ALLOWLIST: frozenset[str] = frozenset(
    {
        "scripts/generate_tania_ad_campaign.py",
    }
)
LEGACY_SCRIPTS_SYNTAX_ALLOWLIST: frozenset[str] = frozenset(
    {
        "scripts/coverage_report.py",
    }
)


def _git_tracked_py_files(prefix: str) -> list[Path]:
    out = subprocess.check_output(
        ["git", "ls-files", prefix],
        cwd=str(REPO_ROOT),
        text=True,
    )
    return [
        REPO_ROOT / line.strip()
        for line in out.splitlines()
        if line.strip().endswith(".py") and (REPO_ROOT / line.strip()).is_file()
    ]


def _scan_deprecations(path: Path) -> tuple[list[tuple[int, str]], list[int]]:
    """Return (datetime_deprecation_hits, http422_entity_hits) for a Python file."""
    source = path.read_text(encoding="utf-8", errors="replace")
    tree = ast.parse(source, filename=str(path))

    dt_hits: list[tuple[int, str]] = []
    http422_hits: list[int] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in ("utcnow", "utcfromtimestamp"):
            # Search Silo defines its own timezone-aware `search_silo.models.utcnow()` helper.
            if isinstance(node.value, ast.Name) and node.value.id in ("models", "silo_models"):
                continue
            dt_hits.append((node.lineno, f".{node.attr}"))
        elif isinstance(node, ast.Attribute) and node.attr == "HTTP_422_UNPROCESSABLE_ENTITY":
            http422_hits.append(node.lineno)
        elif isinstance(node, ast.Name) and node.id == "HTTP_422_UNPROCESSABLE_ENTITY":
            http422_hits.append(node.lineno)

    return sorted(set(dt_hits)), sorted(set(http422_hits))


@pytest.mark.parametrize("rel_path", CORE_LOCAL_OPERATOR_SCRIPTS)
def test_core_local_operator_scripts_have_zero_utcnow_and_422_deprecations(rel_path: str) -> None:
    path = REPO_ROOT / rel_path
    assert path.is_file(), f"Missing core local operator script: {rel_path}"

    dt_hits, http422_hits = _scan_deprecations(path)
    assert dt_hits == [], f"Deprecated UTC call(s) in {rel_path}: {dt_hits}"
    assert http422_hits == [], f"Deprecated HTTP_422_UNPROCESSABLE_ENTITY in {rel_path}: {http422_hits}"


def test_all_git_tracked_scripts_enforce_zero_new_utcnow_and_422_deprecations() -> None:
    tracked = _git_tracked_py_files("scripts/")
    assert len(tracked) >= len(CORE_LOCAL_OPERATOR_SCRIPTS)

    unexpected_syntax_errors: list[str] = []
    unexpected_dt_hits: list[str] = []
    unexpected_422_hits: list[str] = []

    for path in tracked:
        rel = path.relative_to(REPO_ROOT).as_posix()
        try:
            dt_hits, http422_hits = _scan_deprecations(path)
        except SyntaxError as exc:
            if rel not in LEGACY_SCRIPTS_SYNTAX_ALLOWLIST:
                unexpected_syntax_errors.append(f"{rel}:L{exc.lineno}: {exc.msg}")
            continue

        if dt_hits and rel not in LEGACY_SCRIPTS_UTCNOW_ALLOWLIST:
            unexpected_dt_hits.append(f"{rel}: {dt_hits}")
        if http422_hits:
            unexpected_422_hits.append(f"{rel}: {http422_hits}")

    assert not unexpected_syntax_errors, f"Unexpected SyntaxError in scripts/: {unexpected_syntax_errors}"
    assert not unexpected_dt_hits, f"Unexpected utcnow/utcfromtimestamp in scripts/: {unexpected_dt_hits}"
    assert not unexpected_422_hits, f"Unexpected HTTP_422_UNPROCESSABLE_ENTITY in scripts/: {unexpected_422_hits}"


def test_all_git_tracked_search_silo_modules_have_zero_utcnow_and_422_deprecations() -> None:
    tracked = _git_tracked_py_files("search-silo/search_silo/")
    assert len(tracked) >= 40

    dt_failures: list[str] = []
    http422_failures: list[str] = []

    for path in tracked:
        rel = path.relative_to(REPO_ROOT).as_posix()
        dt_hits, http422_hits = _scan_deprecations(path)
        if dt_hits:
            dt_failures.append(f"{rel}: {dt_hits}")
        if http422_hits:
            http422_failures.append(f"{rel}: {http422_hits}")

    assert not dt_failures, f"Deprecated UTC call(s) in search-silo/search_silo/: {dt_failures}"
    assert not http422_failures, f"Deprecated HTTP_422_UNPROCESSABLE_ENTITY in search-silo/search_silo/: {http422_failures}"
