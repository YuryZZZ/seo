"""Global AST Master Gate: Zero unguarded urlparse()/urlsplit() across tracked src/**/*.py (TASK-224).

Scans every git-tracked Python file under ``src/`` via ``git ls-files src/`` and verifies
that every ``urlparse(...)`` and ``urlsplit(...)`` call is guarded inside a ``try`` block
catching ``ValueError`` / ``Exception`` / ``BaseException`` (or bare ``except:``) so
malformed IPv6 URLs (``http://[::1``) and invalid ports cannot cause unhandled crashes.

Strict Wave 18 ratchet:
- 0 unguarded calls across ALL git-tracked non-API ``src/**/*.py`` files
- 0 unguarded calls across ALL ``src/api/*_engine.py`` and ``src/api/routes/*.py`` files
- 0 NEW unguarded calls anywhere in all 800+ git-tracked ``src/**/*.py`` files; only 2
  pre-existing legacy infrastructure sites (``src/api/main.py:_resolve_local_service_url``
  and ``src/api/webhooks.py:validate_webhook_url``) are temporarily allowlisted for Wave 19
  cleanup so this gate stays green without editing files outside TASK-224's owned scope.

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import ast
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]

# Pre-existing legacy API infrastructure sites queued for Wave 19 cleanup
# (not editable inside TASK-224's single-file scope). Shrink to empty once fixed!
LEGACY_API_INFRA_ALLOWLIST: frozenset[Tuple[str, str]] = frozenset(
    {
        ("src/api/main.py", "_resolve_local_service_url"),
        ("src/api/webhooks.py", "validate_webhook_url"),
    }
)


@dataclass(frozen=True)
class UrlParseCallSite:
    rel_path: str
    lineno: int
    func_name: str
    call_name: str
    guarded: bool


def _catches_value_error(handler: ast.ExceptHandler) -> bool:
    if handler.type is None:
        return True
    if isinstance(handler.type, ast.Name):
        return handler.type.id in ("ValueError", "Exception", "BaseException")
    if isinstance(handler.type, ast.Tuple):
        return any(
            isinstance(elt, ast.Name) and elt.id in ("ValueError", "Exception", "BaseException")
            for elt in handler.type.elts
        )
    return False


def _scan_ast_for_urlparse_calls(
    tree: ast.AST,
    rel_path: str,
) -> List[UrlParseCallSite]:
    sites: List[UrlParseCallSite] = []

    def _visit(node: ast.AST, in_guarded_try: bool, enclosing_func: str) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            next_func = node.name
            for child in ast.iter_child_nodes(node):
                _visit(child, in_guarded_try, next_func)
            return

        if isinstance(node, ast.Try):
            catches_val = any(_catches_value_error(h) for h in node.handlers)
            for child in node.body:
                _visit(child, in_guarded_try or catches_val, enclosing_func)
            for handler in node.handlers:
                for child in handler.body:
                    _visit(child, in_guarded_try, enclosing_func)
            for child in node.orelse + node.finalbody:
                _visit(child, in_guarded_try, enclosing_func)
            return

        if isinstance(node, ast.Call):
            fn = node.func
            call_name = (
                fn.id
                if isinstance(fn, ast.Name)
                else (fn.attr if isinstance(fn, ast.Attribute) else "")
            )
            if call_name in ("urlparse", "urlsplit"):
                sites.append(
                    UrlParseCallSite(
                        rel_path=rel_path,
                        lineno=node.lineno,
                        func_name=enclosing_func,
                        call_name=call_name,
                        guarded=in_guarded_try,
                    )
                )

        for child in ast.iter_child_nodes(node):
            _visit(child, in_guarded_try, enclosing_func)

    _visit(tree, False, "<module>")
    return sites


def _list_tracked_src_python_files() -> List[str]:
    proc = subprocess.run(
        ["git", "ls-files", "src/"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    return sorted(
        rel.replace("\\", "/")
        for rel in proc.stdout.splitlines()
        if rel.endswith(".py") and (REPO_ROOT / rel).is_file()
    )


def _scan_all_tracked_src_files() -> Tuple[int, List[UrlParseCallSite]]:
    tracked_files = _list_tracked_src_python_files()
    all_sites: List[UrlParseCallSite] = []
    for rel in tracked_files:
        source = (REPO_ROOT / rel).read_text(encoding="utf-8-sig")
        tree = ast.parse(source, filename=rel)
        all_sites.extend(_scan_ast_for_urlparse_calls(tree, rel))
    return len(tracked_files), all_sites


class TestSrcZeroUnguardedUrlparseGate:
    def test_ast_scanner_self_check(self) -> None:
        bad_code = (
            "from urllib.parse import urlparse, urlsplit\n"
            "def f(u):\n"
            "    a = urlparse(u)\n"
            "    b = urlsplit(u)\n"
            "    return a, b\n"
        )
        bad_sites = _scan_ast_for_urlparse_calls(ast.parse(bad_code), "synthetic_bad.py")
        assert len(bad_sites) == 2
        assert all(not s.guarded for s in bad_sites)
        assert {s.func_name for s in bad_sites} == {"f"}

        good_code = (
            "import urllib.parse\n"
            "def g(u):\n"
            "    try:\n"
            "        a = urllib.parse.urlparse(u)\n"
            "    except ValueError:\n"
            "        a = None\n"
            "    try:\n"
            "        b = urllib.parse.urlsplit(u)\n"
            "    except (TypeError, ValueError):\n"
            "        b = None\n"
            "    return a, b\n"
        )
        good_sites = _scan_ast_for_urlparse_calls(ast.parse(good_code), "synthetic_good.py")
        assert len(good_sites) == 2
        assert all(s.guarded for s in good_sites)

    def test_all_non_api_src_modules_have_zero_unguarded_urlparse_or_urlsplit(self) -> None:
        file_count, sites = _scan_all_tracked_src_files()
        assert file_count >= 500, f"Expected full tracked src/ tree, only scanned {file_count}"

        non_api_unguarded = [
            f"{s.rel_path}:{s.lineno} ({s.func_name} -> {s.call_name})"
            for s in sites
            if not s.rel_path.startswith("src/api/") and not s.guarded
        ]
        assert not non_api_unguarded, (
            f"Found unguarded urlparse/urlsplit in non-API src/ modules: {non_api_unguarded}"
        )

    def test_all_api_engines_and_routes_have_zero_unguarded_urlparse_or_urlsplit(self) -> None:
        _file_count, sites = _scan_all_tracked_src_files()
        api_engine_or_route_unguarded = [
            f"{s.rel_path}:{s.lineno} ({s.func_name} -> {s.call_name})"
            for s in sites
            if (
                s.rel_path.startswith("src/api/routes/")
                or (s.rel_path.startswith("src/api/") and s.rel_path.endswith("_engine.py"))
            )
            and not s.guarded
        ]
        assert not api_engine_or_route_unguarded, (
            f"Found unguarded urlparse/urlsplit in src/api engines/routes: {api_engine_or_route_unguarded}"
        )

    def test_global_tracked_src_zero_unguarded_ratchet(self) -> None:
        file_count, sites = _scan_all_tracked_src_files()
        assert file_count >= 500

        guarded_sites = [s for s in sites if s.guarded]
        assert len(guarded_sites) >= 45, (
            f"Expected >= 45 guarded urlparse/urlsplit sites across src/, found {len(guarded_sites)}"
        )

        unexpected_unguarded = [
            f"{s.rel_path}:{s.lineno} ({s.func_name} -> {s.call_name})"
            for s in sites
            if not s.guarded and (s.rel_path, s.func_name) not in LEGACY_API_INFRA_ALLOWLIST
        ]
        assert not unexpected_unguarded, (
            f"Unexpected unguarded urlparse/urlsplit sites in src/: {unexpected_unguarded}"
        )
