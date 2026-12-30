#!/usr/bin/env python3
"""
Safe `.env.local` / `.env` loader with strict secret redaction for Local PC
Enterprise Waterfall v2 (`local_env_loader.py`).

Zero external dependencies. Never prints, logs, or returns API keys, tokens,
or passwords. Existing process environment variables win by default
(`override=False`), and `.env.local` takes precedence over `.env`.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping, MutableMapping

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SECRET_KEY_TOKENS: tuple[str, ...] = (
    "KEY",
    "SECRET",
    "TOKEN",
    "PASSWORD",
    "PASSWD",
    "CREDENTIAL",
    "AUTH",
    "PRIVATE",
    "COOKIE",
    "BEARER",
)

# Known local runtime variables surfaced in `GET /v2/local-config` (secrets are boolean-only)
KNOWN_LOCAL_SAFE_VARS: tuple[str, ...] = (
    "WATERFALL_LOCAL_HOST",
    "WATERFALL_LOCAL_PORT",
    "WATERFALL_LOCAL_STATE_DIR",
    "WATERFALL_LOCAL_OUTPUT_DIR",
    "WATERFALL_LOCAL_TRACES_FILE",
    "STATELESS_LLM_PROXY_URL",
    "STATELESS_LLM_PROXY_MODEL",
    "OLLAMA_BASE_URL",
    "OLLAMA_MODEL",
    "OLLAMA_ENABLED",
    "OPENROUTER_MODEL",
    "OPENAI_MODEL",
    "ANTHROPIC_MODEL",
    "DEEPSEEK_MODEL",
    "GEMINI_MODEL",
    "MOONSHOT_MODEL",
    "ZAI_MODEL",
    "QWEN_MODEL",
)

KNOWN_SECRET_VARS: tuple[str, ...] = (
    "STATELESS_LLM_PROXY_API_KEY",
    "LLM_PROXY_API_KEY",
    "OPENROUTER_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "DEEPSEEK_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "MOONSHOT_API_KEY",
    "KIMI_API_KEY",
    "ZAI_API_KEY",
    "QWEN_API_KEY",
    "DASHSCOPE_API_KEY",
    "QWEN_TOKEN_PLAN_API_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_PUBLIC_KEY",
)


def is_secret_key(key: str) -> bool:
    """Return True if an environment variable name is likely to hold a secret."""
    upper = str(key or "").strip().upper()
    return any(tok in upper for tok in _SECRET_KEY_TOKENS)


def _sanitize_safe_value(key: str, value: str) -> str:
    """Sanitize a non-secret value (strip embedded URL credentials/query strings)."""
    if is_secret_key(key):
        return "[REDACTED]" if value else ""
    raw = str(value or "").strip()
    if "://" in raw:
        if "?" in raw:
            raw = raw.split("?", 1)[0]
        scheme, rest = raw.split("://", 1)
        head = rest.split("/", 1)[0]
        if "@" in head:
            host_only = head.split("@", 1)[-1]
            tail = "/" + rest.split("/", 1)[1] if "/" in rest else ""
            raw = f"{scheme}://{host_only}{tail}"
    return raw


def parse_env_text(text: str) -> dict[str, str]:
    """Parse `.env` / `.env.local` text into `{key: value}` without executing code."""
    parsed: dict[str, str] = {}
    cleaned_text = str(text or "").lstrip("\ufeff")
    for raw_line in cleaned_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        export_match = re.match(r"^export\s+(.+)$", line)
        if export_match and "=" in export_match.group(1):
            line = export_match.group(1).strip()
        if "=" not in line:
            continue
        key, raw_val = line.split("=", 1)
        key = key.strip()
        if not _KEY_RE.match(key):
            continue
        val = raw_val.strip()
        if val.startswith('"'):
            # Parse double-quoted value up to matching unescaped quote (allow trailing comment)
            buf: list[str] = []
            i = 1
            closed = False
            while i < len(val):
                ch = val[i]
                if ch == "\\" and i + 1 < len(val):
                    nxt = val[i + 1]
                    if nxt == "n":
                        buf.append("\n")
                    elif nxt == "r":
                        buf.append("\r")
                    elif nxt == "t":
                        buf.append("\t")
                    else:
                        buf.append(nxt)
                    i += 2
                    continue
                if ch == '"':
                    closed = True
                    break
                buf.append(ch)
                i += 1
            val = "".join(buf) if closed else val
        elif val.startswith("'"):
            end_q = val.find("'", 1)
            val = val[1:end_q] if end_q > 0 else val
        else:
            # Strip inline comment preceded by any whitespace (spaces or tabs)
            val = re.split(r"\s+#", val, maxsplit=1)[0].strip()
        parsed[key] = val
    return parsed


def load_local_env_files(
    search_dirs: Iterable[str | os.PathLike[str]] | str | os.PathLike[str] | None = None,
    *,
    env_files: tuple[str, ...] = (".env.local", ".env"),
    override: bool = False,
    target_env: MutableMapping[str, str] | None = None,
) -> dict[str, Any]:
    """
    Safely load `.env.local` and `.env` across `search_dirs` into `target_env` (defaults to `os.environ`).

    Precedence:
      - When `override=False` (default): existing non-empty `target_env` values win, then
        earlier directories in `search_dirs`, then earlier files in `env_files` (`.env.local` beats `.env`).
      - When `override=True`: file values overwrite existing `target_env` values, while still
        preserving earlier-file precedence (`.env.local` beats `.env`).
      - Returns a strictly redacted load report (never includes secret values).
    """
    if search_dirs is None:
        raw_dirs: list[str | os.PathLike[str]] = [REPO_ROOT]
    elif isinstance(search_dirs, (str, os.PathLike)):
        raw_dirs = [search_dirs]
    else:
        raw_dirs = list(search_dirs) or [REPO_ROOT]

    resolved_dirs: list[Path] = []
    seen_dirs: set[Path] = set()
    for d in raw_dirs:
        p = Path(d).resolve()
        if p not in seen_dirs:
            seen_dirs.add(p)
            resolved_dirs.append(p)

    env_map: MutableMapping[str, str] = target_env if target_env is not None else os.environ

    loaded_files: list[str] = []
    applied_keys: list[str] = []
    skipped_existing_keys: list[str] = []
    seen_from_files: set[str] = set()

    for base in resolved_dirs:
        for fname in env_files:
            fpath = base / fname
            if not fpath.is_file():
                continue
            try:
                text = fpath.read_text(encoding="utf-8-sig")
            except OSError:
                continue
            loaded_files.append(str(fpath))
            kv = parse_env_text(text)
            for k, v in kv.items():
                if k in seen_from_files:
                    continue
                if not override and k in env_map and str(env_map.get(k) or "").strip() != "":
                    if k not in skipped_existing_keys:
                        skipped_existing_keys.append(k)
                    seen_from_files.add(k)
                    continue
                env_map[k] = v
                seen_from_files.add(k)
                if k not in applied_keys:
                    applied_keys.append(k)

    return {
        "status": "ok",
        "root_dir": str(resolved_dirs[0]) if resolved_dirs else str(REPO_ROOT),
        "search_dirs": [str(d) for d in resolved_dirs],
        "loaded_files": loaded_files,
        "applied_count": len(applied_keys),
        "applied_keys": sorted(applied_keys),
        "skipped_existing_count": len(skipped_existing_keys),
        "skipped_existing_keys": sorted(skipped_existing_keys),
        "override": bool(override),
        "redacted": True,
    }


def load_local_env(
    root_dir: str | os.PathLike[str] | None = None,
    *,
    env_files: tuple[str, ...] = (".env.local", ".env"),
    override: bool = False,
    target_env: MutableMapping[str, str] | None = None,
) -> dict[str, Any]:
    """Convenience single-directory wrapper around `load_local_env_files`."""
    dirs = [root_dir] if root_dir is not None else [REPO_ROOT]
    return load_local_env_files(
        search_dirs=dirs,
        env_files=env_files,
        override=override,
        target_env=target_env,
    )


def get_redacted_env_status(
    env: Mapping[str, str] | None = None,
    *,
    loaded_files: list[str] | tuple[str, ...] = (),
) -> dict[str, Any]:
    """Return a strictly redacted summary of local runtime configuration."""
    source = env if env is not None else os.environ
    safe_settings: dict[str, str | None] = {}
    for key in KNOWN_LOCAL_SAFE_VARS:
        raw = str(source.get(key) or "").strip()
        safe_settings[key] = _sanitize_safe_value(key, raw) if raw else None

    secret_flags: dict[str, bool] = {}
    for key in KNOWN_SECRET_VARS:
        secret_flags[key] = bool(str(source.get(key) or "").strip())

    return {
        "redacted": True,
        "loaded_files": list(loaded_files),
        "safe_settings": safe_settings,
        "configured_secrets": secret_flags,
        "configured_secret_count": sum(1 for v in secret_flags.values() if v),
    }


def get_redacted_local_config(
    env: Mapping[str, str] | None = None,
    *,
    loaded_files: list[str] | tuple[str, ...] = (),
    llm_router: Any | None = None,
    state_dir: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """
    Return the full read-only, strictly redacted local configuration snapshot for
    `GET /v2/local-config`, combining safe non-secret settings, boolean secret flags
    (`set: true/false`), and `LocalLLMRouter.get_provider_status()`.
    """
    from local_llm_router import LocalLLMRouter

    source = env if env is not None else os.environ
    env_status = get_redacted_env_status(source, loaded_files=loaded_files)
    router = llm_router if llm_router is not None else LocalLLMRouter(env=source)
    provider_status = router.get_provider_status()

    safe_settings = dict(env_status["safe_settings"])
    resolved_state_dir = (
        str(state_dir)
        if state_dir is not None
        else (safe_settings.get("WATERFALL_LOCAL_STATE_DIR") or str(REPO_ROOT / ".local_state"))
    )
    resolved_port = (
        safe_settings.get("WATERFALL_LOCAL_PORT")
        or _sanitize_safe_value("PORT", str(source.get("PORT") or ""))
        or "8088"
    )
    safe_settings["WATERFALL_LOCAL_STATE_DIR"] = resolved_state_dir
    safe_settings["WATERFALL_LOCAL_PORT"] = resolved_port

    secrets_meta: dict[str, dict[str, bool]] = {
        key: {"set": bool(is_set)}
        for key, is_set in env_status["configured_secrets"].items()
    }

    return {
        "status": "ok",
        "read_only": True,
        "redacted": True,
        "runtime_mode": "local",
        "state_store": "LocalStateStore",
        "local_state_dir": resolved_state_dir,
        "WATERFALL_LOCAL_STATE_DIR": resolved_state_dir,
        "WATERFALL_LOCAL_PORT": resolved_port,
        "live_routing_enabled": provider_status["healthy_count"] > 0,
        "active_provider": provider_status["active_provider"],
        "secrets": secrets_meta,
        "safe_settings": safe_settings,
        "env": env_status,
        "providers": provider_status,
    }
