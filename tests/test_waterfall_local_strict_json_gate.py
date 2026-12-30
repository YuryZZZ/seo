"""AST master gate for Waterfall local scripts & Waterfall Contracts scripts (TASK-238).

Scans all 13 git-tracked local Waterfall scripts under
`waterfall-content-os/waterfall-content-os/scripts/` (`local_*.py` and `run_local_*.py`,
including `run_local_waterfall_server.py`) plus all 4 git-tracked
`waterfall-contracts/scripts/*.py` files, enforcing:
  1. Strictly 0 `SyntaxError` across all scanned scripts.
  2. Strictly 0 `datetime.utcnow()` / `datetime.utcfromtimestamp()` and
     0 `HTTP_422_UNPROCESSABLE_ENTITY` across all scanned scripts.
  3. Strictly 0 unguarded `urlparse()` / `urlsplit()` calls across all scanned scripts
     (verifying >= 9 guarded URL parse call sites remain in local Waterfall scripts).
  4. Strict `allow_nan=False` on every `json.dump()` / `json.dumps()` call across all
     already-hardened local Waterfall scripts (0 allowed violations), with a tight
     non-growing per-file cap on the 7 remaining local Waterfall scripts (21 total sites)
     and 2 Waterfall Contracts scripts (4 total sites) tracked for Wave 21 cleanup.

Zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import ast
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
WATERFALL_SCRIPTS_PREFIX = "waterfall-content-os/waterfall-content-os/scripts/"
CONTRACTS_SCRIPTS_PREFIX = "waterfall-contracts/scripts/"

REQUIRED_LOCAL_WATERFALL_SCRIPTS: tuple[str, ...] = (
    "local_cms_exporter.py",
    "local_env_loader.py",
    "local_generate_article.py",
    "local_graph_endpoints.py",
    "local_llm_router.py",
    "local_quality_benchmark.py",
    "local_smoke_demo.py",
    "local_state_store.py",
    "local_studio_ui.py",
    "run_local_all_graphs_smoke.py",
    "run_local_council_graph.py",
    "run_local_langflow_article_graph.py",
    "run_local_waterfall_server.py",
)

# Tight Wave 21 ratchet caps for remaining json.dump(s) calls lacking allow_nan=False.
# Shrinking toward 0 always passes; adding any new non-strict call fails the gate.
LEGACY_WATERFALL_NON_STRICT_JSON_CAPS: dict[str, int] = {
    "local_cms_exporter.py": 1,               # L135
    "local_state_store.py": 6,                # L211, 219, 241, 332, 351, 580
    "local_studio_ui.py": 2,                  # L3168, 3169
    "run_local_all_graphs_smoke.py": 2,       # L143, 192
    "run_local_council_graph.py": 3,          # L227, 356, 433
    "run_local_langflow_article_graph.py": 6, # L336, 337, 338, 339, 340, 482
    "run_local_waterfall_server.py": 1,       # L306
}

LEGACY_CONTRACTS_NON_STRICT_JSON_CAPS: dict[str, int] = {
    "contract_report.py": 2,    # L237, 717
    "validate_contracts.py": 2, # L457, 643
}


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


def _local_waterfall_scripts() -> list[Path]:
    return [
        p
        for p in _git_tracked_py_files(WATERFALL_SCRIPTS_PREFIX)
        if p.name.startswith("local_") or p.name.startswith("run_local_")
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


def _audit_python_file(path: Path) -> dict[str, list[tuple[int, str]]]:
    source = path.read_text(encoding="utf-8", errors="replace")
    tree = ast.parse(source, filename=str(path))

    utcnow_hits: list[tuple[int, str]] = []
    http422_hits: list[tuple[int, str]] = []
    unguarded_urls: list[tuple[int, str]] = []
    guarded_urls: list[tuple[int, str]] = []
    non_strict_json: list[tuple[int, str]] = []
    strict_json: list[tuple[int, str]] = []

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

        if isinstance(node, ast.Attribute) and node.attr in ("utcnow", "utcfromtimestamp"):
            utcnow_hits.append((node.lineno, f".{node.attr}"))
        if (isinstance(node, ast.Attribute) and node.attr == "HTTP_422_UNPROCESSABLE_ENTITY") or (
            isinstance(node, ast.Name) and node.id == "HTTP_422_UNPROCESSABLE_ENTITY"
        ):
            http422_hits.append((node.lineno, "HTTP_422_UNPROCESSABLE_ENTITY"))

        if isinstance(node, ast.Call):
            fn = node.func
            fn_name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
            if fn_name in ("urlparse", "urlsplit"):
                (guarded_urls if in_guarded_try else unguarded_urls).append((node.lineno, fn_name))
            if (
                fn_name in ("dump", "dumps")
                and isinstance(fn, ast.Attribute)
                and isinstance(fn.value, ast.Name)
                and fn.value.id == "json"
            ):
                has_allow_nan_false = any(
                    kw.arg == "allow_nan" and isinstance(kw.value, ast.Constant) and kw.value.value is False
                    for kw in node.keywords
                )
                target = strict_json if has_allow_nan_false else non_strict_json
                target.append((node.lineno, f"json.{fn_name}"))

        for child in ast.iter_child_nodes(node):
            _walk(child, in_guarded_try)

    _walk(tree, False)
    return {
        "utcnow": sorted(set(utcnow_hits)),
        "http422": sorted(set(http422_hits)),
        "unguarded_url": sorted(set(unguarded_urls)),
        "guarded_url": sorted(set(guarded_urls)),
        "non_strict_json": sorted(set(non_strict_json)),
        "strict_json": sorted(set(strict_json)),
    }


def test_all_committed_local_waterfall_scripts_present_and_parseable() -> None:
    scripts = _local_waterfall_scripts()
    names = {p.name for p in scripts}
    missing = set(REQUIRED_LOCAL_WATERFALL_SCRIPTS) - names
    assert not missing, f"Missing expected local Waterfall scripts: {sorted(missing)}"
    assert len(scripts) >= len(REQUIRED_LOCAL_WATERFALL_SCRIPTS)


def test_local_waterfall_scripts_zero_utcnow_422_and_unguarded_urlparse() -> None:
    scripts = _local_waterfall_scripts()
    utcnow_failures: list[str] = []
    http422_failures: list[str] = []
    url_failures: list[str] = []
    total_guarded_urls = 0

    for path in scripts:
        res = _audit_python_file(path)
        total_guarded_urls += len(res["guarded_url"])
        if res["utcnow"]:
            utcnow_failures.append(f"{path.name}: {res['utcnow']}")
        if res["http422"]:
            http422_failures.append(f"{path.name}: {res['http422']}")
        if res["unguarded_url"]:
            url_failures.append(f"{path.name}: {res['unguarded_url']}")

    assert not utcnow_failures, f"Deprecated utcnow/utcfromtimestamp in Waterfall local scripts: {utcnow_failures}"
    assert not http422_failures, f"Deprecated HTTP_422_UNPROCESSABLE_ENTITY in Waterfall local scripts: {http422_failures}"
    assert not url_failures, f"Unguarded urlparse/urlsplit in Waterfall local scripts: {url_failures}"
    assert total_guarded_urls >= 9, f"Expected >= 9 guarded urlparse/urlsplit sites, observed {total_guarded_urls}"


def test_local_waterfall_scripts_strict_json_allow_nan_ratchet() -> None:
    scripts = _local_waterfall_scripts()
    violations: list[str] = []
    total_strict = 0

    for path in scripts:
        res = _audit_python_file(path)
        total_strict += len(res["strict_json"])
        cap = LEGACY_WATERFALL_NON_STRICT_JSON_CAPS.get(path.name, 0)
        actual = len(res["non_strict_json"])
        if actual > cap:
            violations.append(
                f"{path.name}: found {actual} json.dump(s) without allow_nan=False "
                f"(cap={cap}, lines={res['non_strict_json']})"
            )

    assert not violations, "Non-strict json.dump(s) regression in local Waterfall scripts:\n" + "\n".join(violations)
    assert total_strict >= 22, f"Expected >= 22 strict allow_nan=False json calls, observed {total_strict}"


def test_waterfall_contracts_scripts_zero_utcnow_unguarded_url_and_strict_json_ratchet() -> None:
    scripts = _git_tracked_py_files(CONTRACTS_SCRIPTS_PREFIX)
    assert len(scripts) >= 4

    failures: list[str] = []
    for path in scripts:
        res = _audit_python_file(path)
        if res["utcnow"]:
            failures.append(f"{path.name} utcnow: {res['utcnow']}")
        if res["http422"]:
            failures.append(f"{path.name} 422: {res['http422']}")
        if res["unguarded_url"]:
            failures.append(f"{path.name} unguarded_url: {res['unguarded_url']}")
        cap = LEGACY_CONTRACTS_NON_STRICT_JSON_CAPS.get(path.name, 0)
        if len(res["non_strict_json"]) > cap:
            failures.append(
                f"{path.name} non_strict_json={len(res['non_strict_json'])} > cap={cap}: {res['non_strict_json']}"
            )

    assert not failures, "Waterfall Contracts script audit failures:\n" + "\n".join(failures)
