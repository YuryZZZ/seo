#!/usr/bin/env python3
"""Zero-GCP Local PC Operator Diagnostics CLI (`local_doctor.py`, TASK-201).

Verifies that a local workstation is ready to run the 3-app SEO/GEO stack
(Root SEO/GEO API, Search Silo Studio, Waterfall Content OS v2, and Waterfall
Contracts) completely offline with zero GCP, zero external network, and zero
paid API calls.

Checks performed:
  1. Python runtime version (>= 3.10) & active interpreter / virtualenv status
  2. Required local Python packages (fastapi, httpx, pytest, uvicorn, pydantic, sqlalchemy, yaml)
  3. Loopback port status on 127.0.0.1 (free vs in_use; informational — does not fail if stack is up)
  4. SQLite temp-directory create / write / read / cleanup round-trip
  5. Single-source pytest.ini configuration (no shadowed [tool.pytest.ini_options] in pyproject.toml)
  6. Presence of all key local entrypoints across the 4 repo components
  7. Environment hygiene summary (names-only list of any cloud/paid env vars in shell; never prints values)
"""

from __future__ import annotations

import argparse
import ast
from datetime import datetime, timezone
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import sys
import tempfile
import time
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORTS: tuple[int, ...] = (8000, 8081, 8082)
MIN_PYTHON_VERSION: tuple[int, int] = (3, 10)

REQUIRED_PACKAGES: tuple[tuple[str, str], ...] = (
    ("fastapi", "fastapi"),
    ("httpx", "httpx"),
    ("pytest", "pytest"),
    ("uvicorn", "uvicorn"),
    ("pydantic", "pydantic"),
    ("sqlalchemy", "SQLAlchemy"),
    ("yaml", "PyYAML"),
)

KEY_LOCAL_ENTRYPOINTS: tuple[str, ...] = (
    "scripts/run_local_stack.py",
    "scripts/local_bridge_e2e.py",
    "scripts/Start-LocalSEOStack.ps1",
    "waterfall-content-os/waterfall-content-os/scripts/run_local_waterfall_server.py",
    "search-silo/search_silo/api.py",
    "waterfall-contracts/scripts/validate_contracts.py",
)

LOCAL_OPERATOR_CLIS: tuple[str, ...] = (
    "scripts/local_doctor.py",
    "scripts/run_local_test_suite.py",
    "scripts/local_bridge_e2e.py",
    "scripts/run_local_stack.py",
    "scripts/validate_costs_contracts_outputs.py",
    "scripts/local_export_bundle.py",
    "scripts/local_site_audit_cli.py",
    "scripts/local_article_gate_cli.py",
)

MASTER_GATE_TESTS: tuple[str, ...] = (
    "tests/test_all_local_web_uis_zero_innerhtml_gate.py",
    "tests/test_src_zero_unguarded_urlparse_gate.py",
    "tests/test_zero_deprecation_antipatterns_gate.py",
    "tests/test_local_scripts_zero_utcnow_gate.py",
    "tests/test_waterfall_local_strict_json_gate.py",
    "tests/test_all_55_api_routes_fuzz_coverage_gate.py",
)

CLOUD_OR_PAID_ENV_NAMES: tuple[str, ...] = (
    "GCP_PROJECT",
    "GOOGLE_CLOUD_PROJECT",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "VERTEX_PROJECT",
    "WATERFALL_GCS_BUCKET",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "SERPER_API_KEY",
    "SERPAPI_KEY",
    "LANGFUSE_SECRET_KEY",
    "STATELESS_LLM_PROXY_API_KEY",
)

_LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})
_PYTEST_INI_SECTION_RE = re.compile(r"^\s*\[tool\.pytest\.ini_options\]\s*$", re.MULTILINE)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_ports(raw: str | Sequence[int]) -> list[int]:
    """Parse a comma-separated port string or integer sequence into distinct valid TCP ports."""
    if isinstance(raw, str):
        tokens = [tok.strip() for tok in raw.split(",") if tok.strip()]
        if not tokens:
            raise ValueError("At least one port must be provided.")
        ports: list[int] = []
        for tok in tokens:
            try:
                port = int(tok)
            except ValueError as exc:
                raise ValueError(f"Invalid port value: {tok!r}") from exc
            if not (1 <= port <= 65535):
                raise ValueError(f"Port out of range (1..65535): {port}")
            if port not in ports:
                ports.append(port)
        return ports

    ports = []
    for item in raw:
        if isinstance(item, bool) or not isinstance(item, int) or not (1 <= item <= 65535):
            raise ValueError(f"Invalid port value: {item!r}")
        if item not in ports:
            ports.append(item)
    if not ports:
        raise ValueError("At least one port must be provided.")
    return ports


def check_python_runtime(repo_root: Path = REPO_ROOT) -> dict[str, Any]:
    """Check Python version and active interpreter / virtualenv status."""
    ver = sys.version_info
    version_str = f"{ver.major}.{ver.minor}.{ver.micro}"
    meets_min = (ver.major, ver.minor) >= MIN_PYTHON_VERSION
    in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix) or bool(os.environ.get("VIRTUAL_ENV"))
    repo_venvs = [
        rel
        for rel in ("venv/Scripts/python.exe", ".venv/Scripts/python.exe", "venv/bin/python", ".venv/bin/python")
        if (repo_root / rel).is_file()
    ]
    return {
        "name": "python_runtime",
        "ok": meets_min,
        "status": "ok" if meets_min else "error",
        "version": version_str,
        "min_required": f"{MIN_PYTHON_VERSION[0]}.{MIN_PYTHON_VERSION[1]}",
        "executable": sys.executable,
        "in_venv": in_venv,
        "repo_venvs_detected": repo_venvs,
        "detail": (
            f"Python {version_str} ({'venv' if in_venv else 'system'})"
            if meets_min
            else f"Python {version_str} is below minimum {MIN_PYTHON_VERSION[0]}.{MIN_PYTHON_VERSION[1]}"
        ),
    }


def check_required_packages(
    packages: Sequence[tuple[str, str]] = REQUIRED_PACKAGES,
) -> dict[str, Any]:
    """Check import availability and versions of required local packages."""
    installed: dict[str, str] = {}
    missing: list[str] = []
    for import_name, dist_name in packages:
        spec = importlib.util.find_spec(import_name)
        if spec is None:
            missing.append(import_name)
            continue
        try:
            ver = importlib.metadata.version(dist_name)
        except importlib.metadata.PackageNotFoundError:
            try:
                ver = importlib.metadata.version(import_name)
            except importlib.metadata.PackageNotFoundError:
                ver = "installed"
        installed[import_name] = ver

    ok = len(missing) == 0
    return {
        "name": "packages",
        "ok": ok,
        "status": "ok" if ok else "error",
        "installed": installed,
        "missing": missing,
        "checked_count": len(packages),
        "detail": (
            f"{len(installed)}/{len(packages)} required packages available"
            if ok
            else f"Missing packages: {', '.join(missing)}"
        ),
    }


