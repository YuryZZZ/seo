#!/usr/bin/env python3
"""Unified Local Stack Launcher & Preload Integrator (zero GCP / zero paid APIs).

Manages and verifies all 3 local SEO/GEO services without any cloud dependencies:
  1. Root SEO/GEO Framework API     (`src.api.main:app`, default 127.0.0.1:8080)
  2. Search Silo Studio & API       (`search_silo.api:app`, default 127.0.0.1:8081)
  3. Waterfall Content OS v2 Runner (`run_local_waterfall_server.py`, default 127.0.0.1:8082)

Modes:
  --check   (default) In-process smoke/health verification using isolated temp
            SQLite/local-state directories. Zero network, zero GCP, zero spend.
  --serve   Launches all 3 servers locally on 127.0.0.1 with persistent local
            storage under `.local_runtime/` (created automatically, gitignored).
  --status  Probes `http://<host>:<port>/health` for each configured service
            and reports UP/DOWN cleanly.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import importlib
import importlib.util
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import tempfile
import time
from typing import Any, Iterator, Mapping, Sequence
import urllib.error
import urllib.request

REPO_ROOT = Path(__file__).resolve().parents[1]
SEARCH_SILO_DIR = REPO_ROOT / "search-silo"
WATERFALL_APP_DIR = REPO_ROOT / "waterfall-content-os" / "waterfall-content-os"
WATERFALL_SCRIPTS_DIR = WATERFALL_APP_DIR / "scripts"
WATERFALL_LOCAL_SERVER_SCRIPT = WATERFALL_SCRIPTS_DIR / "run_local_waterfall_server.py"

DEFAULT_HOST = "127.0.0.1"
DEFAULT_ROOT_PORT = 8080
DEFAULT_SEARCH_SILO_PORT = 8081
DEFAULT_WATERFALL_PORT = 8082
DEFAULT_RUNTIME_DIR = REPO_ROOT / ".local_runtime"
DEFAULT_STATUS_TIMEOUT = 2.0

COSTS_CONTRACTS_DOMAIN = "costs-and-contracts-30591337479.europe-west2.run.app"

# Cloud, GCP, remote DB, and paid third-party API environment variables that are
# explicitly stripped from local service environments to guarantee zero GCP and
# zero paid API usage.
BLOCKED_CLOUD_AND_PAID_ENV_VARS: tuple[str, ...] = (
    "GCP_PROJECT",
    "GOOGLE_CLOUD_PROJECT",
    "PROJECT_ID",
    "VERTEX_PROJECT",
    "VERTEX_LOCATION",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "GCP_ACCESS_TOKEN",
    "CLOUDSDK_AUTH_ACCESS_TOKEN",
    "CLOUDSDK_AUTH_ACCESS_TOKEN_FILE",
    "K_SERVICE",
    "K_REVISION",
    "CLOUD_RUN_JOB",
    "DATABASE_URL",
    "WATERFALL_GCS_BUCKET",
    "WATERFALL_REQUIRE_DURABLE_LEDGER",
    "WATERFALL_REQUIRE_LEDGER_APPROVAL",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_HOST",
    "LANGFUSE_BASE_URL",
    "SEO_LANGFUSE_PUBLIC_KEY",
    "SEO_LANGFUSE_SECRET_KEY",
    "SEO_LANGFUSE_HOST",
    "SEO_LANGFUSE_BASE_URL",
    "LANGFLOW_URL",
    "DEFAULT_LANGFLOW_FLOW_ID",
    "STATELESS_LLM_PROXY_API_KEY",
    "STATELESS_LLM_PROXY_URL",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "PERPLEXITY_API_KEY",
    "SERPER_API_KEY",
    "SERPAPI_KEY",
    "BRAVE_SEARCH_API_KEY",
    "GOOGLE_API_KEY",
    "DATAFORSEO_LOGIN",
    "DATAFORSEO_PASSWORD",
    "OPEN_PAGERANK_API_KEY",
    "BING_WEBMASTER_API_KEY",
    "GOOGLE_ADS_DEVELOPER_TOKEN",
    "GOOGLE_ADS_CUSTOMER_ID",
    "GOOGLE_ADS_LOGIN_CUSTOMER_ID",
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "BING_CLIENT_ID",
    "BING_CLIENT_SECRET",
    "OAUTH_BROKER_URL",
    "OAUTH_BROKER_BASE_URL",
    "GCS_BRIEF_BUCKET",
    "GCS_BRIEF_UPLOAD",
)

# LLM provider keys preserved only when `--live-llm` is explicitly enabled in `--serve` mode.
LIVE_LLM_ENV_VARS: frozenset[str] = frozenset(
    {
        "STATELESS_LLM_PROXY_URL",
        "STATELESS_LLM_PROXY_API_KEY",
        "LLM_PROXY_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "DEEPSEEK_API_KEY",
        "MOONSHOT_API_KEY",
        "KIMI_API_KEY",
        "ZAI_API_KEY",
        "QWEN_API_KEY",
        "DASHSCOPE_API_KEY",
        "QWEN_TOKEN_PLAN_API_KEY",
        "OPENROUTER_API_KEY",
        "OLLAMA_BASE_URL",
        "OLLAMA_MODEL",
        "OLLAMA_ENABLED",
    }
)

# Secret env keys whose values must never be printed or returned in reports.
_SECRET_ENV_KEYS: frozenset[str] = frozenset(
    {
        "SEARCH_SILO_API_TOKEN",
        "SESSION_SECRET_KEY",
        "VAULT_ENCRYPTION_KEY",
        "OAUTH_STATE_SIGNING_KEY",
    }
)


@dataclass(frozen=True)
class StackConfig:
    mode: str
    host: str
    root_port: int
    search_silo_port: int
    waterfall_port: int
    runtime_dir: Path
    timeout: float
    json_output: bool
    bridge_check: bool = False
    live_llm: bool = False
    llm_proxy_url: str = ""


@dataclass(frozen=True)
class ServiceSpec:
    key: str
    name: str
    host: str
    port: int
    base_url: str
    health_url: str
    ui_url: str
    server_type: str
    command: tuple[str, ...]
    cwd: Path
    data_dir: Path
    env: dict[str, str]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _env_int(names: tuple[str, ...], default: int, env: Mapping[str, str] | None = None) -> int:
    source = env if env is not None else os.environ
    for name in names:
        raw = (source.get(name) or "").strip()
        if raw:
            try:
                return int(raw)
            except ValueError:
                pass
    return default


def _prepend_pythonpath(existing: str | None, paths: list[Path]) -> str:
    parts: list[str] = []
    for p in paths:
        s = str(p.resolve())
        if s not in parts:
            parts.append(s)
    if existing:
        for item in existing.split(os.pathsep):
            item = item.strip()
            if item and item not in parts:
                parts.append(item)
    return os.pathsep.join(parts)


def build_parser(env: Mapping[str, str] | None = None) -> argparse.ArgumentParser:
    source = env if env is not None else os.environ
    default_host = (source.get("LOCAL_STACK_HOST") or DEFAULT_HOST).strip() or DEFAULT_HOST
    default_root_port = _env_int(("LOCAL_STACK_ROOT_PORT", "ROOT_SEO_PORT"), DEFAULT_ROOT_PORT, source)
    default_silo_port = _env_int(("LOCAL_STACK_SEARCH_SILO_PORT", "SEARCH_SILO_PORT"), DEFAULT_SEARCH_SILO_PORT, source)
    default_wf_port = _env_int(("LOCAL_STACK_WATERFALL_PORT", "WATERFALL_PORT"), DEFAULT_WATERFALL_PORT, source)
    default_runtime = (source.get("LOCAL_STACK_RUNTIME_DIR") or str(DEFAULT_RUNTIME_DIR)).strip()

    parser = argparse.ArgumentParser(
        prog="run_local_stack.py",
        description="Unified local stack launcher & health verifier for SEO/GEO Framework, Search Silo Studio, and Waterfall v2 (zero GCP).",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--check",
        action="store_true",
        help="Run in-process health & smoke checks for all 3 apps using isolated temp directories (default).",
    )
    mode_group.add_argument(
        "--serve",
        action="store_true",
        help="Launch all 3 servers locally on 127.0.0.1 with local SQLite/state under .local_runtime/.",
    )
    mode_group.add_argument(
        "--status",
        action="store_true",
        help="Probe http://<host>:<port>/health for each configured local service and report UP/DOWN.",
    )
    parser.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Emit machine-readable JSON output (for --check and --status).",
    )
    parser.add_argument(
        "--bridge-check",
        dest="bridge_check",
        action="store_true",
        help="Also execute the 3-app local E2E bridge (Search Silo -> Waterfall v2 -> Root SEO/GEO API) during --check.",
    )
    parser.add_argument("--host", default=default_host, help=f"Bind/probe host (default: {default_host}).")
    parser.add_argument(
        "--root-port",
        type=int,
        default=default_root_port,
        help=f"Root SEO/GEO Framework API port (default: {default_root_port}).",
    )
    parser.add_argument(
        "--search-silo-port",
        type=int,
        default=default_silo_port,
        help=f"Search Silo Studio & API port (default: {default_silo_port}).",
    )
    parser.add_argument(
        "--waterfall-port",
        type=int,
        default=default_wf_port,
        help=f"Waterfall Content OS v2 Runner port (default: {default_wf_port}).",
    )
    parser.add_argument(
        "--runtime-dir",
        default=default_runtime,
        help=f"Local runtime directory for SQLite DBs and state in --serve mode (default: {DEFAULT_RUNTIME_DIR}).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_STATUS_TIMEOUT,
        help=f"HTTP probe timeout in seconds for --status (default: {DEFAULT_STATUS_TIMEOUT}).",
    )
    parser.add_argument(
        "--live-llm",
        dest="live_llm",
        action="store_true",
        help="Preserve local LLM provider keys & optional FastAPI proxy URL for Waterfall v2 in --serve mode.",
    )
    parser.add_argument(
        "--llm-proxy-url",
        dest="llm_proxy_url",
        default="",
        help="Optional Stateless FastAPI LLM Proxy base URL (e.g. https://stateless-llm-proxy-.../v1) for --serve --live-llm.",
    )
    return parser


def parse_args(argv: list[str] | None = None, *, env: Mapping[str, str] | None = None) -> StackConfig:
    parser = build_parser(env=env)
    ns = parser.parse_args(argv)

    if ns.serve:
        mode = "serve"
    elif ns.status:
        mode = "status"
    else:
        mode = "check"

    ports = {
        "root-port": ns.root_port,
        "search-silo-port": ns.search_silo_port,
        "waterfall-port": ns.waterfall_port,
    }
    for flag, port in ports.items():
        if port < 1 or port > 65535:
            parser.error(f"--{flag} must be between 1 and 65535 (got {port})")
    if len(set(ports.values())) != len(ports):
        parser.error("Service ports must be distinct across Root SEO/GEO, Search Silo, and Waterfall v2.")
    if ns.timeout <= 0:
        parser.error(f"--timeout must be > 0 (got {ns.timeout})")

    host = str(ns.host or DEFAULT_HOST).strip()
    if not host:
        parser.error("--host must be non-empty")

    return StackConfig(
        mode=mode,
        host=host,
        root_port=ns.root_port,
        search_silo_port=ns.search_silo_port,
        waterfall_port=ns.waterfall_port,
        runtime_dir=Path(ns.runtime_dir).expanduser().resolve(),
        timeout=float(ns.timeout),
        json_output=bool(ns.json_output),
        bridge_check=bool(ns.bridge_check),
        live_llm=bool(ns.live_llm),
        llm_proxy_url=str(ns.llm_proxy_url or "").strip(),
    )


def build_local_env(
    service_key: str,
    *,
    runtime_dir: Path,
    base_env: Mapping[str, str] | None = None,
    ephemeral_secrets: bool = False,
    log_level: str = "INFO",
    host: str = DEFAULT_HOST,
    root_port: int = DEFAULT_ROOT_PORT,
    search_silo_port: int = DEFAULT_SEARCH_SILO_PORT,
    waterfall_port: int = DEFAULT_WATERFALL_PORT,
    live_llm: bool = False,
    llm_proxy_url: str = "",
) -> dict[str, str]:
    """Build a zero-GCP, zero-paid-API environment dictionary for a local service (or preserve LLM keys when live_llm=True)."""
    env = dict(base_env if base_env is not None else os.environ)
    keep_live_llm = bool(live_llm and service_key == "waterfall_v2_runner")
    for blocked in BLOCKED_CLOUD_AND_PAID_ENV_VARS:
        if keep_live_llm and blocked in LIVE_LLM_ENV_VARS:
            continue
        env.pop(blocked, None)

    env["LOCAL_STACK_MODE"] = "1"
    env["PYTHONUTF8"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    env["ROOT_SEO_LOCAL_URL"] = f"http://{host}:{root_port}"
    env["SEARCH_SILO_LOCAL_URL"] = f"http://{host}:{search_silo_port}"
    env["WATERFALL_LOCAL_URL"] = f"http://{host}:{waterfall_port}"

    if service_key == "root_seo_api":
        root_data = runtime_dir / "root_api"
        env["JOB_STORE_TYPE"] = "sqlite"
        env["JOB_DB_PATH"] = str(root_data / "jobs.db")
        env["AUTO_START_WORKER_POOL"] = "false"
        env["SEO_LOG_LEVEL"] = log_level
        env["PYTHONPATH"] = _prepend_pythonpath(env.get("PYTHONPATH"), [REPO_ROOT])
    elif service_key == "search_silo_studio":
        silo_data = runtime_dir / "search_silo"
        env["SEARCH_SILO_DB"] = str(silo_data / "search_silo.db")
        env["SEARCH_SILO_DATA_DIR"] = str(silo_data)
        env["SEARCH_SILO_BRIEFS_DIR"] = str(silo_data / "briefs")
        env["SEARCH_SILO_HOME"] = str(silo_data / "home")
        env["SEARCH_SILO_ENV"] = "local"
        if ephemeral_secrets or not (env.get("SEARCH_SILO_API_TOKEN") or "").strip():
            env["SEARCH_SILO_API_TOKEN"] = secrets.token_urlsafe(24)
        if ephemeral_secrets or not (env.get("SESSION_SECRET_KEY") or "").strip():
            env["SESSION_SECRET_KEY"] = secrets.token_urlsafe(24)
        if ephemeral_secrets or not (env.get("VAULT_ENCRYPTION_KEY") or "").strip():
            env["VAULT_ENCRYPTION_KEY"] = secrets.token_urlsafe(24)
        env["PYTHONPATH"] = _prepend_pythonpath(env.get("PYTHONPATH"), [SEARCH_SILO_DIR, REPO_ROOT])
    elif service_key == "waterfall_v2_runner":
        wf_data = runtime_dir / "waterfall_state"
        env["WATERFALL_LOCAL_HOST"] = host
        env["WATERFALL_LOCAL_PORT"] = str(waterfall_port)
        env["WATERFALL_LOCAL_STATE_DIR"] = str(wf_data)
        if keep_live_llm:
            env.pop("WATERFALL_OFFLINE_LOCAL", None)
            if llm_proxy_url:
                env["STATELESS_LLM_PROXY_URL"] = llm_proxy_url.strip()
        else:
            env["WATERFALL_OFFLINE_LOCAL"] = "1"
        env["WATERFALL_BRIEF_BASE_DIR"] = str(runtime_dir / "search_silo" / "briefs")
        env["PYTHONPATH"] = _prepend_pythonpath(env.get("PYTHONPATH"), [WATERFALL_SCRIPTS_DIR, WATERFALL_APP_DIR])
    else:
        raise ValueError(f"Unknown service_key: {service_key!r}")

    return env


def ensure_runtime_directories(runtime_dir: Path) -> dict[str, Path]:
    """Create local runtime directories for all 3 services."""
    dirs = {
        "root_api": runtime_dir / "root_api",
        "search_silo": runtime_dir / "search_silo",
        "search_silo_briefs": runtime_dir / "search_silo" / "briefs",
        "search_silo_home": runtime_dir / "search_silo" / "home",
        "waterfall_state": runtime_dir / "waterfall_state",
    }
    for path in dirs.values():
        path.mkdir(parents=True, exist_ok=True)
    return dirs


def build_service_specs(
    config: StackConfig,
    *,
    base_env: Mapping[str, str] | None = None,
    python_executable: str | None = None,
) -> list[ServiceSpec]:
    """Construct launch specifications for all 3 local services."""
    py = python_executable or sys.executable
    host = config.host
    rt = config.runtime_dir

    root_env = build_local_env(
        "root_seo_api",
        runtime_dir=rt,
        base_env=base_env,
        host=host,
        root_port=config.root_port,
        search_silo_port=config.search_silo_port,
        waterfall_port=config.waterfall_port,
    )
    silo_env = build_local_env(
        "search_silo_studio",
        runtime_dir=rt,
        base_env=base_env,
        host=host,
        root_port=config.root_port,
        search_silo_port=config.search_silo_port,
        waterfall_port=config.waterfall_port,
    )
    wf_env = build_local_env(
        "waterfall_v2_runner",
        runtime_dir=rt,
        base_env=base_env,
        host=host,
        root_port=config.root_port,
        search_silo_port=config.search_silo_port,
        waterfall_port=config.waterfall_port,
        live_llm=config.live_llm,
        llm_proxy_url=config.llm_proxy_url,
    )
    if silo_env.get("SEARCH_SILO_API_TOKEN"):
        wf_env["SEARCH_SILO_API_TOKEN"] = silo_env["SEARCH_SILO_API_TOKEN"]
    wf_env["SEARCH_SILO_URL"] = f"http://{host}:{config.search_silo_port}"

    return [
        ServiceSpec(
            key="root_seo_api",
            name="Root SEO/GEO Framework API",
            host=host,
            port=config.root_port,
            base_url=f"http://{host}:{config.root_port}",
            health_url=f"http://{host}:{config.root_port}/health",
            ui_url=f"http://{host}:{config.root_port}/docs",
            server_type="uvicorn",
            command=(
                py,
                "-m",
                "uvicorn",
                "src.api.main:app",
                "--host",
                host,
                "--port",
                str(config.root_port),
            ),
            cwd=REPO_ROOT,
            data_dir=rt / "root_api",
            env=root_env,
        ),
        ServiceSpec(
            key="search_silo_studio",
            name="Search Silo Studio & API",
            host=host,
            port=config.search_silo_port,
            base_url=f"http://{host}:{config.search_silo_port}",
            health_url=f"http://{host}:{config.search_silo_port}/health",
            ui_url=f"http://{host}:{config.search_silo_port}/",
            server_type="uvicorn",
            command=(
                py,
                "-m",
                "uvicorn",
                "search_silo.api:app",
                "--host",
                host,
                "--port",
                str(config.search_silo_port),
            ),
            cwd=SEARCH_SILO_DIR,
            data_dir=rt / "search_silo",
            env=silo_env,
        ),
        ServiceSpec(
            key="waterfall_v2_runner",
            name="Waterfall Content OS v2 Runner",
            host=host,
            port=config.waterfall_port,
            base_url=f"http://{host}:{config.waterfall_port}",
            health_url=f"http://{host}:{config.waterfall_port}/health",
            ui_url=f"http://{host}:{config.waterfall_port}/v2/studio",
            server_type="stdlib_http",
            command=(
                py,
                str(WATERFALL_LOCAL_SERVER_SCRIPT),
                "--host",
                host,
                "--port",
                str(config.waterfall_port),
                "--state-dir",
                str(rt / "waterfall_state"),
            ),
            cwd=WATERFALL_APP_DIR,
            data_dir=rt / "waterfall_state",
            env=wf_env,
        ),
    ]


@contextmanager
def _scoped_environ(target_env: Mapping[str, str], blocked_keys: tuple[str, ...]) -> Iterator[None]:
    """Temporarily apply env overrides and strip blocked keys, restoring os.environ cleanly."""
    keys_to_track = set(target_env.keys()) | set(blocked_keys)
    saved: dict[str, str | None] = {k: os.environ.get(k) for k in keys_to_track}
    try:
        for k in blocked_keys:
            os.environ.pop(k, None)
        for k, v in target_env.items():
            os.environ[k] = v
        yield
    finally:
        for k, original in saved.items():
            if original is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = original


def _ensure_sys_path(path: Path) -> None:
    resolved = str(path.resolve())
    if resolved not in sys.path:
        sys.path.insert(0, resolved)


def _load_module_from_path(module_name: str, file_path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(module_name, str(file_path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load module spec from {file_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def check_root_seo_api(runtime_dir: Path) -> dict[str, Any]:
    """In-process FastAPI TestClient verification for Root SEO/GEO Framework API."""
    started = time.perf_counter()
    env = build_local_env(
        "root_seo_api",
        runtime_dir=runtime_dir,
        ephemeral_secrets=True,
        log_level="WARNING",
    )
    ensure_runtime_directories(runtime_dir)
    _ensure_sys_path(REPO_ROOT)

    checks: dict[str, Any] = {}
    details: dict[str, Any] = {}
    errors: list[str] = []

    with _scoped_environ(env, BLOCKED_CLOUD_AND_PAID_ENV_VARS):
        job_store_mod = None
        prev_store = None
        try:
            from fastapi.testclient import TestClient
            from src.api import job_store as job_store_mod_imported
            from src.api.main import app as root_app

            job_store_mod = job_store_mod_imported
            prev_store = getattr(job_store_mod, "_current_store", None)
            sqlite_store = job_store_mod.SQLiteJobStore(db_path=env["JOB_DB_PATH"])
            job_store_mod.set_job_store(sqlite_store)

            with TestClient(root_app) as client:
                r_health = client.get("/health")
                health_body = r_health.json() if r_health.status_code == 200 else {}
                health_ok = (
                    r_health.status_code == 200
                    and health_body.get("status") == "healthy"
                    and health_body.get("service") == "seo-geo-framework"
                )
                checks["health"] = {
                    "ok": health_ok,
                    "http_status": r_health.status_code,
                    "service": health_body.get("service"),
                    "status": health_body.get("status"),
                }
                if not health_ok:
                    errors.append(f"/health failed (HTTP {r_health.status_code})")

                r_ready = client.get("/ready")
                ready_body = r_ready.json() if r_ready.status_code == 200 else {}
                ready_ok = r_ready.status_code == 200 and ready_body.get("status") == "ready"
                checks["ready"] = {
                    "ok": ready_ok,
                    "http_status": r_ready.status_code,
                    "status": ready_body.get("status"),
                }
                if not ready_ok:
                    errors.append(f"/ready failed (HTTP {r_ready.status_code})")

                r_openapi = client.get("/openapi.json")
                openapi_body = r_openapi.json() if r_openapi.status_code == 200 else {}
                paths = openapi_body.get("paths") if isinstance(openapi_body, dict) else None
                route_count = len(paths) if isinstance(paths, dict) else 0
                openapi_ok = r_openapi.status_code == 200 and route_count > 0
                checks["openapi"] = {
                    "ok": openapi_ok,
                    "http_status": r_openapi.status_code,
                    "route_count": route_count,
                    "title": (openapi_body.get("info") or {}).get("title") if isinstance(openapi_body, dict) else None,
                    "version": (openapi_body.get("info") or {}).get("version") if isinstance(openapi_body, dict) else None,
                }
                if not openapi_ok:
                    errors.append(f"/openapi.json failed or returned 0 routes (HTTP {r_openapi.status_code})")

                details = {
                    "entrypoint": "src.api.main:app",
                    "route_count": route_count,
                    "sample_routes": sorted(paths.keys())[:10] if isinstance(paths, dict) else [],
                    "job_store_backend": "sqlite",
                    "zero_gcp": True,
                }
        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {exc}")
        finally:
            if job_store_mod is not None:
                cur = getattr(job_store_mod, "_current_store", None)
                if cur is not None and cur is not prev_store:
                    close_fn = getattr(cur, "close", None)
                    if callable(close_fn):
                        try:
                            close_fn()
                        except Exception:
                            pass
                job_store_mod._current_store = prev_store

    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    ok = not errors and all(bool(c.get("ok")) for c in checks.values()) and bool(checks)
    return {
        "service": "root_seo_api",
        "name": "Root SEO/GEO Framework API",
        "status": "ok" if ok else "error",
        "ok": ok,
        "elapsed_ms": elapsed_ms,
        "checks": checks,
        "details": details,
        "errors": errors,
    }


def check_search_silo(runtime_dir: Path) -> dict[str, Any]:
    """In-process FastAPI TestClient verification for Search Silo Studio & Costs & Contracts preload."""
    started = time.perf_counter()
    env = build_local_env(
        "search_silo_studio",
        runtime_dir=runtime_dir,
        ephemeral_secrets=True,
    )
    ensure_runtime_directories(runtime_dir)
    _ensure_sys_path(SEARCH_SILO_DIR)

    # Keep local ephemeral token in memory only; never log, print, or serialize it.
    ephemeral_token = env["SEARCH_SILO_API_TOKEN"]

    checks: dict[str, Any] = {}
    details: dict[str, Any] = {}
    errors: list[str] = []

    with _scoped_environ(env, BLOCKED_CLOUD_AND_PAID_ENV_VARS):
        try:
            from fastapi.testclient import TestClient

            silo_api = importlib.import_module("search_silo.api")
            preset_domain = getattr(silo_api, "COSTS_CONTRACTS_DOMAIN", COSTS_CONTRACTS_DOMAIN)

            with TestClient(silo_api.app) as client:
                r_health = client.get("/health")
                health_body = r_health.json() if r_health.status_code == 200 else {}
                health_ok = r_health.status_code == 200 and health_body.get("status") == "ok"
                checks["health"] = {
                    "ok": health_ok,
                    "http_status": r_health.status_code,
                    "status": health_body.get("status"),
                }
                if not health_ok:
                    errors.append(f"/health failed (HTTP {r_health.status_code})")

                r_studio = client.get("/")
                studio_html = r_studio.text if r_studio.status_code == 200 else ""
                has_title = "Search Silo Studio" in studio_html
                has_preset_preload = preset_domain in studio_html and "applyPresetSite" in studio_html
                studio_ok = r_studio.status_code == 200 and has_title and has_preset_preload
                checks["studio_html"] = {
                    "ok": studio_ok,
                    "http_status": r_studio.status_code,
                    "bytes": len(studio_html.encode("utf-8")),
                    "has_preset_preload": has_preset_preload,
                }
                if not studio_ok:
                    errors.append(
                        f"/ Studio HTML check failed (HTTP {r_studio.status_code}, title={has_title}, preset={has_preset_preload})"
                    )

                r_cfg = client.get("/ui/config")
                cfg_body = r_cfg.json() if r_cfg.status_code == 200 else {}
                cfg_ok = (
                    r_cfg.status_code == 200
                    and cfg_body.get("standard") == "SEO-GEO-2027"
                    and not cfg_body.get("vertex_project")
                    and not cfg_body.get("project")
                )
                checks["ui_config"] = {
                    "ok": cfg_ok,
                    "http_status": r_cfg.status_code,
                    "standard": cfg_body.get("standard"),
                    "zero_gcp_project": not bool(cfg_body.get("vertex_project") or cfg_body.get("project")),
                }
                if not cfg_ok:
                    errors.append(f"/ui/config check failed (HTTP {r_cfg.status_code})")

                headers = {"X-Silo-Token": ephemeral_token}
                r_dev = client.get(f"/silo/site/{preset_domain}/developments", headers=headers)
                dev_body = r_dev.json() if r_dev.status_code == 200 else {}
                dev_obj = dev_body.get("developments") if isinstance(dev_body, dict) else None
                roadmap_len = len(dev_obj.get("roadmap") or []) if isinstance(dev_obj, dict) else 0
                baseline_artifacts = (
                    (dev_obj.get("documented_baseline") or {}).get("artifact_count", 0)
                    if isinstance(dev_obj, dict)
                    else 0
                )
                brand = (dev_obj.get("site") or {}).get("brand") if isinstance(dev_obj, dict) else None
                dev_ok = (
                    r_dev.status_code == 200
                    and dev_body.get("available") is True
                    and isinstance(dev_obj, dict)
                    and dev_obj.get("available") is True
                    and brand == "Costs & Contracts"
                    and roadmap_len == 8
                    and baseline_artifacts == 11
                )
                checks["costs_contracts_developments"] = {
                    "ok": dev_ok,
                    "http_status": r_dev.status_code,
                    "available": dev_body.get("available"),
                    "brand": brand,
                    "roadmap_steps": roadmap_len,
                    "documented_artifacts": baseline_artifacts,
                }
                if not dev_ok:
                    errors.append(f"Costs & Contracts /developments check failed (HTTP {r_dev.status_code})")

                r_pack = client.get(f"/silo/site/{preset_domain}/content-pack", headers=headers)
                pack_body = r_pack.json() if r_pack.status_code == 200 else {}
                pack_dev = pack_body.get("developments") if isinstance(pack_body, dict) else None
                pack_ok = (
                    r_pack.status_code == 200
                    and pack_body.get("site_domain") == preset_domain
                    and isinstance(pack_dev, dict)
                    and pack_dev.get("available") is True
                )
                checks["costs_contracts_content_pack"] = {
                    "ok": pack_ok,
                    "http_status": r_pack.status_code,
                    "has_developments": isinstance(pack_dev, dict) and bool(pack_dev.get("available")),
                }
                if not pack_ok:
                    errors.append(f"Costs & Contracts /content-pack check failed (HTTP {r_pack.status_code})")

                details = {
                    "entrypoint": "search_silo.api:app",
                    "preset_domain": preset_domain,
                    "preset_brand": brand,
                    "storage_backend": "sqlite",
                    "roadmap_steps": roadmap_len,
                    "documented_artifacts": baseline_artifacts,
                    "zero_gcp": True,
                }
        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {exc}")

    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    ok = not errors and all(bool(c.get("ok")) for c in checks.values()) and bool(checks)
    return {
        "service": "search_silo_studio",
        "name": "Search Silo Studio & API",
        "status": "ok" if ok else "error",
        "ok": ok,
        "elapsed_ms": elapsed_ms,
        "checks": checks,
        "details": details,
        "errors": errors,
    }


def check_waterfall_v2(runtime_dir: Path) -> dict[str, Any]:
    """In-process local verification for Waterfall Content OS v2 Runner with LocalStateStore."""
    started = time.perf_counter()
    env = build_local_env(
        "waterfall_v2_runner",
        runtime_dir=runtime_dir,
        ephemeral_secrets=True,
    )
    ensure_runtime_directories(runtime_dir)
    _ensure_sys_path(WATERFALL_SCRIPTS_DIR)

    checks: dict[str, Any] = {}
    details: dict[str, Any] = {}
    errors: list[str] = []

    with _scoped_environ(env, BLOCKED_CLOUD_AND_PAID_ENV_VARS):
        try:
            wf_local = _load_module_from_path("local_stack_wf_runner", WATERFALL_LOCAL_SERVER_SCRIPT)
            state_store = wf_local.LocalStateStore(runtime_dir / "waterfall_state")
            server_mod = wf_local.load_local_server_module(state_store, instance_tag="local_stack_check")

            h_code, h_body = wf_local.dispatch_local_request(server_mod, state_store, "GET", "/health")
            health_ok = (
                h_code == 200
                and h_body.get("status") == "ok"
                and h_body.get("runtime_mode") == "local"
                and h_body.get("state_store") == "LocalStateStore"
                and int(h_body.get("active_fields") or 0) > 0
            )
            checks["health"] = {
                "ok": health_ok,
                "http_status": h_code,
                "status": h_body.get("status"),
                "runtime_mode": h_body.get("runtime_mode"),
                "state_store": h_body.get("state_store"),
                "active_fields": h_body.get("active_fields"),
            }
            if not health_ok:
                errors.append(f"/health failed (HTTP {h_code})")

            r_code, r_body = wf_local.dispatch_local_request(server_mod, state_store, "GET", "/v2/system-readiness")
            endpoint_count = int(r_body.get("endpoint_count") or 0)
            readiness_ok = (
                r_code == 200
                and r_body.get("status") == "ok"
                and bool(r_body.get("wiring_audit_passed"))
                and endpoint_count > 0
            )
            checks["system_readiness"] = {
                "ok": readiness_ok,
                "http_status": r_code,
                "readiness_band": r_body.get("readiness_band"),
                "wiring_audit_passed": r_body.get("wiring_audit_passed"),
                "endpoint_count": endpoint_count,
                "active_columns": r_body.get("active_columns"),
            }
            if not readiness_ok:
                errors.append(f"/v2/system-readiness failed (HTTP {r_code})")

            m_code, m_body = wf_local.dispatch_local_request(server_mod, state_store, "GET", "/v2/manifest")
            stages = m_body.get("stages") if isinstance(m_body, dict) else None
            manifest_ok = m_code == 200 and isinstance(m_body, dict) and bool(stages)
            checks["manifest"] = {
                "ok": manifest_ok,
                "http_status": m_code,
                "stage_count": len(stages) if isinstance(stages, (list, dict)) else 0,
            }
            if not manifest_ok:
                errors.append(f"/v2/manifest failed (HTTP {m_code})")

            s_code, s_body = wf_local.dispatch_local_request(server_mod, state_store, "GET", "/v2/studio")
            studio_html = s_body.get("html") if isinstance(s_body, dict) else ""
            studio_ok = s_code == 200 and isinstance(studio_html, str) and "Waterfall v2" in studio_html
            checks["studio_html"] = {
                "ok": studio_ok,
                "http_status": s_code,
                "source": s_body.get("source") if isinstance(s_body, dict) else None,
                "bytes": len(studio_html.encode("utf-8")) if isinstance(studio_html, str) else 0,
            }
            if not studio_ok:
                errors.append(f"/v2/studio failed (HTTP {s_code})")

            sd_payload = {
                "domain": "local-check.example.org",
                "site_description": "Emergency boiler repair and Gas Safe heating engineers in Birmingham.",
                "location": "Birmingham, UK",
                "evidence_items": [
                    {
                        "type": "certification",
                        "statement": "Gas Safe registered engineers",
                        "source": "internal-registry",
                    }
                ],
            }
            sd_code, sd_body = wf_local.dispatch_local_request(
                server_mod, state_store, "POST", "/v2/site-discovery", body=sd_payload
            )
            sd_code_2, sd_body_2 = wf_local.dispatch_local_request(
                server_mod, state_store, "POST", "/v2/site-discovery", body=sd_payload
            )
            sd_deterministic = sd_code == 200 and sd_code_2 == 200 and sd_body == sd_body_2
            sd_plan = sd_body.get("plan") if isinstance(sd_body, dict) else None
            sd_ok = (
                sd_code == 200
                and isinstance(sd_body, dict)
                and sd_body.get("status") == "ok"
                and sd_body.get("schema_version") == "site_discovery_v1"
                and sd_body.get("zero_gcp") is True
                and sd_body.get("zero_network") is True
                and sd_deterministic
                and isinstance(sd_plan, dict)
                and bool(sd_plan.get("discovery_questions"))
            )
            checks["site_discovery"] = {
                "ok": sd_ok,
                "http_status": sd_code,
                "schema_version": sd_body.get("schema_version") if isinstance(sd_body, dict) else None,
                "site_type": sd_body.get("site_type") if isinstance(sd_body, dict) else None,
                "deterministic": sd_deterministic,
                "zero_gcp": bool(sd_body.get("zero_gcp")) if isinstance(sd_body, dict) else False,
                "zero_network": bool(sd_body.get("zero_network")) if isinstance(sd_body, dict) else False,
            }
            if not sd_ok:
                errors.append(f"POST /v2/site-discovery failed (HTTP {sd_code})")

            lg_code, lg_body = wf_local.dispatch_local_request(server_mod, state_store, "GET", "/v2/local-graphs")
            lg_graphs = lg_body.get("graphs") if isinstance(lg_body, dict) else None
            lg_graph_ids: list[str] = []
            if isinstance(lg_graphs, list):
                lg_graph_ids = [
                    str(g.get("graph_id") or g.get("id"))
                    for g in lg_graphs
                    if isinstance(g, dict) and (g.get("graph_id") or g.get("id"))
                ]
            elif isinstance(lg_graphs, dict):
                lg_graph_ids = [str(k) for k in lg_graphs.keys()]
            lg_graph_count = int(lg_body.get("graph_count") or 0) if isinstance(lg_body, dict) else 0
            lg_all_ready = bool(lg_body.get("all_ready")) if isinstance(lg_body, dict) else False
            lg_ok = (
                lg_code == 200
                and isinstance(lg_body, dict)
                and lg_body.get("status") == "ok"
                and lg_all_ready is True
                and lg_graph_count >= 2
            )
            checks["local_graphs"] = {
                "ok": lg_ok,
                "http_status": lg_code,
                "all_ready": lg_all_ready,
                "graph_count": lg_graph_count,
                "graph_ids": lg_graph_ids,
            }
            if not lg_ok:
                errors.append(f"GET /v2/local-graphs failed (HTTP {lg_code}, all_ready={lg_all_ready})")

            details = {
                "entrypoint": str(WATERFALL_LOCAL_SERVER_SCRIPT.relative_to(REPO_ROOT)).replace("\\", "/"),
                "runtime_mode": h_body.get("runtime_mode"),
                "state_store": h_body.get("state_store"),
                "active_fields": h_body.get("active_fields"),
                "endpoint_count": endpoint_count,
                "readiness_band": r_body.get("readiness_band"),
                "site_discovery_ok": sd_ok,
                "local_graphs_all_ready": lg_all_ready,
                "local_graph_count": lg_graph_count,
                "zero_gcp": True,
            }
        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {exc}")

    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    ok = not errors and all(bool(c.get("ok")) for c in checks.values()) and bool(checks)
    return {
        "service": "waterfall_v2_runner",
        "name": "Waterfall Content OS v2 Runner",
        "status": "ok" if ok else "error",
        "ok": ok,
        "elapsed_ms": elapsed_ms,
        "checks": checks,
        "details": details,
        "errors": errors,
    }


def run_checks(config: StackConfig) -> dict[str, Any]:
    """Run all 3 in-process smoke checks using an isolated temporary directory (plus optional E2E bridge)."""
    started = time.perf_counter()
    bridge_report: dict[str, Any] | None = None
    with tempfile.TemporaryDirectory(prefix="seo_local_stack_check_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        results = [
            check_root_seo_api(tmp_path),
            check_search_silo(tmp_path),
            check_waterfall_v2(tmp_path),
        ]
        if config.bridge_check:
            bridge_mod = _load_module_from_path(
                "local_stack_bridge_e2e",
                REPO_ROOT / "scripts" / "local_bridge_e2e.py",
            )
            bridge_report = bridge_mod.run_local_bridge_e2e(runtime_dir=tmp_path / "bridge_e2e")
            bridge_report["runtime_dir"] = None
            bridge_report["temp_runtime_cleaned"] = True
    services_ok = all(r["ok"] for r in results)
    all_ok = services_ok and (True if bridge_report is None else bool(bridge_report.get("ok")))
    report: dict[str, Any] = {
        "mode": "check",
        "status": "ok" if all_ok else "error",
        "all_ok": all_ok,
        "zero_gcp": True,
        "bridge_check": bool(config.bridge_check),
        "timestamp_utc": _utc_now_iso(),
        "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 2),
        "services": {r["service"]: r for r in results},
    }
    if bridge_report is not None:
        report["bridge_e2e"] = bridge_report
    return report


def probe_service_health(spec: ServiceSpec, timeout: float = DEFAULT_STATUS_TIMEOUT) -> dict[str, Any]:
    """Probe a single local service's /health endpoint with a short timeout."""
    started = time.perf_counter()
    req = urllib.request.Request(
        spec.health_url,
        headers={"Accept": "application/json", "User-Agent": "local-stack-status/1.0"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status_code = int(getattr(resp, "status", 200))
            raw = resp.read(8192).decode("utf-8", errors="replace")
            payload: Any = None
            try:
                payload = json.loads(raw)
            except Exception:
                payload = None
            health_val = payload.get("status") if isinstance(payload, dict) else None
            is_up = 200 <= status_code < 300
            return {
                "service": spec.key,
                "name": spec.name,
                "state": "UP" if is_up else "DOWN",
                "up": is_up,
                "url": spec.health_url,
                "ui_url": spec.ui_url,
                "port": spec.port,
                "http_status": status_code,
                "health_status": health_val,
                "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
                "error": None if is_up else f"HTTP {status_code}",
            }
    except urllib.error.HTTPError as exc:
        return {
            "service": spec.key,
            "name": spec.name,
            "state": "DOWN",
            "up": False,
            "url": spec.health_url,
            "ui_url": spec.ui_url,
            "port": spec.port,
            "http_status": exc.code,
            "health_status": None,
            "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
            "error": f"HTTP {exc.code}",
        }
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", None) or str(exc) or type(exc).__name__
        return {
            "service": spec.key,
            "name": spec.name,
            "state": "DOWN",
            "up": False,
            "url": spec.health_url,
            "ui_url": spec.ui_url,
            "port": spec.port,
            "http_status": None,
            "health_status": None,
            "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
            "error": str(reason),
        }


def run_status(config: StackConfig) -> dict[str, Any]:
    """Probe all 3 configured local service health endpoints."""
    specs = build_service_specs(config)
    probes = [probe_service_health(spec, timeout=config.timeout) for spec in specs]
    all_up = all(p["up"] for p in probes)
    return {
        "mode": "status",
        "status": "up" if all_up else "down",
        "all_up": all_up,
        "host": config.host,
        "timestamp_utc": _utc_now_iso(),
        "services": {p["service"]: p for p in probes},
    }


def _subprocess_creation_kwargs() -> dict[str, Any]:
    """Return platform-safe subprocess.Popen kwargs for clean process lifecycle teardown."""
    if os.name == "nt":
        flag = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        return {"creationflags": flag} if flag else {}
    return {"start_new_session": True}


def _normalize_proc_entries(
    procs: Mapping[str, subprocess.Popen[Any]]
    | Sequence[tuple[ServiceSpec | str, subprocess.Popen[Any]]]
    | Sequence[subprocess.Popen[Any]]
    | None,
) -> list[tuple[str, subprocess.Popen[Any]]]:
    """Normalize supported process collections into an ordered list of `(key, Popen)` pairs."""
    if procs is None:
        return []
    if isinstance(procs, Mapping):
        return [(str(key), proc) for key, proc in procs.items()]
    entries: list[tuple[str, subprocess.Popen[Any]]] = []
    for idx, item in enumerate(procs):
        if isinstance(item, tuple) and len(item) == 2:
            raw_key, proc = item
            key = raw_key.key if isinstance(raw_key, ServiceSpec) else str(raw_key)
            entries.append((key, proc))
        elif hasattr(item, "poll"):
            pid = getattr(item, "pid", None)
            entries.append((f"pid_{pid}" if pid is not None else f"proc_{idx}", item))
        else:
            raise TypeError(f"Unsupported process entry at index {idx}: {type(item).__name__}")
    return entries


def wait_for_stack_ready(
    specs: Sequence[ServiceSpec],
    *,
    timeout: float = 60.0,
    poll_interval: float = 0.5,
    procs: Mapping[str, subprocess.Popen[Any]]
    | Sequence[tuple[ServiceSpec | str, subprocess.Popen[Any]]]
    | Sequence[subprocess.Popen[Any]]
    | None = None,
) -> dict[str, Any]:
    """Poll `probe_service_health()` until all target specs report UP, a child exits, or timeout expires."""
    started = time.monotonic()
    timeout_s = max(0.0, float(timeout))
    interval_s = max(0.02, float(poll_interval))
    deadline = started + timeout_s
    spec_list = list(specs)
    proc_entries = _normalize_proc_entries(procs)
    last_probes: dict[str, dict[str, Any]] = {}

    def _exited_map() -> dict[str, int]:
        exited: dict[str, int] = {}
        for key, proc in proc_entries:
            rc = proc.poll()
            if rc is not None:
                exited[key] = rc
        return exited

    if not spec_list:
        return {
            "ready": True,
            "timed_out": False,
            "reason": "ready",
            "exited_processes": {},
            "elapsed_s": round(time.monotonic() - started, 3),
            "services": last_probes,
        }

    while True:
        exited = _exited_map()
        if exited:
            return {
                "ready": False,
                "timed_out": False,
                "reason": "process_exited",
                "exited_processes": exited,
                "elapsed_s": round(time.monotonic() - started, 3),
                "services": last_probes,
            }

        all_up = True
        for spec in spec_list:
            exited = _exited_map()
            if exited:
                return {
                    "ready": False,
                    "timed_out": False,
                    "reason": "process_exited",
                    "exited_processes": exited,
                    "elapsed_s": round(time.monotonic() - started, 3),
                    "services": last_probes,
                }
            remaining = max(0.1, deadline - time.monotonic())
            probe_timeout = min(1.0, remaining)
            probe = probe_service_health(spec, timeout=probe_timeout)
            last_probes[spec.key] = probe
            if not probe.get("up"):
                all_up = False

        exited = _exited_map()
        if exited:
            return {
                "ready": False,
                "timed_out": False,
                "reason": "process_exited",
                "exited_processes": exited,
                "elapsed_s": round(time.monotonic() - started, 3),
                "services": last_probes,
            }

        if all_up:
            return {
                "ready": True,
                "timed_out": False,
                "reason": "ready",
                "exited_processes": {},
                "elapsed_s": round(time.monotonic() - started, 3),
                "services": last_probes,
            }

        now = time.monotonic()
        if now >= deadline:
            return {
                "ready": False,
                "timed_out": True,
                "reason": "timeout",
                "exited_processes": _exited_map(),
                "elapsed_s": round(now - started, 3),
                "services": last_probes,
            }

        sleep_s = min(interval_s, max(0.0, deadline - now))
        if sleep_s > 0:
            time.sleep(sleep_s)


def _signal_process_tree(proc: subprocess.Popen[Any], *, force: bool) -> None:
    """Send a gentle terminate or hard kill to a process (and POSIX process group if leader)."""
    if proc.poll() is not None:
        return
    if os.name != "nt":
        pid = getattr(proc, "pid", None)
        if isinstance(pid, int) and pid > 0 and hasattr(os, "getpgid") and hasattr(os, "killpg"):
            try:
                if os.getpgid(pid) == pid:
                    os.killpg(pid, signal.SIGKILL if force else signal.SIGTERM)
                    return
            except (ProcessLookupError, PermissionError, OSError):
                pass
    try:
        if force:
            proc.kill()
        else:
            proc.terminate()
    except OSError:
        pass


def terminate_processes(
    procs: Mapping[str, subprocess.Popen[Any]]
    | Sequence[tuple[ServiceSpec | str, subprocess.Popen[Any]]]
    | Sequence[subprocess.Popen[Any]],
    *,
    grace_seconds: float = 5.0,
) -> dict[str, int | None]:
    """Cleanly terminate spawned local server processes on Windows and POSIX.

    Sends a gentle terminate signal first, waits up to `grace_seconds` for clean
    shutdown, and escalates to `kill()` only for processes still alive.
    Returns a mapping of process key -> final exit code (`proc.poll()`).
    """
    entries = _normalize_proc_entries(procs)
    for _key, proc in entries:
        if proc.poll() is None:
            _signal_process_tree(proc, force=False)

    deadline = time.monotonic() + max(0.0, float(grace_seconds))
    for _key, proc in entries:
        if proc.poll() is None:
            remaining = max(0.0, deadline - time.monotonic())
            try:
                proc.wait(timeout=remaining)
            except (subprocess.TimeoutExpired, OSError):
                pass

    for _key, proc in entries:
        if proc.poll() is None:
            _signal_process_tree(proc, force=True)
            try:
                proc.wait(timeout=2.0)
            except (subprocess.TimeoutExpired, OSError):
                pass

    return {key: proc.poll() for key, proc in entries}


def _terminate_children(
    procs: list[tuple[ServiceSpec, subprocess.Popen[Any]]],
    grace_seconds: float = 5.0,
) -> dict[str, int | None]:
    """Terminate all running child processes gracefully, escalating to kill on timeout."""
    return terminate_processes(procs, grace_seconds=grace_seconds)


def _maybe_preload_costs_contracts_silo_pack(runtime_dir: Path) -> None:
    """Idempotently restore the saved Costs & Contracts Silo SEO research pack if DBs are empty."""
    pack_path = REPO_ROOT / "docs" / "costs_contracts_silo_research" / "combined_silo_research_pack.json"
    compiler_path = REPO_ROOT / "scripts" / "compile_and_ingest_costs_contracts_silo_research.py"
    if not pack_path.exists() or not compiler_path.exists():
        return
    try:
        mod = _load_module_from_path("cc_silo_research_preloader", compiler_path)
        res = mod.ingest_saved_pack_to_runtime(runtime_dir, force=False)
        dbs = res.get("databases") or {}
        summary = ", ".join(f"{k}:{v.get('status')}" for k, v in dbs.items())
        print(f"[local-stack] Costs & Contracts Silo pack preload: {res.get('status')} ({summary})", flush=True)
    except Exception as exc:
        print(f"[local-stack] WARN: Silo pack auto-preload skipped: {type(exc).__name__}: {exc}", flush=True)


def run_serve(config: StackConfig) -> int:
    """Launch all 3 local services and supervise them until Ctrl-C / SIGTERM."""
    ensure_runtime_directories(config.runtime_dir)
    _maybe_preload_costs_contracts_silo_pack(config.runtime_dir)
    specs = build_service_specs(config)

    print("Local SEO/GEO Stack (Zero GCP / Zero Paid APIs)", flush=True)
    print(f"Runtime data dir : {config.runtime_dir}", flush=True)
    print("-" * 72, flush=True)
    for spec in specs:
        print(
            f"  {spec.name:<34} | {spec.base_url}  (health: {spec.health_url} | UI: {spec.ui_url}) [{spec.server_type}]",
            flush=True,
        )
    print("-" * 72, flush=True)
    print("Search Silo local API token configured (redacted). Press Ctrl-C to stop all services.", flush=True)

    stop_requested = False

    def _handle_signal(_signum: int, _frame: Any) -> None:
        nonlocal stop_requested
        stop_requested = True

    prev_sigint = signal.getsignal(signal.SIGINT)
    prev_sigterm = signal.getsignal(signal.SIGTERM) if hasattr(signal, "SIGTERM") else None
    signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_signal)

    procs: list[tuple[ServiceSpec, subprocess.Popen[Any]]] = []
    exit_code = 0
    popen_kwargs = _subprocess_creation_kwargs()
    try:
        for spec in specs:
            proc = subprocess.Popen(
                list(spec.command),
                cwd=str(spec.cwd),
                env=spec.env,
                **popen_kwargs,
            )
            procs.append((spec, proc))

        while not stop_requested:
            for spec, proc in procs:
                rc = proc.poll()
                if rc is not None:
                    print(
                        f"[local-stack] {spec.name} exited unexpectedly with code {rc}; shutting down remaining services.",
                        file=sys.stderr,
                        flush=True,
                    )
                    exit_code = rc if rc != 0 else 1
                    stop_requested = True
                    break
            if not stop_requested:
                time.sleep(0.25)
    except KeyboardInterrupt:
        stop_requested = True
    finally:
        print("\n[local-stack] Stopping all local services...", flush=True)
        terminate_processes(procs)
        signal.signal(signal.SIGINT, prev_sigint)
        if prev_sigterm is not None and hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, prev_sigterm)
        print("[local-stack] All local services stopped.", flush=True)

    return exit_code


