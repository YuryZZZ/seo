"""Global AST Master Gate: Absolute ZERO unguarded urlparse()/urlsplit() across src/**/*.py (TASK-224 / TASK-229).

Scans every git-tracked Python file under ``src/`` via ``git ls-files src/`` and verifies
that EVERY ``urlparse(...)`` and ``urlsplit(...)`` call (zero exclusions across all 819+
files) is guarded inside a ``try`` block catching ``ValueError`` / ``Exception`` /
``BaseException`` (or bare ``except:``) so malformed IPv6 URLs (``http://[::1``) and
invalid ports cannot cause unhandled crashes anywhere in ``src/``.

Also verifies malformed IPv6/port/control-char handling on the final 2 hardened API
infrastructure helpers (``src/api/main.py:_resolve_local_service_url`` and
``src/api/webhooks.py:validate_webhook_url``).

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import ast
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple

import pytest

from src.api.main import _resolve_local_service_url
from src.api.webhooks import WebhookURLError, validate_webhook_url

REPO_ROOT = Path(__file__).resolve().parents[1]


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

    def test_global_tracked_src_has_absolute_zero_unguarded_urlparse_or_urlsplit(self) -> None:
        file_count, sites = _scan_all_tracked_src_files()
        assert file_count >= 500, f"Expected full tracked src/ tree, only scanned {file_count}"

        guarded_sites = [s for s in sites if s.guarded]
        assert len(guarded_sites) >= 49, (
            f"Expected >= 49 guarded urlparse/urlsplit sites across src/, found {len(guarded_sites)}"
        )

        unguarded = [
            f"{s.rel_path}:{s.lineno} ({s.func_name} -> {s.call_name})"
            for s in sites
            if not s.guarded
        ]
        assert not unguarded, (
            f"Found unguarded urlparse/urlsplit calls across tracked src/ ({len(unguarded)}): {unguarded}"
        )


class TestApiInfraMalformedUrlHardening:
    @pytest.mark.parametrize(
        "bad_env_url",
        [
            "http://[::1",
            "https://[::1:99999/studio",
            "http://127.0.0.1:99999",
            "http://127.0.0.1:notaport",
            "http://127.0.0.1:8081/\x00bad",
            "http://127.0.0.1:8081/\r\nX-Injected: 1",
            "javascript:alert(1)",
            "   ",
        ],
    )
    def test_resolve_local_service_url_falls_back_safely_on_malformed_urls(
        self, monkeypatch: pytest.MonkeyPatch, bad_env_url: str
    ) -> None:
        monkeypatch.setattr("src.api.main.os.getenv", lambda _k, _d=None: bad_env_url)
        default = "http://127.0.0.1:8081"
        assert _resolve_local_service_url("SEARCH_SILO_LOCAL_URL", default) == default

    def test_resolve_local_service_url_accepts_valid_http_url(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SEARCH_SILO_LOCAL_URL", "http://127.0.0.1:8181")
        assert _resolve_local_service_url("SEARCH_SILO_LOCAL_URL", "http://127.0.0.1:8081") == "http://127.0.0.1:8181"

    @pytest.mark.parametrize(
        "bad_webhook_url",
        [
            "http://[::1",
            "https://[::1:99999/hook",
            "https://hooks.example.com:99999/event",
            "https://hooks.example.com:abc/event",
            "https://hooks.example.com/\x00hook",
        ],
    )
    def test_validate_webhook_url_raises_webhook_url_error_never_raw_value_error(
        self, bad_webhook_url: str
    ) -> None:
        with pytest.raises(WebhookURLError):
            validate_webhook_url(bad_webhook_url, resolve_dns=False)