def _probe_loopback_port(host: str, port: int, timeout: float = 0.15) -> str:
    """Return 'in_use' if something is listening on loopback host:port, else 'free'."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        sock.settimeout(timeout)
        rc = sock.connect_ex((host, port))
        return "in_use" if rc == 0 else "free"
    except OSError:
        return "free"
    finally:
        sock.close()


def check_loopback_ports(
    ports: Sequence[int] = DEFAULT_PORTS,
    *,
    host: str = DEFAULT_HOST,
) -> dict[str, Any]:
    """Probe loopback ports (informational: both 'free' and 'in_use' report ok=True)."""
    clean_host = (host or DEFAULT_HOST).strip().lower()
    if clean_host not in _LOOPBACK_HOSTS:
        raise ValueError(f"Only loopback hosts are permitted (got {host!r}).")

    statuses: dict[str, str] = {}
    free_ports: list[int] = []
    in_use_ports: list[int] = []
    for port in ports:
        state = _probe_loopback_port(clean_host, port)
        statuses[str(port)] = state
        if state == "free":
            free_ports.append(port)
        else:
            in_use_ports.append(port)

    summary_parts = [f"{p}:{statuses[str(p)]}" for p in ports]
    return {
        "name": "loopback_ports",
        "ok": True,
        "status": "ok",
        "host": clean_host,
        "ports": statuses,
        "free_ports": free_ports,
        "in_use_ports": in_use_ports,
        "detail": ", ".join(summary_parts),
    }


def check_sqlite_temp() -> dict[str, Any]:
    """Verify SQLite create/write/read/cleanup inside a fresh temporary directory."""
    tmp_path_str = ""
    try:
        with tempfile.TemporaryDirectory(prefix="seo_local_doctor_sqlite_") as tmp_dir:
            tmp_path_str = tmp_dir
            db_path = Path(tmp_dir) / "doctor_probe.db"
            conn = sqlite3.connect(str(db_path))
            try:
                conn.execute("CREATE TABLE probe (id INTEGER PRIMARY KEY, val TEXT NOT NULL)")
                conn.execute("INSERT INTO probe (val) VALUES (?)", ("ok",))
                conn.commit()
                row = conn.execute("SELECT val FROM probe WHERE id = 1").fetchone()
                read_ok = row is not None and row[0] == "ok"
            finally:
                conn.close()
        cleaned = not Path(tmp_path_str).exists()
        ok = bool(read_ok and cleaned)
        return {
            "name": "sqlite_temp",
            "ok": ok,
            "status": "ok" if ok else "error",
            "sqlite_version": sqlite3.sqlite_version,
            "temp_cleaned": cleaned,
            "detail": (
                f"SQLite {sqlite3.sqlite_version} temp create/write/read/cleanup ok"
                if ok
                else "SQLite temp round-trip or cleanup failed"
            ),
        }
    except Exception as exc:
        return {
            "name": "sqlite_temp",
            "ok": False,
            "status": "error",
            "sqlite_version": sqlite3.sqlite_version,
            "temp_cleaned": bool(tmp_path_str and not Path(tmp_path_str).exists()),
            "detail": f"SQLite temp check failed: {type(exc).__name__}: {exc}",
        }


def check_pytest_config(repo_root: Path = REPO_ROOT) -> dict[str, Any]:
    """Verify pytest.ini exists and pyproject.toml does not shadow it with [tool.pytest.ini_options]."""
    pytest_ini = repo_root / "pytest.ini"
    pyproject = repo_root / "pyproject.toml"
    has_pytest_ini = pytest_ini.is_file()
    shadowed_in_pyproject = False
    if pyproject.is_file():
        text = pyproject.read_text(encoding="utf-8", errors="replace")
        shadowed_in_pyproject = bool(_PYTEST_INI_SECTION_RE.search(text))

    ok = has_pytest_ini and not shadowed_in_pyproject
    if not has_pytest_ini:
        detail = "Missing pytest.ini at repository root"
    elif shadowed_in_pyproject:
        detail = "pyproject.toml contains shadowed [tool.pytest.ini_options] alongside pytest.ini"
    else:
        detail = "pytest.ini authoritative (no shadowed [tool.pytest.ini_options] in pyproject.toml)"
    return {
        "name": "pytest_config",
        "ok": ok,
        "status": "ok" if ok else "error",
        "pytest_ini_exists": has_pytest_ini,
        "pyproject_shadowed": shadowed_in_pyproject,
        "detail": detail,
    }


def check_entrypoints(
    repo_root: Path = REPO_ROOT,
    entrypoints: Sequence[str] = KEY_LOCAL_ENTRYPOINTS,
) -> dict[str, Any]:
    """Verify presence of all key local entrypoints across the 4 repo components."""
    present: list[str] = []
    missing: list[str] = []
    for rel in entrypoints:
        if (repo_root / rel).is_file():
            present.append(rel)
        else:
            missing.append(rel)

    ok = len(missing) == 0
    return {
        "name": "entrypoints",
        "ok": ok,
        "status": "ok" if ok else "error",
        "present": present,
        "missing": missing,
        "checked_count": len(entrypoints),
        "detail": (
            f"{len(present)}/{len(entrypoints)} key local entrypoints present"
            if ok
            else f"Missing entrypoints: {', '.join(missing)}"
        ),
    }


def check_local_clis_and_gates(
    repo_root: Path = REPO_ROOT,
    clis: Sequence[str] = LOCAL_OPERATOR_CLIS,
    gates: Sequence[str] = MASTER_GATE_TESTS,
) -> dict[str, Any]:
    """Verify all 8 local operator CLIs and 6 master gate suites exist, AST-parse cleanly,
    and (for all CLIs) enforce strict allow_nan=False JSON and zero datetime.utcnow()."""
    clis_present: list[str] = []
    clis_missing: list[str] = []
    gates_present: list[str] = []
    gates_missing: list[str] = []
    syntax_errors: list[str] = []
    hygiene_violations: list[str] = []

    for rel in clis:
        path = repo_root / rel
        if not path.is_file():
            clis_missing.append(rel)
            continue
        clis_present.append(rel)
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        except (OSError, UnicodeDecodeError, SyntaxError) as exc:
            syntax_errors.append(f"{rel}: {type(exc).__name__}: {exc}")
            continue

        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if node.func.attr in ("utcnow", "utcfromtimestamp"):
                hygiene_violations.append(f"{rel}:{node.lineno} forbidden {node.func.attr}()")
            elif (
                isinstance(node.func.value, ast.Name)
                and node.func.value.id == "json"
                and node.func.attr in ("dumps", "dump")
            ):
                kw = next((k for k in node.keywords if k.arg == "allow_nan"), None)
                if kw is None or not isinstance(kw.value, ast.Constant) or kw.value.value is not False:
                    hygiene_violations.append(f"{rel}:{node.lineno} json.{node.func.attr}() missing allow_nan=False")

    for rel in gates:
        path = repo_root / rel
        if not path.is_file():
            gates_missing.append(rel)
            continue
        gates_present.append(rel)
        try:
            ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        except (OSError, UnicodeDecodeError, SyntaxError) as exc:
            syntax_errors.append(f"{rel}: {type(exc).__name__}: {exc}")

    ok = not clis_missing and not gates_missing and not syntax_errors and not hygiene_violations
    if ok:
        detail = (
            f"{len(clis_present)}/{len(clis)} local CLIs (strict JSON + zero utcnow) & "
            f"{len(gates_present)}/{len(gates)} master gates verified"
        )
    else:
        parts: list[str] = []
        if clis_missing:
            parts.append(f"missing CLIs: {', '.join(clis_missing)}")
        if gates_missing:
            parts.append(f"missing gates: {', '.join(gates_missing)}")
        if syntax_errors:
            parts.append(f"syntax errors: {len(syntax_errors)}")
        if hygiene_violations:
            parts.append(f"hygiene violations: {len(hygiene_violations)}")
        detail = "; ".join(parts)

    return {
        "name": "local_clis_and_gates",
        "ok": ok,
        "status": "ok" if ok else "error",
        "clis_present": clis_present,
        "clis_missing": clis_missing,
        "gates_present": gates_present,
        "gates_missing": gates_missing,
        "syntax_errors": syntax_errors,
        "hygiene_violations": hygiene_violations,
        "clis_checked": len(clis),
        "gates_checked": len(gates),
        "detail": detail,
    }


def check_env_hygiene(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Inspect shell env for cloud/paid variable names only (never reads/prints secret values)."""
    source = env if env is not None else os.environ
    present_names = [name for name in CLOUD_OR_PAID_ENV_NAMES if (source.get(name) or "").strip()]
    return {
        "name": "zero_gcp_env",
        "ok": True,
        "status": "ok",
        "cloud_or_paid_env_names_in_shell": present_names,
        "stripped_by_local_runners": True,
        "detail": (
            "Shell clean of cloud/paid env vars"
            if not present_names
            else f"{len(present_names)} shell cloud/paid env var(s) detected (auto-stripped by run_local_stack.py)"
        ),
    }


