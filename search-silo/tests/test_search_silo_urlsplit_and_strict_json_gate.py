"""AST master gate & runtime hardening tests for Search Silo URL parsing and strict JSON (TASK-231 / TASK-234).

Verifies:
1. Strictly ZERO unguarded `urlparse()` / `urlsplit()` calls across ALL `search-silo/search_silo/**/*.py` files.
2. 100% of `json.dumps()` and `json.dump()` calls across ALL 47 `search-silo/search_silo/**/*.py` modules
   (zero exclusions) explicitly enforce `allow_nan=False`.
3. Runtime behavior of `app.py` `do_GET()` on malformed paths (HTTP 400), plus strict
   non-finite float rejection in core & secondary modules (`api.py`, `export_brief.py`,
   `store.py`, `selfcheck.py`, `cloud_vault.py`, `web_auth.py`).

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import ast
import io
import json
from pathlib import Path
from typing import Any

import pytest

from search_silo import api as silo_api
from search_silo import app as silo_app
from search_silo import cloud_vault
from search_silo import export_brief
from search_silo import selfcheck
from search_silo import web_auth
from search_silo.store import Store

SEARCH_SILO_PKG_DIR = Path(__file__).resolve().parents[1] / "search_silo"


def _catches_value_error(handler: ast.ExceptHandler) -> bool:
    if handler.type is None:
        return True
    accepted = {"ValueError", "Exception", "BaseException"}
    if isinstance(handler.type, ast.Name):
        return handler.type.id in accepted
    if isinstance(handler.type, ast.Tuple):
        return any(isinstance(elt, ast.Name) and elt.id in accepted for elt in handler.type.elts)
    return False


def _is_urlparse_or_urlsplit_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name):
        return func.id in ("urlparse", "urlsplit")
    if isinstance(func, ast.Attribute):
        return func.attr in ("urlparse", "urlsplit")
    return False


def _scan_unguarded_urlparse_calls(py_file: Path) -> tuple[int, list[tuple[int, str]]]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    guarded = 0
    unguarded: list[tuple[int, str]] = []

    def visit(node: ast.AST, in_guarded_try: bool) -> None:
        nonlocal guarded
        if isinstance(node, ast.Try):
            catches = any(_catches_value_error(h) for h in node.handlers)
            for stmt in node.body:
                visit(stmt, in_guarded_try or catches)
            for handler in node.handlers:
                visit(handler, in_guarded_try)
            for stmt in node.orelse:
                visit(stmt, in_guarded_try)
            for stmt in node.finalbody:
                visit(stmt, in_guarded_try)
            return

        if _is_urlparse_or_urlsplit_call(node):
            if in_guarded_try:
                guarded += 1
            else:
                name = node.func.id if isinstance(node.func, ast.Name) else node.func.attr  # type: ignore[union-attr]
                unguarded.append((getattr(node, "lineno", 0), name))

        for child in ast.iter_child_nodes(node):
            visit(child, in_guarded_try)

    visit(tree, False)
    return guarded, unguarded


def test_zero_unguarded_urlparse_or_urlsplit_across_all_search_silo_modules() -> None:
    py_files = sorted(SEARCH_SILO_PKG_DIR.rglob("*.py"))
    assert len(py_files) >= 40, f"Expected >=40 search_silo modules, found {len(py_files)}"

    total_guarded = 0
    violations: list[str] = []
    for py_file in py_files:
        guarded, unguarded = _scan_unguarded_urlparse_calls(py_file)
        total_guarded += guarded
        rel = py_file.relative_to(SEARCH_SILO_PKG_DIR).as_posix()
        for lineno, call_name in unguarded:
            violations.append(f"{rel}:{lineno} unguarded {call_name}()")

    assert total_guarded > 0, "Expected at least one guarded urlparse/urlsplit call"
    assert violations == [], "Unguarded urlparse/urlsplit calls found:\n" + "\n".join(violations)


def test_all_search_silo_modules_enforce_allow_nan_false_on_all_json_dumps() -> None:
    py_files = sorted(SEARCH_SILO_PKG_DIR.rglob("*.py"))
    assert len(py_files) >= 47, f"Expected >=47 search_silo modules, found {len(py_files)}"

    total_calls = 0
    violations: list[str] = []

    for py_file in py_files:
        rel = py_file.relative_to(SEARCH_SILO_PKG_DIR).as_posix()
        tree = ast.parse(py_file.read_text(encoding="utf-8-sig"), filename=str(py_file))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if not (isinstance(node.func.value, ast.Name) and node.func.value.id == "json"):
                continue
            if node.func.attr not in ("dumps", "dump"):
                continue
            total_calls += 1
            allow_nan_kw = next((kw for kw in node.keywords if kw.arg == "allow_nan"), None)
            if (
                allow_nan_kw is None
                or not isinstance(allow_nan_kw.value, ast.Constant)
                or allow_nan_kw.value.value is not False
            ):
                violations.append(f"{rel}:{node.lineno} json.{node.func.attr}() missing allow_nan=False")

    assert total_calls >= 42, f"Expected >=42 json.dump(s) calls across all search_silo modules, found {total_calls}"
    assert violations == [], "json.dump(s) calls missing allow_nan=False:\n" + "\n".join(violations)


@pytest.mark.parametrize(
    "bad_path",
    [
        "http://[::1",
        "http://[invalid]/api/state",
        "/ping\x00evil",
        "/ping\r\nX-Injected: 1",
    ],
)
def test_app_handler_do_get_rejects_malformed_path_with_400(bad_path: str) -> None:
    class _DummyApp:
        port = 8081
        token = "test-token"

    handler_cls = silo_app.make_handler(_DummyApp())  # type: ignore[arg-type]
    handler = handler_cls.__new__(handler_cls)
    handler.headers = {"Host": "127.0.0.1:8081"}  # type: ignore[assignment]
    handler.path = bad_path
    handler.command = "GET"
    handler.wfile = io.BytesIO()

    sent: list[tuple[int, Any, str]] = []

    def _capture_send(status: int, body: Any, ctype: str = "text/html; charset=utf-8", **_kw: Any) -> None:
        sent.append((status, body, ctype))

    handler.send = _capture_send  # type: ignore[method-assign]
    handler.do_GET()

    assert len(sent) == 1
    status_code, body, ctype = sent[0]
    assert status_code == 400
    assert ctype == "application/json"
    parsed = json.loads(body)
    assert parsed == {"error": "Malformed request path."}


def test_strict_allow_nan_false_runtime_rejects_non_finite_floats(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        silo_api._safe_json_for_script({"score": float("nan")})

    with pytest.raises(ValueError):
        export_brief.canonical_json_bytes({"score": float("inf")})

    store = Store(str(tmp_path / "strict_json.db"))
    try:
        with pytest.raises(ValueError):
            store.save_audit(
                {
                    "url": "https://example.com/",
                    "domain": "example.com",
                    "status": "ok",
                    "bad_float": float("nan"),
                }
            )
    finally:
        store.close()

    # selfcheck._sample catches ValueError and falls back safely to str(value)
    sample = selfcheck._sample({"metric": float("nan")}, [])
    assert isinstance(sample, str) and "metric" in sample

    # Secondary modules (cloud_vault, web_auth) also reject non-finite floats strictly
    with pytest.raises(ValueError):
        cloud_vault.encrypt_value({"bad": float("nan")})

    with pytest.raises(ValueError):
        cloud_vault._sign_state({"exp": float("inf")})

    with pytest.raises(ValueError):
        web_auth._sign({"exp": float("nan")})
