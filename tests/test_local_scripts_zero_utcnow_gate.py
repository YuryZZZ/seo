"""AST regression gate enforcing zero SyntaxError, utcnow, 422 deprecation, and unguarded urlparse across committed scripts & Search Silo (TASK-227 / TASK-232).

Verifies with ZERO legacy allowlist exemptions:
1. All 5 core local operator scripts under `scripts/` (`local_doctor.py`,
   `run_local_test_suite.py`, `local_bridge_e2e.py`, `run_local_stack.py`,
   `validate_costs_contracts_outputs.py`) parse cleanly and contain:
     - 0 `datetime.utcnow()` / `datetime.utcfromtimestamp()` calls
     - 0 `HTTP_422_UNPROCESSABLE_ENTITY` references
   and `scripts/run_local_stack.py` enforces `allow_nan=False` on all `json.dumps(...)` calls.
2. ALL git-tracked `scripts/**/*.py` files (50+ files, zero exclusions) parse cleanly
   with 0 `SyntaxError`, 0 `datetime.utcnow()`, 0 `datetime.utcfromtimestamp()`,
   0 `HTTP_422_UNPROCESSABLE_ENTITY`, and 0 unguarded `urlparse()` / `urlsplit()` calls.
3. `_validate_base_url()` in `scripts/build_full_scale_cost_contracts.py` and
   `scripts/generate_costs_contracts_drafts.py` cleanly rejects malformed IPv6 and
   invalid/out-of-range ports with `ValueError`.
4. All git-tracked `search-silo/search_silo/**/*.py` modules parse cleanly and
   contain 0 `datetime.utcnow()`, 0 `datetime.utcfromtimestamp()`, and
   0 `HTTP_422_UNPROCESSABLE_ENTITY` references.

Zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import ast
import importlib.util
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


def _catches_value_or_exception(handler: ast.ExceptHandler) -> bool:
    if handler.type is None:
        return True
    names: list[str] = []
    if isinstance(handler.type, ast.Name):
        names.append(handler.type.id)
    elif isinstance(handler.type, ast.Tuple):
        for elt in handler.type.elts:
            if isinstance(elt, ast.Name):
                names.append(elt.id)
            elif isinstance(elt, ast.Attribute):
                names.append(elt.attr)
    elif isinstance(handler.type, ast.Attribute):
        names.append(handler.type.attr)
    return any(n in ("ValueError", "Exception", "BaseException") for n in names)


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


def _scan_unguarded_urlparse(path: Path) -> list[tuple[int, str]]:
    """Return (lineno, fn_name) for any urlparse/urlsplit call outside a ValueError/Exception try block."""
    source = path.read_text(encoding="utf-8", errors="replace")
    tree = ast.parse(source, filename=str(path))
    unguarded: list[tuple[int, str]] = []

    def _walk(node: ast.AST, in_guarded_try: bool) -> None:
        if isinstance(node, ast.Try):
            guarded = in_guarded_try or any(_catches_value_or_exception(h) for h in node.handlers)
            for stmt in node.body:
                _walk(stmt, guarded)
            for handler in node.handlers:
                _walk(handler, in_guarded_try)
            for stmt in node.orelse:
                _walk(stmt, in_guarded_try)
            for stmt in node.finalbody:
                _walk(stmt, in_guarded_try)
            return

        if isinstance(node, ast.Call):
            fn = node.func
            fn_name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
            if fn_name in ("urlparse", "urlsplit") and not in_guarded_try:
                unguarded.append((node.lineno, fn_name))

        for child in ast.iter_child_nodes(node):
            _walk(child, in_guarded_try)

    _walk(tree, False)
    return sorted(set(unguarded))


@pytest.mark.parametrize("rel_path", CORE_LOCAL_OPERATOR_SCRIPTS)
def test_core_local_operator_scripts_have_zero_utcnow_and_422_deprecations(rel_path: str) -> None:
    path = REPO_ROOT / rel_path
    assert path.is_file(), f"Missing core local operator script: {rel_path}"

    dt_hits, http422_hits = _scan_deprecations(path)
    assert dt_hits == [], f"Deprecated UTC call(s) in {rel_path}: {dt_hits}"
    assert http422_hits == [], f"Deprecated HTTP_422_UNPROCESSABLE_ENTITY in {rel_path}: {http422_hits}"


def test_all_git_tracked_scripts_have_zero_syntax_errors_utcnow_422_and_unguarded_urlparse() -> None:
    tracked = _git_tracked_py_files("scripts/")
    assert len(tracked) >= 50

    syntax_errors: list[str] = []
    dt_failures: list[str] = []
    http422_failures: list[str] = []
    url_failures: list[str] = []

    for path in tracked:
        rel = path.relative_to(REPO_ROOT).as_posix()
        try:
            dt_hits, http422_hits = _scan_deprecations(path)
            unguarded_urls = _scan_unguarded_urlparse(path)
        except SyntaxError as exc:
            syntax_errors.append(f"{rel}:L{exc.lineno}: {exc.msg}")
            continue

        if dt_hits:
            dt_failures.append(f"{rel}: {dt_hits}")
        if http422_hits:
            http422_failures.append(f"{rel}: {http422_hits}")
        if unguarded_urls:
            url_failures.append(f"{rel}: {unguarded_urls}")

    assert not syntax_errors, f"SyntaxError in scripts/: {syntax_errors}"
    assert not dt_failures, f"Deprecated utcnow/utcfromtimestamp in scripts/: {dt_failures}"
    assert not http422_failures, f"Deprecated HTTP_422_UNPROCESSABLE_ENTITY in scripts/: {http422_failures}"
    assert not url_failures, f"Unguarded urlparse/urlsplit in scripts/: {url_failures}"


def test_run_local_stack_enforces_allow_nan_false_on_all_json_dumps() -> None:
    path = REPO_ROOT / "scripts" / "run_local_stack.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    dumps_calls = 0
    missing_allow_nan: list[int] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "dumps"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "json"
        ):
            dumps_calls += 1
            has_strict = any(
                kw.arg == "allow_nan" and isinstance(kw.value, ast.Constant) and kw.value.value is False
                for kw in node.keywords
            )
            if not has_strict:
                missing_allow_nan.append(node.lineno)

    assert dumps_calls >= 2
    assert missing_allow_nan == [], f"json.dumps without allow_nan=False in run_local_stack.py: {missing_allow_nan}"


@pytest.mark.parametrize(
    "script_rel",
    [
        "scripts/build_full_scale_cost_contracts.py",
        "scripts/generate_costs_contracts_drafts.py",
    ],
)
@pytest.mark.parametrize(
    "bad_url",
    [
        "http://[::1",
        "https://example.com:99999",
        "https://example.com:abc",
        "https://:8080/path",
        "",
    ],
)
def test_cost_contracts_scripts_validate_base_url_rejects_malformed_urls(
    script_rel: str,
    bad_url: str,
) -> None:
    path = REPO_ROOT / script_rel
    spec = importlib.util.spec_from_file_location(path.stem + "_gate_mod", path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    with pytest.raises(ValueError):
        mod._validate_base_url(bad_url)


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