def run_doctor(
    *,
    repo_root: Path = REPO_ROOT,
    ports: Sequence[int] = DEFAULT_PORTS,
    host: str = DEFAULT_HOST,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Execute all local PC diagnostics checks and return a structured report."""
    started = time.perf_counter()
    root = Path(repo_root).expanduser().resolve()
    checks = [
        check_python_runtime(root),
        check_required_packages(),
        check_loopback_ports(ports, host=host),
        check_sqlite_temp(),
        check_pytest_config(root),
        check_entrypoints(root),
        check_local_clis_and_gates(root),
        check_env_hygiene(env=env),
    ]
    all_ok = all(bool(c["ok"]) for c in checks)
    return {
        "tool": "local_doctor",
        "status": "ok" if all_ok else "error",
        "ok": all_ok,
        "zero_gcp": True,
        "zero_network": True,
        "zero_paid_apis": True,
        "repo_root": str(root),
        "timestamp_utc": _utc_now_iso(),
        "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 2),
        "checks": {c["name"]: c for c in checks},
    }


def format_doctor_table(report: Mapping[str, Any]) -> str:
    """Format the local doctor report as a compact human-readable ASCII table."""
    checks = report.get("checks") or {}
    lines = [
        "LOCAL PC OPERATOR DIAGNOSTICS (Zero GCP / Zero Network / Zero Paid APIs)",
        "-" * 96,
        f"{'CHECK':<22} | {'STATUS':<6} | DETAIL",
        "-" * 96,
    ]
    for name, item in checks.items():
        status = "PASS" if item.get("ok") else "FAIL"
        detail = str(item.get("detail") or "")
        lines.append(f"{name:<22} | {status:<6} | {detail}")
    lines.append("-" * 96)
    lines.append(
        f"OVERALL: {'HEALTHY' if report.get('ok') else 'UNHEALTHY'} "
        f"(zero_gcp={report.get('zero_gcp')}, elapsed={float(report.get('elapsed_ms') or 0.0):.1f}ms)"
    )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="local_doctor.py",
        description="Zero-GCP local PC operator diagnostics CLI for the 3-app SEO/GEO workspace.",
    )
    parser.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    parser.add_argument(
        "--ports",
        default=",".join(str(p) for p in DEFAULT_PORTS),
        help=f"Comma-separated loopback ports to probe (default: {','.join(str(p) for p in DEFAULT_PORTS)}).",
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help=f"Loopback host to probe (default: {DEFAULT_HOST}; must be loopback).",
    )
    parser.add_argument(
        "--repo-root",
        default=str(REPO_ROOT),
        help="Repository root directory to inspect (defaults to this repository).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        ports = parse_ports(args.ports)
        report = run_doctor(
            repo_root=Path(args.repo_root),
            ports=ports,
            host=args.host,
        )
    except ValueError as exc:
        err_payload = {
            "tool": "local_doctor",
            "status": "error",
            "ok": False,
            "zero_gcp": True,
            "error": str(exc),
        }
        if args.json_output:
            print(json.dumps(err_payload, indent=2, allow_nan=False))
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.json_output:
        print(json.dumps(report, indent=2, allow_nan=False))
    else:
        print(format_doctor_table(report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
