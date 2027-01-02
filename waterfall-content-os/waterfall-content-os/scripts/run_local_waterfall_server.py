#!/usr/bin/env python3
"""
Turnkey Local PC HTTP Server Launcher for Enterprise Waterfall v2.

Boots `scripts/waterfall_v2_cloudrun_server.py` 100% locally with zero GCP/GCS
spend by wiring `LocalStateStore` for atomic CAS checkpoints, human-review
approval ledgers, and published deliverables, mounting `/v2/studio`, and
enabling localhost CORS.
"""

from __future__ import annotations

import argparse
import copy
import html as html_lib
import importlib.util
import inspect
import ipaddress
import json
import math
import os
import re
import sys
import threading
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
APP_ROOT = SCRIPT_DIR.parent

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from langfuse_client_v2 import load_local_traces  # noqa: E402
from local_env_loader import (  # noqa: E402
    KNOWN_SECRET_VARS,
    get_redacted_local_config,
    is_secret_key,
    load_local_env_files,
)
from local_llm_router import LocalLLMRouter, is_prohibited_sft_model  # noqa: E402
from local_state_store import DEFAULT_STATE_DIR, LocalStateStore  # noqa: E402
import evidence_interview_engine  # noqa: E402
import l4_904_evidence_gate  # noqa: E402
import local_cms_pusher  # noqa: E402
import site_discovery  # noqa: E402
import site_evidence_crawler  # noqa: E402

_STUDIO_CACHE: dict[str, tuple[int, Any]] = {}
_GRAPHS_CACHE: dict[str, tuple[int, Any]] = {}
_REQUEST_MODEL_STATE = threading.local()
_LOCALHOST_ORIGINS = frozenset({"localhost", "127.0.0.1", "::1"})
_TRACE_SECRET_FIELD_EXACT = frozenset(
    {
        "api_key",
        "apikey",
        "x-api-key",
        "x_api_key",
        "secret",
        "secret_key",
        "secretkey",
        "public_key",
        "publickey",
        "private_key",
        "privatekey",
        "access_token",
        "refresh_token",
        "auth_token",
        "bearer_token",
        "id_token",
        "token",
        "password",
        "passwd",
        "authorization",
        "cookie",
        "set-cookie",
        "client_secret",
        "webhook_secret",
    }
)
_TRACE_SECRET_FIELD_SUFFIXES = (
    "_api_key",
    "_secret_key",
    "_secret",
    "_password",
    "_passwd",
    "_access_token",
    "_refresh_token",
    "_auth_token",
    "_bearer_token",
    "_private_key",
    "_public_key",
)
_TRACE_SECRET_ENV_NAMES_LOWER = frozenset(k.lower() for k in KNOWN_SECRET_VARS)
_TRACE_BEARER_RE = re.compile(r"(?i)\b(Bearer)\s+[A-Za-z0-9._\-~+/=]{6,}")
_TRACE_BASIC_RE = re.compile(r"(?i)\b(Basic)\s+[A-Za-z0-9+/=]{8,}")
_TRACE_KEY_PATTERN_RE = re.compile(
    r"\b(?:sk-(?:proj-|or-v1-|ant-|lf-|deepseek-|qwen-|proxy-)?|pk-lf-|AIza)[A-Za-z0-9_\-]{8,}\b"
)
_TRACE_SECRET_KEY_SUBSTRINGS: tuple[str, ...] = (
    "api_key",
    "apikey",
    "secret",
    "token",
    "password",
    "passwd",
    "authorization",
    "credential",
    "private_key",
    "bearer",
)
_TRACE_NON_SECRET_TOKEN_KEYS: frozenset[str] = frozenset(
    {
        "tokens",
        "max_tokens",
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
        "input_tokens",
        "output_tokens",
        "cached_tokens",
        "reasoning_tokens",
        "thinking_tokens",
        "token_count",
        "token_usage",
        "estimated_tokens",
    }
)