def format_report_table(report: Mapping[str, Any]) -> str:
    """Format a --check or --status report as a human-readable ASCII table."""
    mode = report.get("mode", "check")
    services = report.get("services") or {}
    lines: list[str] = []

    if mode == "status":
        lines.append("SERVICE                             | STATE | PORT | LATENCY  | URL / DETAIL")
        lines.append("-" * 92)
        for item in services.values():
            name = str(item.get("name") or item.get("service"))[:35]
            state = str(item.get("state") or "DOWN")
            port = str(item.get("port") or "-")
            lat = f"{item.get('latency_ms', 0):.1f}ms"
            detail = item.get("url") if item.get("up") else f"{item.get('url')} ({item.get('error')})"
            lines.append(f"{name:<35} | {state:<5} | {port:<4} | {lat:<8} | {detail}")
        lines.append("-" * 92)
        lines.append(f"OVERALL: {'ALL UP' if report.get('all_up') else 'DEGRADED / DOWN'}")
        return "\n".join(lines)

    lines.append("SERVICE                             | STATUS | ELAPSED  | SUMMARY")
    lines.append("-" * 96)
    for item in services.values():
        name = str(item.get("name") or item.get("service"))[:35]
        status = "PASS" if item.get("ok") else "FAIL"
        elapsed = f"{item.get('elapsed_ms', 0):.1f}ms"
        details = item.get("details") or {}
        if item.get("ok"):
            if item.get("service") == "root_seo_api":
                summary = f"health=healthy, ready=ready, openapi_routes={details.get('route_count')}"
            elif item.get("service") == "search_silo_studio":
                summary = (
                    f"health=ok, studio_html=ok, preload={details.get('preset_brand')} "
                    f"(roadmap={details.get('roadmap_steps')}, artifacts={details.get('documented_artifacts')})"
                )
            elif item.get("service") == "waterfall_v2_runner":
                summary = (
                    f"health=ok, readiness={details.get('readiness_band')}, "
                    f"endpoints={details.get('endpoint_count')}, fields={details.get('active_fields')}"
                )
            else:
                summary = "ok"
        else:
            summary = "; ".join(str(e) for e in (item.get("errors") or ["failed"]))
        lines.append(f"{name:<35} | {status:<6} | {elapsed:<8} | {summary}")
    bridge = report.get("bridge_e2e")
    if isinstance(bridge, Mapping):
        b_status = "PASS" if bridge.get("ok") else "FAIL"
        b_elapsed = f"{float(bridge.get('elapsed_ms') or 0.0):.1f}ms"
        if bridge.get("ok"):
            b_stages = bridge.get("stages") or {}
            s3_eps = (b_stages.get("step3_root_seo_validation") or {}).get("endpoints") or {}
            v_score = (s3_eps.get("validation_audit") or {}).get("seo_quality_score")
            g_score = (s3_eps.get("geo_optimizer_audit") or {}).get("composite_geo_score")
            b_summary = f"3-app E2E bridge ok (validation={v_score}, geo={g_score}, synthetic_demo={bridge.get('synthetic_demo')})"
        else:
            b_summary = "3-app E2E bridge failed"
        lines.append(f"{'3-App Local E2E Bridge':<35} | {b_status:<6} | {b_elapsed:<8} | {b_summary}")
    lines.append("-" * 96)
    lines.append(
        f"OVERALL: {'ALL 3 SERVICES PASSED' if report.get('all_ok') else 'CHECK FAILED'} "
        f"(zero_gcp={report.get('zero_gcp')}, total={report.get('elapsed_ms', 0):.1f}ms)"
    )
    return "\n".join(lines)


def redact_env_summary(env: Mapping[str, str]) -> dict[str, str]:
    """Return a safe copy of an environment dictionary with secret values masked."""
    out: dict[str, str] = {}
    for k, v in env.items():
        if k in _SECRET_ENV_KEYS or any(tok in k.upper() for tok in ("TOKEN", "SECRET", "KEY", "PASSWORD")):
            out[k] = "<redacted>" if v else ""
        else:
            out[k] = v
    return out


def main(argv: list[str] | None = None) -> int:
    config = parse_args(argv)
    if config.mode == "serve":
        return run_serve(config)

    if config.mode == "status":
        report = run_status(config)
        if config.json_output:
            print(json.dumps(report, indent=2, allow_nan=False))
        else:
            print(format_report_table(report))
        return 0 if report["all_up"] else 1

    report = run_checks(config)
    if config.json_output:
        print(json.dumps(report, indent=2, allow_nan=False))
    else:
        print(format_report_table(report))
    return 0 if report["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