def _load_module_from_path(module_name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    if not spec or not spec.loader:
        raise RuntimeError(f"Unable to load module spec from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _try_load_studio_module() -> Any | None:
    """Dynamically load `scripts/local_studio_ui.py` if present (reloads on mtime change)."""
    studio_path = SCRIPT_DIR / "local_studio_ui.py"
    if not studio_path.exists():
        return None
    mtime_ns = studio_path.stat().st_mtime_ns
    cached = _STUDIO_CACHE.get("local_studio_ui")
    if cached is not None and cached[0] == mtime_ns:
        return cached[1]
    mod = _load_module_from_path("wf2_local_studio_ui", studio_path)
    _STUDIO_CACHE["local_studio_ui"] = (mtime_ns, mod)
    return mod


def _try_load_local_graphs_module() -> Any | None:
    """Dynamically load `scripts/local_graph_endpoints.py` if present (reloads on mtime change)."""
    graphs_path = SCRIPT_DIR / "local_graph_endpoints.py"
    if not graphs_path.exists():
        _GRAPHS_CACHE.pop("local_graph_endpoints", None)
        return None
    mtime_ns = graphs_path.stat().st_mtime_ns
    cached = _GRAPHS_CACHE.get("local_graph_endpoints")
    if cached is not None and cached[0] == mtime_ns:
        return cached[1]
    mod = _load_module_from_path("wf2_local_graph_endpoints", graphs_path)
    _GRAPHS_CACHE["local_graph_endpoints"] = (mtime_ns, mod)
    return mod


def _render_fallback_studio_html(api_base: str = "", reason: str = "") -> str:
    esc = html_lib.escape
    note = f"<p class='muted'>Fallback UI active ({esc(reason)}).</p>" if reason else ""
    base = esc(api_base)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Enterprise Waterfall v2 — Local PC Studio</title>
<style>
body{{background:#0d1117;color:#e6edf3;font-family:system-ui,-apple-system,sans-serif;margin:0;padding:28px;line-height:1.5}}
.card{{background:#161b22;border:1px solid #30363d;border-radius:10px;padding:18px;max-width:760px}}
.muted{{color:#8b949e;font-size:.9rem}}
a{{color:#58a6ff;margin-right:14px;text-decoration:none}}
a:hover{{text-decoration:underline}}
code{{background:#0d1117;padding:2px 6px;border-radius:4px}}
</style>
</head>
<body>
<div class="card">
  <h1>Enterprise Waterfall v2 — Local PC Studio</h1>
  <p>Running 100% locally with <code>LocalStateStore</code> (zero GCP/GCS spend).</p>
  {note}
  <p>
    <a href="{base}/health">Health</a>
    <a href="{base}/v2/system-readiness">System Readiness</a>
    <a href="{base}/v2/column-wiring-audit">60-Column Wiring Audit</a>
    <a href="{base}/v2/dashboard">Control Center Dashboard</a>
    <a href="{base}/v2/published-artifacts">Local Artifacts</a>
    <a href="{base}/v2/local-traces">Local Traces</a>
  </p>
</div>
</body>
</html>
"""


def render_local_studio_html(api_base: str = "") -> tuple[str, str]:
    """Return `(html_string, source_tag)` using `local_studio_ui.render_studio_html()` or fallback."""
    try:
        mod = _try_load_studio_module()
        if mod is not None and callable(getattr(mod, "render_studio_html", None)):
            fn = mod.render_studio_html
            sig = inspect.signature(fn)
            if "api_base" in sig.parameters:
                html_str = fn(api_base=api_base)
            else:
                html_str = fn()
            if isinstance(html_str, str) and html_str.strip():
                return html_str, "local_studio_ui"
    except Exception as exc:
        return _render_fallback_studio_html(api_base=api_base, reason=f"{type(exc).__name__}: {exc}"), "fallback_error"
    return _render_fallback_studio_html(api_base=api_base, reason="local_studio_ui.py not present"), "fallback"


def wire_local_state_store(server_mod: Any, state_store: LocalStateStore) -> None:
    """
    Bind `LocalStateStore` into a loaded `waterfall_v2_cloudrun_server` module instance
    so all checkpoints, approval ledgers, job records, and deliverable bundles persist
    to local disk without any GCS/GCP metadata network calls.
    """
    assemble_mod = server_mod.ASSEMBLE_MOD
    gcs_read_error_cls = server_mod.GCSReadError

    def _local_read_json_from_gcs(
        bucket: str,
        obj_name: str,
        timeout: float = 5.0,
        *,
        meta_out: dict[str, Any] | None = None,
    ) -> Any | None:
        return state_store.read_json(
            bucket,
            obj_name,
            timeout=timeout,
            meta_out=meta_out,
            error_cls=gcs_read_error_cls,
        )

    def _local_upload_bytes_to_gcs(
        objects: list[tuple[str, bytes, str]],
        bucket_name: str | None = None,
        prefix: str | None = None,
        dry_run: bool | None = None,
        if_generation_match: int | str | None = None,
    ) -> dict[str, Any]:
        return state_store.upload_bytes(
            objects,
            bucket_name=bucket_name,
            prefix=prefix,
            dry_run=dry_run,
            if_generation_match=if_generation_match,
        )

    def _local_upload_deliverable_bundle_to_gcs(
        compiled: dict[str, Any],
        bucket_name: str | None = None,
        prefix: str | None = None,
        dry_run: bool | None = None,
    ) -> dict[str, Any]:
        return state_store.upload_deliverable_bundle(
            compiled,
            bucket_name=bucket_name,
            prefix=prefix,
            dry_run=dry_run,
        )

    assemble_mod.read_json_from_gcs = _local_read_json_from_gcs
    assemble_mod.upload_bytes_to_gcs = _local_upload_bytes_to_gcs
    assemble_mod.upload_deliverable_bundle_to_gcs = _local_upload_deliverable_bundle_to_gcs
    server_mod._LOCAL_STATE_STORE = state_store

    stage_runner = getattr(server_mod, "STAGE_RUNNER", None)
    if stage_runner is not None and callable(getattr(stage_runner, "_get_langfuse_client", None)):
        orig_get_langfuse_client = stage_runner._get_langfuse_client

        def _local_get_langfuse_client(dry_run: bool) -> Any:
            client = orig_get_langfuse_client(dry_run)
            if (
                client is not None
                and getattr(client, "local_trace_path", None) is None
                and getattr(client, "dry_run", False)
            ):
                client.local_trace_path = _resolve_local_traces_path(state_store)
            return client

        stage_runner._get_langfuse_client = _local_get_langfuse_client


def make_local_router_executor(stage_runner_mod: Any, llm_router: LocalLLMRouter) -> Any:
    """Build a `STAGE_RUNNER` executor callable backed by `LocalLLMRouter`."""

    def _exec(
        field_def: dict[str, Any],
        model_cfg: dict[str, Any],
        rendered_prompt: str,
        state: dict[str, Any],
    ) -> Any:
        st_ctx_by_id, st_ctx_by_name = stage_runner_mod._state_context_maps(state)
        rendered_si = stage_runner_mod.render_system_instruction(field_def, st_ctx_by_name, st_ctx_by_id)
        system_content = (
            rendered_si
            if isinstance(rendered_si, str)
            else json.dumps(rendered_si, ensure_ascii=False, allow_nan=False)
        )
        temperature = float(model_cfg.get("temperature") if model_cfg.get("temperature") is not None else 0.2)
        raw_max_tokens = model_cfg.get("max_tokens")
        max_tokens = int(raw_max_tokens) if raw_max_tokens is not None and int(raw_max_tokens) >= 16_384 else None
        override_model = getattr(_REQUEST_MODEL_STATE, "llm_model", None)
        cfg_model = str(model_cfg.get("primary") or model_cfg.get("model") or "").strip() or None
        chosen_model = override_model or cfg_model
        result = llm_router.complete(
            [
                {"role": "system", "content": system_content},
                {"role": "user", "content": rendered_prompt},
            ],
            model=chosen_model,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return stage_runner_mod._coerce_field_output(result.get("content", ""), field_def.get("output_type"))

    setattr(_exec, "_local_llm_router", llm_router)
    return _exec


def wire_local_llm_router(server_mod: Any, llm_router: LocalLLMRouter) -> None:
    """
    Wire `LocalLLMRouter` into `server_mod.STAGE_RUNNER` in memory so `dry_run=False`
    calls automatically route through configured local providers (API keys or Ollama)
    without requiring `LLM_PROXY_URL` or touching `run_enterprise_waterfall_7stage.py`.
    """
    stage_runner = server_mod.STAGE_RUNNER
    orig_run_stage = stage_runner.run_stage
    orig_run_pipeline = stage_runner.run_pipeline

    def _wrapped_run_stage(*args: Any, **kwargs: Any) -> Any:
        dry_run = bool(kwargs.get("dry_run", True))
        if not dry_run and kwargs.get("executor") is None and llm_router.select_candidates():
            kwargs["executor"] = make_local_router_executor(stage_runner, llm_router)
        return orig_run_stage(*args, **kwargs)

    def _wrapped_run_pipeline(*args: Any, **kwargs: Any) -> Any:
        dry_run = bool(kwargs.get("dry_run", True))
        if not dry_run and kwargs.get("executor") is None and llm_router.select_candidates():
            kwargs["executor"] = make_local_router_executor(stage_runner, llm_router)
        return orig_run_pipeline(*args, **kwargs)

    stage_runner.run_stage = _wrapped_run_stage
    stage_runner.run_pipeline = _wrapped_run_pipeline


def load_local_server_module(
    state_store: LocalStateStore,
    *,
    llm_router: LocalLLMRouter | None = None,
    instance_tag: str | None = None,
) -> Any:
    """Load an isolated `waterfall_v2_cloudrun_server` module wired to `state_store` and `llm_router`."""
    tag = instance_tag or uuid.uuid4().hex[:8]
    server_path = SCRIPT_DIR / "waterfall_v2_cloudrun_server.py"
    server_mod = _load_module_from_path(f"wf2_local_server_{tag}", server_path)
    wire_local_state_store(server_mod, state_store)
    if llm_router is not None:
        wire_local_llm_router(server_mod, llm_router)
    return server_mod


def _sanitize_content_disposition_filename(filename: str) -> str:
    cleaned = "".join(ch for ch in str(filename or "artifact") if ord(ch) >= 32 and ch not in ('"', "\\", "/", ";"))
    cleaned = cleaned.strip()
    return cleaned or "artifact"


def _resolve_local_traces_path(state_store: LocalStateStore) -> Path:
    """Resolve the offline Langfuse JSONL path from env override or `<state_store.root_dir>/traces/`."""
    env_val = os.getenv("WATERFALL_LOCAL_TRACES_FILE", "").strip()
    if env_val:
        return Path(env_val).expanduser()
    return (state_store.root_dir / "traces" / "langfuse_local_traces.jsonl").resolve()


def _is_secret_trace_key(key: str) -> bool:
    low = str(key or "").strip().lower().replace("-", "_")
    if not low:
        return False
    if low in _TRACE_NON_SECRET_TOKEN_KEYS or low.endswith("_tokens"):
        return False
    return any(tok in low for tok in _TRACE_SECRET_KEY_SUBSTRINGS)


_MAX_TRACE_DEPTH = 32


def _reject_nonfinite_json_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {token!r}")


def _sanitize_json_value(value: Any, _depth: int = 0) -> Any:
    """Convert non-finite floats to None and cap nesting depth for strict RFC 8259 JSON."""
    if _depth > _MAX_TRACE_DEPTH:
        return "[TRUNCATED]"
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {str(k): _sanitize_json_value(v, _depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_json_value(item, _depth + 1) for item in value]
    return value


def _redact_trace_secrets(value: Any, _depth: int = 0) -> Any:
    """Recursively redact secret-looking keys and sanitize non-finite floats from offline trace payloads."""
    if _depth > _MAX_TRACE_DEPTH:
        return "[TRUNCATED]"
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            if _is_secret_trace_key(key_str):
                out[key_str] = "[REDACTED]"
            else:
                out[key_str] = _redact_trace_secrets(v, _depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [_redact_trace_secrets(item, _depth + 1) for item in value]
    return value


def _resolve_local_traces_file(state_store: LocalStateStore) -> Path:
    """Resolve the offline Langfuse JSONL trace file path."""
    env_val = os.getenv("WATERFALL_LOCAL_TRACES_FILE", "").strip()
    if env_val:
        return Path(env_val).expanduser()
    primary = state_store.root_dir / "traces" / "langfuse_traces.jsonl"
    if primary.is_file():
        return primary
    alt = state_store.root_dir / "traces" / "langfuse_local_traces.jsonl"
    if alt.is_file():
        return alt
    return primary


def _collect_env_secret_values() -> tuple[str, ...]:
    """Collect configured non-empty secret env values so trace outputs never echo them."""
    vals: set[str] = set()
    for key, raw_val in os.environ.items():
        if key in KNOWN_SECRET_VARS or is_secret_key(key):
            cleaned = str(raw_val or "").strip()
            if len(cleaned) >= 8:
                vals.add(cleaned)
    return tuple(sorted(vals, key=len, reverse=True))


def _is_trace_secret_field(key: str) -> bool:
    low = str(key or "").strip().lower()
    if not low:
        return False
    if low in _TRACE_SECRET_FIELD_EXACT or low in _TRACE_SECRET_ENV_NAMES_LOWER:
        return True
    return any(low.endswith(sfx) for sfx in _TRACE_SECRET_FIELD_SUFFIXES)


def _redact_trace_string(text: str, secret_values: tuple[str, ...]) -> str:
    out = text
    for sec in secret_values:
        if sec in out:
            out = out.replace(sec, "[REDACTED]")
    out = _TRACE_BEARER_RE.sub(r"\1 [REDACTED]", out)
    out = _TRACE_BASIC_RE.sub(r"\1 [REDACTED]", out)
    out = _TRACE_KEY_PATTERN_RE.sub("[REDACTED]", out)
    return out


def _redact_trace_payload(value: Any, secret_values: tuple[str, ...], _depth: int = 0) -> Any:
    if _depth > _MAX_TRACE_DEPTH:
        return "[TRUNCATED]"
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, str):
        return _redact_trace_string(value, secret_values)
    if isinstance(value, (list, tuple)):
        return [_redact_trace_payload(item, secret_values, _depth + 1) for item in value]
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for k, v in value.items():
            sk = str(k)
            if _is_trace_secret_field(sk):
                cleaned[sk] = "[REDACTED]" if v not in (None, "") else v
            else:
                cleaned[sk] = _redact_trace_payload(v, secret_values, _depth + 1)
        return cleaned
    return value


def _cors_origin_for(headers: dict[str, str] | None) -> str | None:
    """Allow CORS strictly for localhost origins (and `null` for local file:// Studio HTML)."""
    if not headers:
        return None
    origin = ""
    for k, v in headers.items():
        if str(k).lower() == "origin":
            origin = str(v).strip()
            break
    if not origin:
        return None
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in origin):
        return None
    if origin.lower() == "null":
        return "null"
    try:
        parsed = urllib.parse.urlsplit(origin)
        _ = parsed.port
    except ValueError:
        return None
    if parsed.scheme.lower() not in ("http", "https"):
        return None
    host = (parsed.hostname or "").lower()
    if host in _LOCALHOST_ORIGINS:
        return origin
    return None


def _validate_site_url_or_domain(raw_value: Any, field_name: str) -> tuple[str, str, str | None]:
    """Validate and normalize a domain or http(s) URL. Returns `(domain, base_url, error)`."""
    if not isinstance(raw_value, str):
        return "", "", f"Field {field_name!r} must be a string."
    cleaned = raw_value.strip()
    if not cleaned:
        return "", "", None
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        return "", "", f"Field {field_name!r} must not contain whitespace or control characters."

    has_scheme = "://" in cleaned
    candidate = cleaned if has_scheme else f"https://{cleaned}"
    try:
        parsed = urllib.parse.urlsplit(candidate)
        _ = parsed.port
    except ValueError as exc:
        return "", "", f"Invalid URL/domain in {field_name!r}: {exc}"

    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        return "", "", f"Field {field_name!r} must use http or https scheme."
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or ".." in host or host.startswith(".") or host.startswith("-"):
        return "", "", f"Invalid hostname in {field_name!r}."
    if parsed.username or parsed.password:
        return "", "", f"Field {field_name!r} must not embed credentials."

    port_suffix = f":{parsed.port}" if parsed.port is not None else ""
    host_fmt = f"[{host}]" if ":" in host else host
    base_url = f"{scheme}://{host_fmt}{port_suffix}"
    return host, base_url, None


def handle_site_discovery_request(body: dict[str, Any] | None) -> tuple[int, dict[str, Any]]:
    """Deterministically build a `site_discovery_v1` plan and normalized evidence summary."""
    if body is None or not isinstance(body, dict):
        return 400, {"status": "error", "error": "Request body must be a JSON object."}
    if not body:
        return 400, {
            "status": "error",
            "error": (
                "Missing required site discovery input: provide at least one of domain, url, "
                "site_base_url, site_type, site_description, topic, keyword, research_brief, "
                "or evidence_items/first_party_evidence."
            ),
        }

    profile_raw = body.get("profile")
    if profile_raw is not None and not isinstance(profile_raw, dict):
        return 400, {"status": "error", "error": "Field 'profile' must be a JSON object."}
    profile: dict[str, Any] = dict(profile_raw) if isinstance(profile_raw, dict) else {}

    # Merge top-level profile keys while excluding transport/meta keys handled separately.
    reserved_keys = {
        "profile",
        "research_brief",
        "first_party_evidence",
        "evidence_items",
        "evidence",
        "required_categories",
        "max_prompt_chars",
        "domain",
        "url",
        "site_url",
    }
    for k, v in body.items():
        if k not in reserved_keys:
            profile[k] = v

    # Validate and normalize domain / url / site_url / site_base_url inputs.
    normalized_domain = ""
    normalized_base_url = ""
    for url_key in ("site_base_url", "url", "site_url", "domain"):
        if url_key in body and body[url_key] is not None:
            dom, base_url, err = _validate_site_url_or_domain(body[url_key], url_key)
            if err:
                return 400, {"status": "error", "error": err}
            if dom and not normalized_domain:
                normalized_domain = dom
            if base_url and not normalized_base_url:
                normalized_base_url = base_url
        elif url_key in profile and profile[url_key] is not None and url_key == "site_base_url":
            dom, base_url, err = _validate_site_url_or_domain(profile[url_key], "profile.site_base_url")
            if err:
                return 400, {"status": "error", "error": err}
            if dom and not normalized_domain:
                normalized_domain = dom
            if base_url and not normalized_base_url:
                normalized_base_url = base_url

    if normalized_base_url:
        profile["site_base_url"] = normalized_base_url

    # Validate optional site_type against canonical SITE_TYPES allowlist.
    if "site_type" in profile and profile["site_type"] is not None:
        raw_st = profile["site_type"]
        if not isinstance(raw_st, str):
            return 400, {"status": "error", "error": "Field 'site_type' must be a string."}
        norm_st = raw_st.strip().lower()
        if norm_st:
            if norm_st not in site_discovery.SITE_TYPES:
                return 400, {
                    "status": "error",
                    "error": (
                        f"Unsupported site_type {raw_st!r}. "
                        f"Allowed values: {', '.join(site_discovery.SITE_TYPES)}."
                    ),
                }
            profile["site_type"] = norm_st
        else:
            profile.pop("site_type", None)

    # Validate optional content_type.
    content_type = body.get("content_type")
    if content_type is not None:
        if not isinstance(content_type, str):
            return 400, {"status": "error", "error": "Field 'content_type' must be a string."}
        content_type = content_type.strip() or None

    # Validate optional research_brief.
    research_brief = body.get("research_brief")
    if research_brief is not None and not isinstance(research_brief, dict):
        return 400, {"status": "error", "error": "Field 'research_brief' must be a JSON object."}

    # Resolve & validate optional evidence input aliases.
    raw_evidence: Any = None
    for ev_key in ("first_party_evidence", "evidence_items", "evidence"):
        if ev_key in body and body[ev_key] is not None:
            cand = body[ev_key]
            if not isinstance(cand, (list, dict, str)):
                return 400, {
                    "status": "error",
                    "error": f"Field {ev_key!r} must be a list, object, or string.",
                }
            raw_evidence = cand
            break

    # Validate optional required_categories.
    required_categories = body.get("required_categories")
    if required_categories is not None:
        if isinstance(required_categories, str):
            if not required_categories.strip():
                required_categories = []
        elif isinstance(required_categories, list):
            if not all(isinstance(item, str) for item in required_categories):
                return 400, {
                    "status": "error",
                    "error": "Field 'required_categories' must contain only strings.",
                }
        else:
            return 400, {
                "status": "error",
                "error": "Field 'required_categories' must be a list of strings.",
            }

    # Validate optional max_prompt_chars.
    max_prompt_chars = 2000
    if "max_prompt_chars" in body and body["max_prompt_chars"] is not None:
        raw_max = body["max_prompt_chars"]
        if isinstance(raw_max, bool) or not isinstance(raw_max, int) or raw_max < 100 or raw_max > 8000:
            return 400, {
                "status": "error",
                "error": "Field 'max_prompt_chars' must be an integer between 100 and 8000.",
            }
        max_prompt_chars = raw_max

    plan = site_discovery.build_site_discovery_plan(
        profile_or_state=profile,
        research_brief=research_brief,
        first_party_evidence=raw_evidence,
        required_categories=required_categories,
        content_type=content_type,
    )
    has_explicit_site_type = bool(profile.get("site_type"))
    if not (
        plan.get("has_profile_signals")
        or normalized_domain
        or normalized_base_url
        or has_explicit_site_type
    ):
        return 400, {
            "status": "error",
            "error": (
                "No usable site discovery signals found: supply at least one non-empty value for "
                "domain, url, site_base_url, site_type, site_description, topic, keyword, "
                "research_brief, or evidence_items/first_party_evidence."
            ),
        }

    ev = plan["evidence"]
    prompt_block = site_discovery.format_site_discovery_prompt_block(plan, max_chars=max_prompt_chars)
    return 200, {
        "status": "ok",
        "schema_version": site_discovery.SCHEMA_VERSION,
        "runtime_mode": "local",
        "zero_gcp": True,
        "zero_network": True,
        "domain": normalized_domain,
        "site_base_url": normalized_base_url,
        "site_type": plan["site_type"],
        "site_type_confidence": plan["site_type_confidence"],
        "discovery_summary": plan["discovery_summary"],
        "evidence_summary": {
            "canonical_count": ev["canonical_count"],
            "raw_count": ev["raw_count"],
            "has_evidence": ev["has_evidence"],
            "coverage_ratio": ev["coverage_ratio"],
            "is_sufficient_for_claims": ev["is_sufficient_for_claims"],
            "supplied_categories": list(ev["supplied_categories"]),
            "missing_categories": list(ev["missing_categories"]),
            "required_categories": list(ev["required_categories"]),
            "sources_present": list(ev["sources_present"]),
            "parse_warning": ev["parse_warning"],
        },
        "plan": plan,
        "prompt_block": prompt_block,
    }


def _has_control_or_null(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def _has_path_traversal(raw_path: str) -> bool:
    posix_parts = PurePosixPath(raw_path.replace("\\", "/")).parts
    win_parts = PureWindowsPath(raw_path).parts
    return any(part == ".." for part in posix_parts) or any(part == ".." for part in win_parts)


def _resolve_required_site_url(payload: dict[str, Any]) -> tuple[str, str, str | None]:
    """Validate and extract required `site_url` (accepting url/site_base_url/domain aliases)."""
    for key in ("site_url", "url", "site_base_url", "domain"):
        if key in payload and payload[key] is not None:
            raw_val = payload[key]
            dom, base_url, err = _validate_site_url_or_domain(raw_val, key)
            if err:
                return "", "", err
            if dom and base_url:
                return dom, base_url, None
            return "", "", f"Field {key!r} must not be empty."
    return "", "", "Missing required field 'site_url'."


def _validate_optional_site_type(raw_val: Any, default: str = "") -> tuple[str, str | None]:
    if raw_val is None:
        return default, None
    if not isinstance(raw_val, str):
        return "", "Field 'site_type' must be a string."
    cleaned = raw_val.strip().lower()
    if not cleaned:
        return default, None
    if cleaned not in site_discovery.SITE_TYPES:
        return "", (
            f"Unsupported site_type {raw_val!r}. "
            f"Allowed values: {', '.join(site_discovery.SITE_TYPES)}."
        )
    return cleaned, None


def handle_evidence_ingest_request(
    state_store: LocalStateStore,
    body: dict[str, Any] | None,
    *,
    llm_router: LocalLLMRouter | None = None,
) -> tuple[int, dict[str, Any]]:
    """POST /v2/evidence/ingest — ingest local files or 403-resilient crawl + tailored interview questions."""
    if body is None or not isinstance(body, dict):
        return 400, {"status": "error", "error": "Request body must be a JSON object."}

    domain, norm_site_url, url_err = _resolve_required_site_url(body)
    if url_err:
        return 400, {"status": "error", "error": url_err}

    raw_keyword = body.get("keyword", "")
    if raw_keyword is None:
        raw_keyword = ""
    if not isinstance(raw_keyword, str):
        return 400, {"status": "error", "error": "Field 'keyword' must be a string."}
    keyword = raw_keyword.strip()
    if _has_control_or_null(keyword):
        return 400, {"status": "error", "error": "Field 'keyword' contains forbidden control characters."}
    if len(keyword) > 240:
        return 400, {"status": "error", "error": "Field 'keyword' exceeds maximum length of 240 characters."}

    explicit_site_type, st_err = _validate_optional_site_type(body.get("site_type"), default="")
    if st_err:
        return 400, {"status": "error", "error": st_err}

    raw_local_paths = body.get("local_paths")
    local_paths: list[str] = []
    if raw_local_paths is not None:
        if isinstance(raw_local_paths, str):
            raw_list: list[Any] = [raw_local_paths] if raw_local_paths.strip() else []
        elif isinstance(raw_local_paths, list):
            raw_list = raw_local_paths
        else:
            return 400, {"status": "error", "error": "Field 'local_paths' must be a list of path strings."}
        for entry in raw_list:
            if not isinstance(entry, str) or not entry.strip():
                return 400, {"status": "error", "error": "Every entry in 'local_paths' must be a non-empty string."}
            cleaned_p = entry.strip()
            if _has_control_or_null(cleaned_p) or _has_path_traversal(cleaned_p):
                return 400, {
                    "status": "error",
                    "error": f"Rejected unsafe path in 'local_paths': {cleaned_p!r}.",
                }
            local_paths.append(cleaned_p)

    raw_crawl = body.get("crawl")
    if raw_crawl is not None and not isinstance(raw_crawl, bool):
        return 400, {"status": "error", "error": "Field 'crawl' must be a boolean."}
    do_crawl = raw_crawl if raw_crawl is not None else (len(local_paths) == 0)

    raw_max_pages = body.get("max_pages", site_evidence_crawler.DEFAULT_MAX_PAGES)
    if (
        isinstance(raw_max_pages, bool)
        or not isinstance(raw_max_pages, int)
        or raw_max_pages < 1
        or raw_max_pages > site_evidence_crawler.MAX_ALLOWED_PAGES
    ):
        return 400, {
            "status": "error",
            "error": f"Field 'max_pages' must be an integer between 1 and {site_evidence_crawler.MAX_ALLOWED_PAGES}.",
        }

    raw_timeout = body.get("timeout_seconds", site_evidence_crawler.DEFAULT_TIMEOUT_SECONDS)
    if (
        isinstance(raw_timeout, bool)
        or not isinstance(raw_timeout, (int, float))
        or not math.isfinite(float(raw_timeout))
        or float(raw_timeout) <= 0
        or float(raw_timeout) > 30.0
    ):
        return 400, {
            "status": "error",
            "error": "Field 'timeout_seconds' must be a finite number between 0 and 30.",
        }
    timeout_seconds = float(raw_timeout)

    raw_use_ai = body.get("use_ai_questions")
    if raw_use_ai is None and "use_llm" in body:
        raw_use_ai = body.get("use_llm")
    if raw_use_ai is not None and not isinstance(raw_use_ai, bool):
        return 400, {"status": "error", "error": "Field 'use_ai_questions' must be a boolean."}
    use_ai_questions = bool(raw_use_ai) if raw_use_ai is not None else False

    raw_ai_model = body.get("llm_model") if body.get("llm_model") is not None else body.get("model")
    chosen_ai_model: str | None = None
    if raw_ai_model is not None:
        if not isinstance(raw_ai_model, str):
            return 400, {"status": "error", "error": "Field 'llm_model' must be a string."}
        cleaned_ai_model = raw_ai_model.strip()
        if cleaned_ai_model and cleaned_ai_model.lower() != "auto":
            if is_prohibited_sft_model(cleaned_ai_model):
                return 400, {
                    "status": "error",
                    "error": (
                        f"Model '{cleaned_ai_model}' is a LegalAI Gemini SFT model "
                        "and cannot be routed via local_llm_router."
                    ),
                }
            chosen_ai_model = cleaned_ai_model

    pages: list[dict[str, Any]] = []
    blocked = False
    blocked_reason = ""
    fallback_hint = ""
    crawl_errors: list[str] = []

    if local_paths:
        local_res = site_evidence_crawler.ingest_local_site_files(local_paths, site_url=norm_site_url)
        pages.extend(local_res.get("pages") or [])
        crawl_errors.extend(local_res.get("errors") or [])

    if do_crawl:
        crawl_res = site_evidence_crawler.crawl_site_pages(
            norm_site_url,
            max_pages=raw_max_pages,
            timeout_seconds=timeout_seconds,
        )
        pages.extend(crawl_res.get("pages") or [])
        blocked = bool(crawl_res.get("blocked", False))
        blocked_reason = str(crawl_res.get("blocked_reason") or "")
        fallback_hint = str(crawl_res.get("fallback_hint") or "")
        crawl_errors.extend(crawl_res.get("errors") or [])

    extracted = evidence_interview_engine.extract_evidence_from_site_content(pages, norm_site_url)
    site_profile = dict(extracted["site_profile"])
    if explicit_site_type:
        site_profile["site_type"] = explicit_site_type
    extracted_evidence = list(extracted["extracted_evidence"])

    # Load existing vault records and avoid downgrading already-verified items back to verified=False.
    existing_vault = state_store.get_site_evidence(norm_site_url, verified_only=False)
    existing_evidence = list(existing_vault["items"])
    verified_fps = {str(it["fingerprint"]) for it in existing_evidence if it.get("verified")}
    verified_existing = [it for it in existing_evidence if it.get("verified")]

    new_unverified_to_save = [
        item for item in extracted_evidence if str(item.get("fingerprint") or "") not in verified_fps
    ]
    if new_unverified_to_save:
        state_store.save_site_evidence(norm_site_url, new_unverified_to_save, replace=False)

    llm_callable = None
    router_fallback_reason = ""
    if use_ai_questions:
        active_router = llm_router or LocalLLMRouter()
        try:
            candidates = active_router.select_candidates()
        except Exception as exc:
            candidates = []
            router_fallback_reason = f"{type(exc).__name__}: {exc}"
        if candidates:
            def _router_llm_callable(prompt: str) -> str:
                res = active_router.complete(
                    [
                        {
                            "role": "system",
                            "content": (
                                "You are a factual SEO/GEO first-party evidence interviewer. "
                                "Return strictly valid RFC-8259 JSON only."
                            ),
                        },
                        {"role": "user", "content": prompt},
                    ],
                    model=chosen_ai_model,
                    temperature=0.2,
                )
                return str(res.get("content") or "")

            llm_callable = _router_llm_callable
        elif not router_fallback_reason:
            router_fallback_reason = "no_local_llm_provider_configured"

    interview = evidence_interview_engine.generate_tailored_questions(
        site_url=norm_site_url,
        keyword=keyword,
        site_profile=site_profile,
        extracted_evidence=extracted_evidence,
        existing_evidence=verified_existing,
        llm_callable=llm_callable,
    )
    if router_fallback_reason and not interview.get("llm_fallback_reason"):
        interview = {**interview, "llm_fallback_reason": router_fallback_reason}

    session_keyword = keyword or "(site discovery)"
    session = state_store.save_interview_session(
        site_url=norm_site_url,
        keyword=session_keyword,
        questions=interview["questions"],
        answers=[],
        status="in_progress",
    )

    readiness = l4_904_evidence_gate.evaluate_evidence_readiness(
        verified_existing,
        site_type=str(site_profile.get("site_type") or "general"),
    )

    return 200, {
        "status": "ok",
        "zero_gcp": True,
        "site_url": norm_site_url,
        "domain": domain,
        "keyword": keyword,
        "site_profile": site_profile,
        "pages_ingested": len(pages),
        "blocked": blocked,
        "blocked_reason": blocked_reason,
        "fallback_hint": fallback_hint,
        "crawl_errors": crawl_errors,
        "extracted_evidence": extracted_evidence,
        "existing_evidence": existing_evidence,
        "use_ai_questions": use_ai_questions,
        "generation_mode": interview["generation_mode"],
        "llm_fallback_reason": str(interview.get("llm_fallback_reason") or ""),
        "questions": interview["questions"],
        "interview": interview,
        "session_id": session["session_id"],
        "readiness": readiness,
    }


def handle_evidence_interview_submit_request(
    state_store: LocalStateStore,
    body: dict[str, Any] | None,
) -> tuple[int, dict[str, Any]]:
    """POST /v2/evidence/interview/submit — compile verified answers + extracted claims & score L4-904."""
    if body is None or not isinstance(body, dict):
        return 400, {"status": "error", "error": "Request body must be a JSON object."}

    domain, norm_site_url, url_err = _resolve_required_site_url(body)
    if url_err:
        return 400, {"status": "error", "error": url_err}

    raw_keyword = body.get("keyword", "")
    if raw_keyword is None:
        raw_keyword = ""
    if not isinstance(raw_keyword, str):
        return 400, {"status": "error", "error": "Field 'keyword' must be a string."}
    keyword = raw_keyword.strip()
    if _has_control_or_null(keyword):
        return 400, {"status": "error", "error": "Field 'keyword' contains forbidden control characters."}

    if "qa_pairs" not in body and "verified_extracted" not in body:
        return 400, {
            "status": "error",
            "error": "Provide at least one of 'qa_pairs' or 'verified_extracted'.",
        }

    qa_pairs = body.get("qa_pairs", [])
    if qa_pairs is None:
        qa_pairs = []
    if not isinstance(qa_pairs, list):
        return 400, {"status": "error", "error": "Field 'qa_pairs' must be a list."}

    verified_extracted = body.get("verified_extracted", [])
    if verified_extracted is None:
        verified_extracted = []
    if not isinstance(verified_extracted, list):
        return 400, {"status": "error", "error": "Field 'verified_extracted' must be a list."}

    resolved_site_type, st_err = _validate_optional_site_type(body.get("site_type"), default="general")
    if st_err:
        return 400, {"status": "error", "error": st_err}

    raw_draft = body.get("draft_text", "")
    if raw_draft is None:
        raw_draft = ""
    if not isinstance(raw_draft, str):
        return 400, {"status": "error", "error": "Field 'draft_text' must be a string."}

    compiled = evidence_interview_engine.compile_interview_answers_to_evidence(
        site_url=norm_site_url,
        qa_pairs=qa_pairs,
        verified_extracted=verified_extracted,
        site_type=resolved_site_type,
    )

    if compiled["verified_items"]:
        state_store.save_site_evidence(norm_site_url, compiled["verified_items"], replace=False)

    vault_verified = state_store.get_site_evidence(norm_site_url, verified_only=True)
    canonical_verified = list(vault_verified["first_party_evidence"])

    readiness = l4_904_evidence_gate.evaluate_evidence_readiness(
        canonical_verified,
        site_type=resolved_site_type,
        draft_text=raw_draft,
    )

    session_keyword = keyword or "(site discovery)"
    prev_session = state_store.get_latest_interview_session(norm_site_url, keyword=session_keyword)
    session_questions = list(prev_session["questions"]) if isinstance(prev_session, dict) else []
    session = state_store.save_interview_session(
        site_url=norm_site_url,
        keyword=session_keyword,
        questions=session_questions,
        answers=qa_pairs,
        status="completed",
    )

    return 200, {
        "status": "ok",
        "zero_gcp": True,
        "site_url": norm_site_url,
        "domain": domain,
        "keyword": keyword,
        "site_type": resolved_site_type,
        "first_party_evidence": canonical_verified,
        "verified_items": list(vault_verified["items"]),
        "evidence_count": len(canonical_verified),
        "compiled": {
            "newly_compiled_count": compiled["evidence_count"],
            "skipped_answers_count": compiled["skipped_answers_count"],
            "sha256": compiled["sha256"],
            "l4_904_ready": compiled["l4_904_ready"],
        },
        "session_id": session["session_id"],
        "readiness": readiness,
        "l4_904_status": readiness["l4_904_status"],
        "l6_501_status": readiness["l6_501_status"],
        "l6_501_score": readiness["l6_501_score"],
        "l6_502_status": readiness["l6_502_status"],
        "actionable_gaps": readiness["actionable_gaps"],
    }


def handle_evidence_vault_get_request(
    state_store: LocalStateStore,
    query: dict[str, str],
) -> tuple[int, dict[str, Any]]:
    """GET /v2/evidence/vault — list all sites or inspect a site's stored evidence & live L4-904 readiness."""
    raw_site_url = str(query.get("site_url") or query.get("domain") or "").strip()
    if not raw_site_url:
        sites = state_store.list_evidence_sites()
        return 200, {
            "status": "ok",
            "zero_gcp": True,
            "site_count": len(sites),
            "sites": sites,
        }

    _domain, norm_site_url, url_err = _validate_site_url_or_domain(raw_site_url, "site_url")
    if url_err:
        return 400, {"status": "error", "error": url_err}

    raw_verified_only = str(query.get("verified_only") or "").strip().lower()
    if raw_verified_only in ("", "false", "0", "no"):
        verified_only = False
    elif raw_verified_only in ("true", "1", "yes"):
        verified_only = True
    else:
        return 400, {
            "status": "error",
            "error": "Query parameter 'verified_only' must be 'true' or 'false'.",
        }

    resolved_site_type, st_err = _validate_optional_site_type(query.get("site_type"), default="general")
    if st_err:
        return 400, {"status": "error", "error": st_err}

    vault = state_store.get_site_evidence(norm_site_url, verified_only=verified_only)
    verified_vault = vault if verified_only else state_store.get_site_evidence(norm_site_url, verified_only=True)
    readiness = l4_904_evidence_gate.evaluate_evidence_readiness(
        verified_vault["first_party_evidence"],
        site_type=resolved_site_type,
    )
    latest_session = state_store.get_latest_interview_session(norm_site_url)

    return 200, {
        "status": "ok",
        "zero_gcp": True,
        **vault,
        "site_type": resolved_site_type,
        "readiness": readiness,
        "l4_904_status": readiness["l4_904_status"],
        "l6_501_status": readiness["l6_501_status"],
        "l6_501_score": readiness["l6_501_score"],
        "l6_502_status": readiness["l6_502_status"],
        "actionable_gaps": readiness["actionable_gaps"],
        "latest_session": latest_session,
    }


def handle_evidence_vault_delete_request(
    state_store: LocalStateStore,
    query: dict[str, str],
    body: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    """DELETE /v2/evidence/vault?site_url=...&fingerprint=... — delete a single stored evidence item."""
    raw_site_url = str(
        query.get("site_url")
        or query.get("domain")
        or ((body or {}).get("site_url") if isinstance(body, dict) else "")
        or ""
    ).strip()
    if not raw_site_url:
        return 400, {"status": "error", "error": "Missing required query parameter 'site_url'."}

    _domain, norm_site_url, url_err = _validate_site_url_or_domain(raw_site_url, "site_url")
    if url_err:
        return 400, {"status": "error", "error": url_err}

    raw_fp = str(
        query.get("fingerprint")
        or ((body or {}).get("fingerprint") if isinstance(body, dict) else "")
        or ""
    ).strip()
    if not raw_fp:
        return 400, {"status": "error", "error": "Missing required query parameter 'fingerprint'."}

    resolved_site_type, st_err = _validate_optional_site_type(query.get("site_type"), default="general")
    if st_err:
        return 400, {"status": "error", "error": st_err}

    try:
        deleted_res = state_store.delete_site_evidence_item(norm_site_url, raw_fp)
    except ValueError as exc:
        return 400, {"status": "error", "error": str(exc)}

    remaining_verified = state_store.get_site_evidence(norm_site_url, verified_only=True)
    readiness = l4_904_evidence_gate.evaluate_evidence_readiness(
        remaining_verified["first_party_evidence"],
        site_type=resolved_site_type,
    )
    return 200, {
        "status": "ok",
        "zero_gcp": True,
        **deleted_res,
        "readiness": readiness,
        "l4_904_status": readiness["l4_904_status"],
        "l6_501_status": readiness["l6_501_status"],
        "l6_501_score": readiness["l6_501_score"],
        "l6_502_status": readiness["l6_502_status"],
    }


def _inject_vault_evidence_for_generate(
    state_store: LocalStateStore,
    body: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any] | None, tuple[int, dict[str, Any]] | None]:
    """Inject verified Evidence Vault items and/or top-level `first_party_evidence` for `/v2/generate-masterpiece`."""
    raw_use_vault = body.get("use_vault_evidence", False)
    if not isinstance(raw_use_vault, bool):
        return body, None, (400, {"status": "error", "error": "Field 'use_vault_evidence' must be a boolean."})
    use_vault = raw_use_vault

    raw_top_ev = body.get("first_party_evidence")
    init_in = body.get("initial_inputs") if isinstance(body.get("initial_inputs"), dict) else {}
    raw_nested_ev = init_in.get("first_party_evidence")

    if not use_vault and raw_top_ev is None:
        return body, None, None

    vault_items: list[dict[str, str]] = []
    vault_site_url = ""
    if use_vault:
        candidate_url = None
        for src_dict in (body, init_in):
            for key in ("site_url", "site_base_url", "url", "domain"):
                val = src_dict.get(key)
                if val not in (None, ""):
                    candidate_url = val
                    break
            if candidate_url is not None:
                break
        if candidate_url is None:
            return body, None, (
                400,
                {
                    "status": "error",
                    "error": (
                        "Field 'use_vault_evidence=true' requires a valid 'site_url', "
                        "'site_base_url', 'url', or 'domain'."
                    ),
                },
            )
        _dom, norm_url, url_err = _validate_site_url_or_domain(candidate_url, "site_url")
        if url_err:
            return body, None, (400, {"status": "error", "error": url_err})
        vault_site_url = norm_url
        vault_res = state_store.get_site_evidence(vault_site_url, verified_only=True)
        vault_items = list(vault_res["first_party_evidence"])

    explicit_items: list[dict[str, str]] = []
    for raw_ev in (raw_nested_ev, raw_top_ev):
        if raw_ev is not None:
            norm_ev = site_discovery.normalize_first_party_evidence(raw_ev)
            if norm_ev.get("error"):
                return body, None, (
                    400,
                    {"status": "error", "error": f"Invalid 'first_party_evidence': {norm_ev['error']}"},
                )
            explicit_items.extend(norm_ev["canonical_items"])

    merged_norm = site_discovery.normalize_first_party_evidence(vault_items + explicit_items)
    merged_canonical = list(merged_norm["canonical_items"])

    effective_body = dict(body)
    merged_init = dict(init_in)
    merged_init["first_party_evidence"] = merged_canonical
    if vault_site_url and not merged_init.get("site_base_url"):
        merged_init["site_base_url"] = vault_site_url
    effective_body["initial_inputs"] = merged_init
    effective_body["first_party_evidence"] = merged_canonical

    resolved_site_type, _ = _validate_optional_site_type(body.get("site_type"), default="general")
    readiness = l4_904_evidence_gate.evaluate_evidence_readiness(
        merged_canonical,
        site_type=resolved_site_type,
    )
    meta = {
        "used_vault_evidence": use_vault,
        "vault_site_url": vault_site_url,
        "vault_items_injected": len(vault_items),
        "explicit_items_provided": len(explicit_items),
        "total_evidence_items": len(merged_canonical),
        "first_party_evidence": merged_canonical,
        "readiness": readiness,
        "l4_904_status": readiness["l4_904_status"],
        "l6_501_status": readiness["l6_501_status"],
        "l6_501_score": readiness["l6_501_score"],
        "l6_502_status": readiness["l6_502_status"],
    }
    return effective_body, meta, None


_HANDOFF_PRIORITIES = frozenset({"high", "medium", "low"})
_HANDOFF_COUNTRY_RE = re.compile(r"\A[a-z]{2}\Z")
_HANDOFF_DOMAIN_HOST_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$"
)
_HANDOFF_TOKEN_KV_RE = re.compile(r"(?i)\b((?:x-silo-token|api[_-]?key|silo_token|token)\s*[=:]\s*)[^\s,;\"'&]+")
_HANDOFF_HTTP_404_RE = re.compile(r"\bHTTP\s*404\b", re.IGNORECASE)


def _is_valid_handoff_host(host: str) -> bool:
    """Return True for localhost, valid IP literals, or multi-label DNS hostnames."""
    if not host or len(host) > 253:
        return False
    if host == "localhost":
        return True
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    return "." in host and bool(_HANDOFF_DOMAIN_HOST_RE.match(host))


def _validate_handoff_domain(raw_domain: Any) -> tuple[str, str | None]:
    """Validate and normalize a handoff `domain` query parameter to a clean hostname."""
    if raw_domain is None or not isinstance(raw_domain, str) or not raw_domain.strip():
        return "", "Missing required query parameter 'domain'."
    cleaned = raw_domain.strip()
    if len(cleaned) > 2048:
        return "", "Query parameter 'domain' is too long."
    if "\\" in cleaned or ".." in cleaned:
        return "", "Invalid hostname or URL in query parameter 'domain'."
    if "://" not in cleaned and any(ch in cleaned for ch in ("/", "?", "#", "@")):
        return "", "Invalid hostname or URL in query parameter 'domain'."
    dom, _base_url, err = _validate_site_url_or_domain(cleaned, "domain")
    if err or not dom or not _is_valid_handoff_host(dom):
        return "", err or "Invalid hostname in query parameter 'domain'."
    return dom, None


def _validate_handoff_page_id(raw_page_id: Any) -> tuple[str, str | None]:
    """Validate a handoff `page_id` query parameter against traversal, length, and control chars."""
    if raw_page_id is None or not isinstance(raw_page_id, str) or raw_page_id == "":
        return "", "Missing required query parameter 'page_id'."
    if len(raw_page_id) > 120:
        return "", "Query parameter 'page_id' must be 120 characters or fewer."
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in raw_page_id):
        return "", "Query parameter 'page_id' must not contain whitespace or control characters."
    if "/" in raw_page_id or "\\" in raw_page_id or ".." in raw_page_id:
        return "", "Query parameter 'page_id' contains invalid path characters."
    return raw_page_id, None


def _validate_handoff_country(raw_country: Any) -> tuple[str, str | None]:
    """Validate and normalize a handoff `country` query parameter to 2 lowercase ASCII letters."""
    if raw_country is None or not isinstance(raw_country, str):
        return "", "Query parameter 'country' must be a 2-letter lowercase ASCII country code (e.g. 'gb')."
    cleaned = raw_country.strip().lower()
    if not _HANDOFF_COUNTRY_RE.match(cleaned):
        return "", "Query parameter 'country' must be a 2-letter lowercase ASCII country code (e.g. 'gb')."
    return cleaned, None


def _format_optional_handoff_int_header(val: Any) -> str | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return str(int(val))
    except (TypeError, ValueError):
        return None


def _redact_handoff_error(err: Any, silo_mod: Any = None) -> str:
    """Redact configured secrets, bearer tokens, and key patterns from handoff error messages."""
    text = str(err or "").strip() or "Upstream Search Silo handoff error."
    secret_list = list(_collect_env_secret_values())
    silo_tok = str(os.getenv("SEARCH_SILO_API_TOKEN") or "").strip()
    if len(silo_tok) >= 4 and silo_tok not in secret_list:
        secret_list.append(silo_tok)
    secret_values = tuple(sorted(set(secret_list), key=len, reverse=True))
    redacted = _redact_trace_string(text, secret_values)
    redact_fn = getattr(silo_mod, "_redact_secrets", None) if silo_mod is not None else None
    if callable(redact_fn):
        redacted = str(redact_fn(redacted, secret_values))
    return _HANDOFF_TOKEN_KV_RE.sub(r"\1[REDACTED]", redacted)


def _is_upstream_404(exc: Exception) -> bool:
    if getattr(exc, "code", None) == 404 or getattr(exc, "status_code", None) == 404:
        return True
    return bool(_HANDOFF_HTTP_404_RE.search(str(exc)))


def _load_silo_bridge_module(endpoint: str) -> tuple[Any | None, tuple[int, dict[str, Any]] | None]:
    try:
        import local_search_silo_bridge as silo_mod
        return silo_mod, None
    except Exception as exc:
        return None, (
            501,
            {
                "status": "not_implemented",
                "error": f"Search Silo bridge unavailable: {_redact_handoff_error(exc)}",
                "endpoint": endpoint,
            },
        )


def handle_handoff_map_request(raw_qs: dict[str, list[str]]) -> tuple[int, dict[str, Any]]:
    """Read-only proxy for `local_search_silo_bridge.fetch_handoff_map` with optional priority filter."""
    raw_domain = raw_qs["domain"][-1] if raw_qs.get("domain") else None
    domain, dom_err = _validate_handoff_domain(raw_domain)
    if dom_err:
        return 400, {"status": "error", "error": dom_err}

    priority: str | None = None
    if "priority" in raw_qs:
        priority = str(raw_qs["priority"][-1]).strip().lower()
        if priority not in _HANDOFF_PRIORITIES:
            return 400, {
                "status": "error",
                "error": "Query parameter 'priority' must be one of: high, medium, low.",
            }

    silo_mod, err_resp = _load_silo_bridge_module("/v2/handoff/map")
    if err_resp is not None or silo_mod is None:
        return err_resp or (501, {"status": "not_implemented", "error": "Search Silo bridge unavailable."})

    try:
        raw_map = silo_mod.fetch_handoff_map(domain)
    except Exception as exc:
        return 502, {"status": "error", "error": _redact_handoff_error(exc, silo_mod)}

    if not isinstance(raw_map, dict):
        return 502, {
            "status": "error",
            "error": "Upstream Search Silo handoff map returned an unexpected payload.",
        }

    result = copy.deepcopy(raw_map)
    if priority is not None:
        pages = result.get("pages")
        pages_list = pages if isinstance(pages, list) else []
        filtered_pages = [
            page
            for page in pages_list
            if isinstance(page, dict) and str(page.get("priority") or "").strip().lower() == priority
        ]
        result["pages"] = filtered_pages
        result["filter_priority"] = priority
        result["filtered_count"] = len(filtered_pages)
    return 200, result


def handle_handoff_page_request(raw_qs: dict[str, list[str]]) -> tuple[int, dict[str, Any]]:
    """Read-only proxy for `local_search_silo_bridge.fetch_handoff_page` preserving verbatim payloads."""
    raw_domain = raw_qs["domain"][-1] if raw_qs.get("domain") else None
    domain, dom_err = _validate_handoff_domain(raw_domain)
    if dom_err:
        return 400, {"status": "error", "error": dom_err}

    raw_page_id = raw_qs["page_id"][-1] if raw_qs.get("page_id") else None
    page_id, pid_err = _validate_handoff_page_id(raw_page_id)
    if pid_err:
        return 400, {"status": "error", "error": pid_err}

    silo_mod, err_resp = _load_silo_bridge_module("/v2/handoff/page")
    if err_resp is not None or silo_mod is None:
        return err_resp or (501, {"status": "not_implemented", "error": "Search Silo bridge unavailable."})

    try:
        raw_page = silo_mod.fetch_handoff_page(domain, page_id)
    except Exception as exc:
        status_code = 404 if _is_upstream_404(exc) else 502
        return status_code, {"status": "error", "error": _redact_handoff_error(exc, silo_mod)}

    if not isinstance(raw_page, dict):
        return 502, {
            "status": "error",
            "error": "Upstream Search Silo handoff page returned an unexpected payload.",
        }
    return 200, copy.deepcopy(raw_page)


def handle_handoff_bundle_zip_request(raw_qs: dict[str, list[str]]) -> tuple[int, dict[str, Any]]:
    """Read-only proxy for `local_search_silo_bridge.fetch_handoff_bundle_zip` returning raw ZIP bytes."""
    raw_domain = raw_qs["domain"][-1] if raw_qs.get("domain") else None
    domain, dom_err = _validate_handoff_domain(raw_domain)
    if dom_err:
        return 400, {"status": "error", "error": dom_err}

    country: str | None = None
    if "country" in raw_qs:
        raw_country = raw_qs["country"][-1] if raw_qs["country"] else None
        country, country_err = _validate_handoff_country(raw_country)
        if country_err:
            return 400, {"status": "error", "error": country_err}

    silo_mod, err_resp = _load_silo_bridge_module("/v2/handoff/bundle.zip")
    if err_resp is not None or silo_mod is None:
        return err_resp or (501, {"status": "not_implemented", "error": "Search Silo bridge unavailable."})

    try:
        bundle_result = silo_mod.fetch_handoff_bundle_zip(domain, country=country)
    except Exception as exc:
        return 502, {"status": "error", "error": _redact_handoff_error(exc, silo_mod)}

    if (
        not isinstance(bundle_result, tuple)
        or len(bundle_result) != 2
        or not isinstance(bundle_result[0], (bytes, bytearray))
        or not isinstance(bundle_result[1], dict)
    ):
        return 502, {
            "status": "error",
            "error": "Upstream Search Silo handoff bundle returned an unexpected payload.",
        }

    zip_bytes = bytes(bundle_result[0])
    if not zip_bytes:
        return 502, {
            "status": "error",
            "error": "Upstream Search Silo handoff bundle returned an empty ZIP payload.",
        }

    meta = bundle_result[1]
    safe_domain = re.sub(r"[^A-Za-z0-9._-]+", "-", domain).strip(".-") or "site"
    filename = _sanitize_content_disposition_filename(f"handoff-{safe_domain}.zip")
    headers_out: dict[str, str] = {
        "Content-Type": "application/zip",
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    }
    total_pages_hdr = _format_optional_handoff_int_header(meta.get("x_handoff_total_pages"))
    if total_pages_hdr is not None:
        headers_out["X-Handoff-Total-Pages"] = total_pages_hdr
    problems_count_hdr = _format_optional_handoff_int_header(meta.get("x_handoff_problems_count"))
    if problems_count_hdr is not None:
        headers_out["X-Handoff-Problems-Count"] = problems_count_hdr

    return 200, {
        "status": "ok",
        "domain": domain,
        "country": country,
        "filename": filename,
        "content_type": "application/zip",
        "bytes": len(zip_bytes),
        "meta": copy.deepcopy(meta),
        "headers": headers_out,
        "body_bytes": zip_bytes,
    }


def dispatch_local_request(
    server_mod: Any,
    state_store: LocalStateStore,
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    *,
    llm_router: LocalLLMRouter | None = None,
    loaded_env_files: list[str] | tuple[str, ...] = (),
) -> tuple[int, dict[str, Any]]:
    """Dispatch a request through the local server layer with `LocalStateStore`, `LocalLLMRouter`, and `/v2/studio`."""
    if body is not None and not isinstance(body, dict):
        return 400, {"error": "Request body must be a JSON object."}
    try:
        split = urllib.parse.urlsplit(path)
    except ValueError:
        return 400, {"status": "error", "error": "Malformed request path."}
    clean_path = split.path.rstrip("/") or "/"
    query = {k: v[-1] for k, v in urllib.parse.parse_qs(split.query).items() if v}

    if clean_path == "/v2/local-providers":
        if method != "GET":
            return 405, {
                "status": "error",
                "error": "GET /v2/local-providers is read-only.",
            }
        router = llm_router or LocalLLMRouter()
        return 200, router.get_provider_status()

    if clean_path == "/v2/local-models":
        if method != "GET":
            return 405, {
                "status": "error",
                "error": "GET /v2/local-models is read-only.",
            }
        router = llm_router or LocalLLMRouter()
        return 200, router.get_model_catalog()

    if clean_path == "/v2/push-cms-draft":
        if method != "POST":
            return 405, {
                "status": "error",
                "error": "POST /v2/push-cms-draft requires POST.",
            }
        req_body = body if isinstance(body, dict) else {}
        target = str(req_body.get("target") or "").strip()
        cms_payload = req_body.get("payload")
        if not isinstance(cms_payload, dict):
            return 400, {"status": "error", "error": "Field 'payload' must be a non-empty CMS payload object."}
        raw_dry = req_body.get("dry_run", True)
        if isinstance(raw_dry, bool):
            dry_run = raw_dry
        elif isinstance(raw_dry, str) and raw_dry.strip().lower() in ("true", "1", "yes"):
            dry_run = True
        elif isinstance(raw_dry, str) and raw_dry.strip().lower() in ("false", "0", "no"):
            dry_run = False
        else:
            return 400, {"status": "error", "error": "Field 'dry_run' must be a boolean."}
        raw_allow_local = req_body.get("allow_local_http", False)
        allow_local_http = bool(raw_allow_local) if isinstance(raw_allow_local, bool) else False
        try:
            push_res = local_cms_pusher.push_cms_draft(
                target,
                cms_payload,
                endpoint_url=str(req_body.get("endpoint_url") or ""),
                output_dir=str(req_body.get("output_dir") or ""),
                slug=str(req_body.get("slug") or ""),
                auth_token=str(req_body.get("auth_token") or ""),
                auth_username=str(req_body.get("auth_username") or ""),
                collection_id=str(req_body.get("collection_id") or ""),
                blog_id=str(req_body.get("blog_id") or ""),
                dry_run=dry_run,
                allow_local_http=allow_local_http,
                allowed_output_root=state_store.root_dir / "cms_exports",
            )
        except local_cms_pusher.CMSPushValidationError as exc:
            return 400, {"status": "error", "error": str(exc)}
        except RuntimeError as exc:
            return 502, {"status": "error", "error": str(exc)}
        return 200, push_res

    if clean_path == "/v2/local-config":
        if method != "GET":
            return 405, {
                "status": "error",
                "error": "GET /v2/local-config is read-only.",
            }
        router = llm_router or LocalLLMRouter()
        return 200, get_redacted_local_config(
            loaded_files=loaded_env_files,
            llm_router=router,
            state_dir=state_store.root_dir,
        )

    if clean_path == "/v2/local/traces":
        if method != "GET":
            return 405, {
                "status": "error",
                "error": "GET /v2/local/traces is read-only.",
            }
        raw_qs = urllib.parse.parse_qs(split.query, keep_blank_values=True)
        if "limit" in raw_qs:
            raw_limit = str(raw_qs["limit"][-1]).strip()
            try:
                limit = int(raw_limit)
            except (TypeError, ValueError):
                return 400, {
                    "status": "error",
                    "error": "Query parameter 'limit' must be an integer between 1 and 200.",
                }
            if limit < 1 or limit > 200:
                return 400, {
                    "status": "error",
                    "error": "Query parameter 'limit' must be between 1 and 200.",
                }
        else:
            limit = 50
        trace_file = _resolve_local_traces_file(state_store)
        raw_events = load_local_traces(path=trace_file, limit=limit)
        secret_values = _collect_env_secret_values()
        safe_events = [_redact_trace_payload(ev, secret_values) for ev in raw_events]
        return 200, {
            "status": "ok",
            "source": "local_jsonl",
            "read_only": True,
            "trace_file": str(trace_file),
            "exists": trace_file.is_file(),
            "limit": limit,
            "total_returned": len(safe_events),
            "events": safe_events,
        }

    if clean_path == "/v2/local-traces":
        if method != "GET":
            return 405, {
                "status": "error",
                "error": "GET /v2/local-traces is read-only.",
            }
        raw_qs = urllib.parse.parse_qs(split.query, keep_blank_values=True)
        if "limit" in raw_qs:
            raw_limit = str(raw_qs["limit"][-1]).strip()
            if not raw_limit:
                return 400, {
                    "status": "error",
                    "error": "Invalid 'limit' query parameter: must be an integer.",
                }
            try:
                parsed_limit = int(raw_limit)
            except ValueError:
                return 400, {
                    "status": "error",
                    "error": f"Invalid 'limit' query parameter: {raw_limit!r} (must be an integer).",
                }
            limit = max(1, min(500, parsed_limit))
        else:
            limit = 50
        trace_path = _resolve_local_traces_path(state_store)
        exists = trace_path.is_file()
        raw_events = load_local_traces(trace_path, limit=limit) if exists else []
        redacted_events = _redact_trace_secrets(raw_events)
        return 200, {
            "status": "ok",
            "source": "local_jsonl",
            "trace_path": str(trace_path),
            "exists": exists,
            "count": len(redacted_events),
            "traces": redacted_events,
        }

    if clean_path == "/v2/local-graphs" or clean_path.startswith("/v2/local-graphs/"):
        graphs_mod = _try_load_local_graphs_module()
        dispatcher = getattr(graphs_mod, "dispatch_local_graph_request", None) if graphs_mod is not None else None
        if not callable(dispatcher):
            return 501, {
                "status": "not_implemented",
                "error": "Local graph endpoints module (scripts/local_graph_endpoints.py) is not installed.",
                "endpoint": clean_path,
            }
        return dispatcher(method, path, body)

    if clean_path == "/v2/silo" or clean_path.startswith("/v2/silo/"):
        try:
            import local_search_silo_bridge as silo_mod
        except Exception as exc:
            return 501, {
                "status": "not_implemented",
                "error": f"Search Silo bridge unavailable: {exc}",
                "endpoint": clean_path,
            }
        silo_state_dir = getattr(state_store, "state_dir", None) or getattr(state_store, "root", None)
        return silo_mod.dispatch_silo_request(method, path, body, state_dir=silo_state_dir)

    if clean_path == "/v2/handoff/map":
        if method != "GET":
            return 405, {
                "status": "error",
                "error": "GET /v2/handoff/map is read-only.",
            }
        raw_qs = urllib.parse.parse_qs(split.query, keep_blank_values=True)
        return handle_handoff_map_request(raw_qs)

    if clean_path == "/v2/handoff/page":
        if method != "GET":
            return 405, {
                "status": "error",
                "error": "GET /v2/handoff/page is read-only.",
            }
        raw_qs = urllib.parse.parse_qs(split.query, keep_blank_values=True)
        return handle_handoff_page_request(raw_qs)

    if clean_path == "/v2/handoff/bundle.zip":
        if method != "GET":
            return 405, {
                "status": "error",
                "error": "GET /v2/handoff/bundle.zip is read-only.",
            }
        raw_qs = urllib.parse.parse_qs(split.query, keep_blank_values=True)
        return handle_handoff_bundle_zip_request(raw_qs)

    if clean_path == "/v2/site-discovery":
        if method != "POST":
            return 405, {
                "status": "error",
                "error": "Use POST /v2/site-discovery with a JSON request body.",
            }
        return handle_site_discovery_request(body)

    if clean_path == "/v2/evidence/ingest":
        if method != "POST":
            return 405, {
                "status": "error",
                "error": "Use POST /v2/evidence/ingest with a JSON request body.",
            }
        return handle_evidence_ingest_request(
            state_store,
            body,
            llm_router=llm_router,
        )

    if clean_path == "/v2/evidence/interview/submit":
        if method != "POST":
            return 405, {
                "status": "error",
                "error": "Use POST /v2/evidence/interview/submit with a JSON request body.",
            }
        return handle_evidence_interview_submit_request(state_store, body)

    if clean_path == "/v2/evidence/vault":
        if method == "GET":
            return handle_evidence_vault_get_request(state_store, query)
        if method == "DELETE":
            return handle_evidence_vault_delete_request(state_store, query, body=body)
        return 405, {
            "status": "error",
            "error": "Use GET or DELETE /v2/evidence/vault.",
        }

    if method == "GET" and clean_path in ("/v2/studio", "/studio"):
        studio_html, source = render_local_studio_html(api_base="")
        return 200, {
            "status": "ok",
            "source": source,
            "content_type": "text/html; charset=utf-8",
            "html": studio_html,
        }

    if method == "GET" and clean_path == "/v2/published-artifacts":
        bucket = (query.get("bucket") or "").strip() or None
        prefix = (query.get("prefix") or "").strip()
        try:
            max_results = max(1, min(1000, int(query.get("max_results") or "200")))
        except ValueError:
            max_results = 200
        return 200, state_store.list_artifacts(
            bucket=bucket,
            prefix=prefix,
            max_results=max_results,
            include_output=True,
        )

    if clean_path == "/v2/published-artifacts/file":
        if method != "GET":
            return 405, {
                "status": "error",
                "error": "GET /v2/published-artifacts/file is read-only.",
            }
        raw_name = query.get("name", "")
        if not raw_name or not raw_name.strip():
            return 400, {
                "status": "error",
                "error": "Missing required query parameter 'name'.",
            }
        bucket = (query.get("bucket") or "").strip() or None
        download = (query.get("download") or "").strip().lower() in ("1", "true", "yes")
        try:
            artifact = state_store.read_artifact_bytes(raw_name, bucket=bucket)
        except ValueError as exc:
            return 400, {
                "status": "error",
                "error": f"Invalid artifact path: {exc}",
            }
        if artifact is None:
            return 404, {
                "status": "error",
                "error": f"Artifact not found: {raw_name}",
            }
        data, content_type, filename = artifact
        headers_out: dict[str, str] = {
            "Content-Type": content_type,
            "X-Content-Type-Options": "nosniff",
        }
        if download:
            safe_disp_name = _sanitize_content_disposition_filename(filename)
            headers_out["Content-Disposition"] = f'attachment; filename="{safe_disp_name}"'
        return 200, {
            "status": "ok",
            "name": raw_name,
            "bucket": bucket,
            "filename": filename,
            "content_type": content_type,
            "bytes": len(data),
            "download": download,
            "headers": headers_out,
            "body_bytes": data,
        }

    req_llm_model: str | None = None
    if isinstance(body, dict):
        raw_req_model = body.get("llm_model") if body.get("llm_model") is not None else body.get("model")
        if raw_req_model is not None:
            if not isinstance(raw_req_model, str):
                return 400, {"status": "error", "error": "'llm_model' must be a string."}
            cleaned_model = raw_req_model.strip()
            if cleaned_model and cleaned_model.lower() != "auto":
                if is_prohibited_sft_model(cleaned_model):
                    return 400, {
                        "status": "error",
                        "error": f"Model '{cleaned_model}' is a LegalAI Gemini SFT model and cannot be routed via FastAPI/local router.",
                    }
                req_llm_model = cleaned_model

    effective_body = body
    evidence_injection_meta: dict[str, Any] | None = None
    if method == "POST" and clean_path == "/v2/generate-masterpiece" and isinstance(body, dict):
        effective_body, evidence_injection_meta, err_resp = _inject_vault_evidence_for_generate(
            state_store,
            body,
        )
        if err_resp is not None:
            return err_resp

    prev_model = getattr(_REQUEST_MODEL_STATE, "llm_model", None)
    _REQUEST_MODEL_STATE.llm_model = req_llm_model
    try:
        code, resp = server_mod.dispatch_request(method, path, body=effective_body, headers=headers)
    finally:
        _REQUEST_MODEL_STATE.llm_model = prev_model

    if method == "GET" and clean_path in ("/", "/health") and code == 200 and isinstance(resp, dict):
        resp = {
            **resp,
            "runtime_mode": "local",
            "state_store": "LocalStateStore",
            "local_state_dir": str(state_store.root_dir),
        }
        return code, resp

    if (
        method == "POST"
        and clean_path == "/v2/generate-masterpiece"
        and code == 200
        and isinstance(resp, dict)
    ):
        payload = effective_body or {}
        if evidence_injection_meta is not None:
            resp = {**resp, "evidence_vault_injection": evidence_injection_meta}
        if isinstance(resp.get("deliverables"), dict) and bool(payload.get("save_local", True)):
            job_id = str(payload.get("job_id") or f"local-{uuid.uuid4().hex[:10]}")
            saved = state_store.save_published_deliverables(
                job_id,
                resp["deliverables"],
                summary=resp.get("summary") if isinstance(resp.get("summary"), dict) else None,
            )
            resp = {**resp, "local_output": saved}
        return code, resp

    return code, resp


def build_local_handler(
    server_mod: Any,
    state_store: LocalStateStore,
    *,
    llm_router: LocalLLMRouter | None = None,
    loaded_env_files: list[str] | tuple[str, ...] = (),
    quiet: bool = False,
) -> type[BaseHTTPRequestHandler]:
    """Build a `BaseHTTPRequestHandler` subclass with localhost CORS, `/v2/studio`, and `LocalStateStore`."""
    active_router = llm_router or LocalLLMRouter()
    env_files_tuple = tuple(loaded_env_files)

    class LocalWaterfallV2Handler(BaseHTTPRequestHandler):
        def _send_cors_headers(self) -> None:
            origin = _cors_origin_for(dict(self.headers))
            if origin:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
                self.send_header(
                    "Access-Control-Allow-Headers",
                    "Content-Type, Authorization, X-Requested-With, X-Forwarded-User, "
                    "X-Auth-Request-Email, X-Caller-Service",
                )
                self.send_header("Access-Control-Max-Age", "86400")
            self.send_header("Vary", "Origin")

        def _send_json(self, code: int, data: dict[str, Any]) -> None:
            safe_data = _sanitize_json_value(data)
            raw = json.dumps(safe_data, ensure_ascii=False, allow_nan=False).encode("utf-8")
            self.send_response(code)
            self._send_cors_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _send_html(self, code: int, html_text: str) -> None:
            raw = html_text.encode("utf-8")
            self.send_response(code)
            self._send_cors_headers()
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _send_bytes(
            self,
            code: int,
            raw: bytes,
            *,
            content_type: str = "application/octet-stream",
            extra_headers: dict[str, str] | None = None,
        ) -> None:
            self.send_response(code)
            self._send_cors_headers()
            self.send_header("Content-Type", content_type)
            self.send_header("X-Content-Type-Options", "nosniff")
            for hk, hv in (extra_headers or {}).items():
                if hk.lower() in ("content-type", "content-length", "x-content-type-options"):
                    continue
                self.send_header(hk, hv)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_OPTIONS(self) -> None:  # noqa: N802
            hdrs = dict(self.headers)
            has_origin = any(str(k).lower() == "origin" and str(v).strip() for k, v in hdrs.items())
            if has_origin and _cors_origin_for(hdrs) is None:
                self._send_json(
                    403,
                    {"error": "Cross-origin preflight rejected: only localhost origins are permitted."},
                )
                return
            self.send_response(204)
            self._send_cors_headers()
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            try:
                code, resp = dispatch_local_request(
                    server_mod,
                    state_store,
                    "GET",
                    self.path,
                    headers=dict(self.headers),
                    llm_router=active_router,
                    loaded_env_files=env_files_tuple,
                )
                try:
                    sp = urllib.parse.urlsplit(self.path)
                    clean_path = sp.path.rstrip("/") or "/"
                    qs = urllib.parse.parse_qs(sp.query)
                except ValueError:
                    clean_path = ""
                    qs = {}
                if (
                    code == 200
                    and clean_path in ("/v2/published-artifacts/file", "/v2/handoff/bundle.zip")
                    and isinstance(resp.get("body_bytes"), (bytes, bytearray))
                ):
                    extra_hdrs: dict[str, str] = {}
                    resp_hdrs = resp.get("headers") if isinstance(resp.get("headers"), dict) else {}
                    for hk, hv in resp_hdrs.items():
                        if hv is not None:
                            extra_hdrs[str(hk)] = str(hv)
                    self._send_bytes(
                        200,
                        bytes(resp["body_bytes"]),
                        content_type=str(resp.get("content_type") or "application/octet-stream"),
                        extra_headers=extra_hdrs,
                    )
                    return
                if (
                    code == 200
                    and clean_path in ("/v2/dashboard", "/v2/studio", "/studio")
                    and qs.get("format", [""])[0].lower() != "json"
                    and isinstance(resp.get("html"), str)
                ):
                    self._send_html(200, resp["html"])
                    return
                self._send_json(code, resp)
            except Exception as exc:
                self._send_json(500, {"error": f"{type(exc).__name__}: {exc}"})

        def do_POST(self) -> None:  # noqa: N802
            try:
                raw_len = self.headers.get("Content-Length", "0")
                try:
                    length = int(raw_len)
                except (TypeError, ValueError):
                    self._send_json(400, {"error": f"Invalid Content-Length header: {raw_len!r}"})
                    return
                if length < 0:
                    self._send_json(400, {"error": "Negative Content-Length header is not allowed"})
                    return
                max_body_bytes = server_mod._effective_max_request_body_bytes()
                if length > max_body_bytes:
                    self._send_json(
                        413,
                        {
                            "error": "Payload Too Large",
                            "max_bytes": max_body_bytes,
                            "content_length": length,
                        },
                    )
                    return
                raw_bytes = self.rfile.read(length) if length > 0 else b"{}"
                if len(raw_bytes) > max_body_bytes:
                    self._send_json(
                        413,
                        {
                            "error": "Payload Too Large",
                            "max_bytes": max_body_bytes,
                            "content_length": len(raw_bytes),
                        },
                    )
                    return
                try:
                    raw = raw_bytes.decode("utf-8")
                    body = json.loads(raw, parse_constant=_reject_nonfinite_json_constant) if raw.strip() else {}
                except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError) as exc:
                    self._send_json(400, {"error": f"Invalid JSON request body: {exc}"})
                    return
                if not isinstance(body, dict):
                    self._send_json(400, {"error": "Request body must be a JSON object."})
                    return
                code, resp = dispatch_local_request(
                    server_mod,
                    state_store,
                    "POST",
                    self.path,
                    body=body,
                    headers=dict(self.headers),
                    llm_router=active_router,
                    loaded_env_files=env_files_tuple,
                )
                self._send_json(code, resp)
            except Exception as exc:
                self._send_json(500, {"error": f"{type(exc).__name__}: {exc}"})

        def do_DELETE(self) -> None:  # noqa: N802
            try:
                body: dict[str, Any] | None = None
                raw_len = self.headers.get("Content-Length", "0")
                try:
                    length = int(raw_len)
                except (TypeError, ValueError):
                    self._send_json(400, {"error": f"Invalid Content-Length header: {raw_len!r}"})
                    return
                if length < 0:
                    self._send_json(400, {"error": "Negative Content-Length header is not allowed"})
                    return
                if length > 0:
                    max_body_bytes = server_mod._effective_max_request_body_bytes()
                    if length > max_body_bytes:
                        self._send_json(
                            413,
                            {
                                "error": "Payload Too Large",
                                "max_bytes": max_body_bytes,
                                "content_length": length,
                            },
                        )
                        return
                    raw_bytes = self.rfile.read(length)
                    try:
                        raw = raw_bytes.decode("utf-8")
                        parsed = json.loads(raw, parse_constant=_reject_nonfinite_json_constant) if raw.strip() else {}
                    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError) as exc:
                        self._send_json(400, {"error": f"Invalid JSON request body: {exc}"})
                        return
                    if not isinstance(parsed, dict):
                        self._send_json(400, {"error": "Request body must be a JSON object."})
                        return
                    body = parsed
                code, resp = dispatch_local_request(
                    server_mod,
                    state_store,
                    "DELETE",
                    self.path,
                    body=body,
                    headers=dict(self.headers),
                    llm_router=active_router,
                    loaded_env_files=env_files_tuple,
                )
                self._send_json(code, resp)
            except Exception as exc:
                self._send_json(500, {"error": f"{type(exc).__name__}: {exc}"})

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            if not quiet:
                super().log_message(format, *args)

    return LocalWaterfallV2Handler


def create_local_server(
    *,
    host: str = "127.0.0.1",
    port: int = 8088,
    state_dir: str | os.PathLike[str] | None = None,
    llm_router: LocalLLMRouter | None = None,
    load_env: bool = True,
    env_root: str | os.PathLike[str] | None = None,
    quiet: bool = False,
) -> tuple[ThreadingHTTPServer, LocalStateStore, Any]:
    """Instantiate a ready-to-serve local `ThreadingHTTPServer`, its `LocalStateStore`, and server module."""
    loaded_files: list[str] = []
    if load_env:
        search_dirs = [env_root] if env_root is not None else [APP_ROOT]
        env_report = load_local_env_files(search_dirs=search_dirs)
        loaded_files = list(env_report.get("loaded_files") or [])
    store = LocalStateStore(state_dir)
    router = llm_router or LocalLLMRouter()
    server_mod = load_local_server_module(store, llm_router=router)
    handler_cls = build_local_handler(
        server_mod,
        store,
        llm_router=router,
        loaded_env_files=loaded_files,
        quiet=quiet,
    )
    httpd = ThreadingHTTPServer((host, port), handler_cls)
    return httpd, store, server_mod


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Local PC HTTP Server for Enterprise Waterfall v2 (zero GCP/GCS spend)"
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8088")), help="Bind port (default: 8088)")
    parser.add_argument(
        "--state-dir",
        default=os.getenv("WATERFALL_LOCAL_STATE_DIR", str(DEFAULT_STATE_DIR)),
        help="Root directory for LocalStateStore checkpoints, ledgers, and output deliverables",
    )
    parser.add_argument("--quiet", action="store_true", help="Suppress per-request access logs")
    args = parser.parse_args(argv)

    httpd, store, _server_mod = create_local_server(
        host=args.host,
        port=args.port,
        state_dir=args.state_dir,
        quiet=args.quiet,
    )
    actual_host, actual_port = httpd.server_address[:2]
    print(
        f"seo-waterfall-v2-local listening on http://{actual_host}:{actual_port} "
        f"(studio: http://{actual_host}:{actual_port}/v2/studio | state_dir: {store.root_dir})",
        flush=True,
    )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
