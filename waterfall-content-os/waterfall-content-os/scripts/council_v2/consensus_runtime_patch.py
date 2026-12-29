#!/usr/bin/env python3
"""
Standalone Runtime Parity Helpers for `run_5model_consensus.py` (CLI / Cloud Run).

Pure Python standard-library helpers providing:
  1. `resolve_proxy_endpoint_and_key`: multi-env URL/key resolution with `/v1` normalization.
  2. `discover_live_proxy_models`: thread-safe TTL-cached `/v1/models` catalog fetcher.
  3. `filter_live_candidates_for_slot`: vendor-family live model remapping for stale config defaults.
  4. `extract_balanced_json_object`: `<think>` + fence stripping and string-aware balanced `{...}` parser.
  5. `invoke_proxy_chat_with_retry`: unthrottled output token handling + exponential backoff/jitter across 429/5xx.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import re
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Mapping

__all__ = [
    "PROXY_URL_ENV_KEYS",
    "PROXY_KEY_ENV_KEYS",
    "VENDOR_FAMILY_PREFERRED_MODELS",
    "VENDOR_FAMILY_PREFIXES",
    "resolve_proxy_endpoint_and_key",
    "discover_live_proxy_models",
    "clear_models_cache",
    "filter_live_candidates_for_slot",
    "extract_balanced_json_object",
    "invoke_proxy_chat_with_retry",
]

PROXY_URL_ENV_KEYS: tuple[str, ...] = (
    "LLM_PROXY_URL",
    "STATELESS_LLM_PROXY_URL",
    "STATELESS_PROXY_URL",
    "FASTAPI_PROXY_URL",
    "COUNCIL_LLM_PROXY_URL",
)

PROXY_KEY_ENV_KEYS: tuple[str, ...] = (
    "LLM_PROXY_API_KEY",
    "STATELESS_LLM_PROXY_API_KEY",
    "STATELESS_PROXY_KEY",
    "GATEWAY_API_KEY",
    "COUNCIL_LLM_PROXY_API_KEY",
)

VENDOR_FAMILY_PREFERRED_MODELS: dict[str, tuple[str, ...]] = {
    "claude": (
        "claude-opus-5-5",
        "claude-sonnet-5-5",
        "claude-fable-5-2",
        "claude-haiku-5-5",
        "claude-opus-5-6",
        "claude-sonnet-5-6",
    ),
    "openai": (
        "gpt-6-astra",
        "gpt-6.2-astra",
        "gpt-5.6-sol",
        "gpt-5.6-terra",
    ),
    "vertex_gemini": (
        "gemini-4-argon",
        "gemini-4-neon",
        "gemini-3.8-flash",
        "gemini-4-hydrogen",
    ),
    "qwen_token_plan": (
        "qwen4-max",
        "qwen3.8-max",
        "qwen3.8-flash",
        "qwen3.8-max-token-plan",
        "qwen3.8-flash-token-plan",
        "qwen3.6-plus",
    ),
    "chinese_llm": (
        "glm-5.4",
        "glm-5.3-prime",
        "deepseek-v4-pro",
        "kimi-k3.1-pro",
        "glm-5.3",
        "deepseek-chat",
        "deepseek-reasoner",
        "kimi-k2.5",
    ),
}

VENDOR_FAMILY_PREFIXES: dict[str, tuple[str, ...]] = {
    "claude": ("claude-", "anthropic/"),
    "openai": ("gpt-", "o1-", "o3-", "o4-", "openai/"),
    "vertex_gemini": ("gemini-", "vertex/", "google/"),
    "qwen_token_plan": ("qwen", "alibaba/"),
    "chinese_llm": ("glm-", "deepseek", "kimi-", "moonshot", "zhipu/"),
}

_SLOT_ALIAS_MAP: dict[str, str] = {
    "claude": "claude",
    "anthropic": "claude",
    "openai": "openai",
    "vertex_gemini": "vertex_gemini",
    "google_vertex": "vertex_gemini",
    "gemini": "vertex_gemini",
    "qwen_token_plan": "qwen_token_plan",
    "alibaba_qwen_token_plan": "qwen_token_plan",
    "qwen": "qwen_token_plan",
    "chinese_llm": "chinese_llm",
    "zhipu_glm": "chinese_llm",
    "glm": "chinese_llm",
    "deepseek": "chinese_llm",
    "kimi": "chinese_llm",
}

_THINK_BLOCK_RE = re.compile(r"<think\b[^>]*>.*?</think>", flags=re.IGNORECASE | re.DOTALL)
_FENCED_BLOCK_RE = re.compile(r"```(?:json)?\s*(.*?)```", flags=re.IGNORECASE | re.DOTALL)
_ENDPOINT_SUFFIX_RE = re.compile(
    r"/(?:chat/completions|completions|models|invoke)$", flags=re.IGNORECASE
)
_REPEATED_V1_RE = re.compile(r"(?:/v1){2,}", flags=re.IGNORECASE)
_TRAILING_V1_RE = re.compile(r"(?:/v1)+$", flags=re.IGNORECASE)

_MODELS_CACHE_LOCK = threading.Lock()
_MODELS_CACHE: dict[tuple[str, str], tuple[float, list[str]]] = {}
_DEFAULT_MODELS_TTL_SECONDS = 300.0

_RETRYABLE_HTTP_CODES = frozenset({408, 429, 500, 502, 503, 504})


def _normalize_proxy_urls(base_url: str) -> tuple[str, str]:
    """Normalize any proxy base/endpoint URL into `(chat_completions_url, models_url)` without `/v1/v1`."""
    raw = (base_url or "").strip().rstrip("/")
    if not raw:
        return "", ""
    raw = _ENDPOINT_SUFFIX_RE.sub("", raw).rstrip("/")
    raw = _TRAILING_V1_RE.sub("/v1", raw)
    if not raw.lower().endswith("/v1"):
        raw = f"{raw}/v1"
    raw = _REPEATED_V1_RE.sub("/v1", raw)
    return f"{raw}/chat/completions", f"{raw}/models"


def _extract_first_key(raw_value: str) -> str:
    for part in str(raw_value or "").split(","):
        cleaned = part.strip()
        if cleaned:
            return cleaned
    return ""


def resolve_proxy_endpoint_and_key(
    env: Mapping[str, str] | None = None,
) -> tuple[str, str, str]:
    """
    Resolve `(chat_completions_url, models_url, api_key)` from environment variables.

    URL precedence:
        `LLM_PROXY_URL` -> `STATELESS_LLM_PROXY_URL` -> `STATELESS_PROXY_URL` -> `FASTAPI_PROXY_URL`
        (followed by `COUNCIL_LLM_PROXY_URL` for backward compatibility).

    API key precedence:
        `LLM_PROXY_API_KEY` -> `STATELESS_LLM_PROXY_API_KEY` -> `STATELESS_PROXY_KEY` -> `GATEWAY_API_KEY`
        (followed by `COUNCIL_LLM_PROXY_API_KEY` for backward compatibility).
    """
    env_map: Mapping[str, str] = env if env is not None else os.environ

    chosen_url = ""
    for env_key in PROXY_URL_ENV_KEYS:
        val = str(env_map.get(env_key) or "").strip()
        if not val:
            continue
        if val.lower().startswith("direct"):
            continue
        chosen_url = val
        break

    chosen_key = ""
    for env_key in PROXY_KEY_ENV_KEYS:
        val = _extract_first_key(str(env_map.get(env_key) or ""))
        if val:
            chosen_key = val
            break

    chat_url, models_url = _normalize_proxy_urls(chosen_url)
    return chat_url, models_url, chosen_key


def clear_models_cache() -> None:
    """Clear the thread-safe `/v1/models` TTL cache (useful in tests)."""
    with _MODELS_CACHE_LOCK:
        _MODELS_CACHE.clear()


def _parse_models_payload(payload: Any) -> list[str]:
    items: list[Any] = []
    if isinstance(payload, dict):
        if isinstance(payload.get("data"), list):
            items = payload["data"]
        elif isinstance(payload.get("models"), list):
            items = payload["models"]
    elif isinstance(payload, list):
        items = payload

    models: list[str] = []
    seen: set[str] = set()
    for item in items:
        mid = ""
        if isinstance(item, str):
            mid = item.strip()
        elif isinstance(item, dict):
            mid = str(item.get("id") or item.get("model") or item.get("name") or "").strip()
        if mid and mid not in seen:
            seen.add(mid)
            models.append(mid)
    return models


def discover_live_proxy_models(
    models_url: str,
    api_key: str,
    timeout: float = 15.0,
    *,
    ttl_seconds: float = _DEFAULT_MODELS_TTL_SECONDS,
    force_refresh: bool = False,
    _urlopen: Callable[..., Any] | None = None,
) -> list[str]:
    """
    Thread-safe TTL-cached fetcher for an OpenAI-compatible `/v1/models` catalog.

    Returns a deduplicated list of live model IDs, or `[]` if unreachable/unconfigured.
    Never raises on network or parse failure; serves stale cache if a refresh fails.
    """
    url = (models_url or "").strip()
    if not url:
        return []

    key = _extract_first_key(api_key)
    key_fp = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16] if key else ""
    cache_key = (url, key_fp)
    now = time.monotonic()

    stale_models: list[str] | None = None
    with _MODELS_CACHE_LOCK:
        cached = _MODELS_CACHE.get(cache_key)
        if cached is not None:
            cached_at, cached_models = cached
            stale_models = list(cached_models)
            if not force_refresh and (now - cached_at) < max(0.0, float(ttl_seconds)):
                return list(cached_models)

    headers = {"Accept": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url, headers=headers, method="GET")
    opener = _urlopen or urllib.request.urlopen

    try:
        with opener(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        parsed = json.loads(raw)
        models = _parse_models_payload(parsed)
    except Exception:
        return stale_models if stale_models is not None else []

    if models:
        with _MODELS_CACHE_LOCK:
            _MODELS_CACHE[cache_key] = (time.monotonic(), list(models))
        return models
    return stale_models if stale_models is not None else []


def _resolve_vendor_family(slot: Mapping[str, Any]) -> str:
    for field in ("slot_id", "provider", "vendor"):
        val = str(slot.get(field) or "").strip().lower()
        if val in _SLOT_ALIAS_MAP:
            return _SLOT_ALIAS_MAP[val]
    return str(slot.get("slot_id") or "").strip().lower()


def filter_live_candidates_for_slot(
    slot: Mapping[str, Any],
    available_models: list[str],
    env: Mapping[str, str] | None = None,
) -> list[str]:
    """
    Resolve and filter candidate models for a council vendor slot against live proxy models.

    - Respects `slot["env_model_key"]` override, `primary_model`, and `fallback_models`.
    - When `available_models` is empty, returns the configured candidates unchanged.
    - When `available_models` is populated, keeps only models actually available on the proxy
      and remaps stale defaults (e.g., `claude-opus-5-6`, `qwen3.8-max-token-plan`) onto
      live proxy models belonging strictly to that exact vendor family.
    """
    env_map: Mapping[str, str] = env if env is not None else os.environ
    env_key = str(slot.get("env_model_key") or "").strip()
    env_override = str(env_map.get(env_key) or "").strip() if env_key else ""
    primary = str(slot.get("primary_model") or "").strip()
    fallbacks = [str(x).strip() for x in (slot.get("fallback_models") or []) if str(x).strip()]

    configured: list[str] = []
    for cand in [env_override, primary, *fallbacks]:
        if cand and cand not in configured:
            configured.append(cand)

    if not available_models:
        return configured

    avail_by_lower: dict[str, str] = {}
    for m in available_models:
        ms = str(m or "").strip()
        if ms and ms.lower() not in avail_by_lower:
            avail_by_lower[ms.lower()] = ms

    family = _resolve_vendor_family(slot)
    result: list[str] = []
    seen_lower: set[str] = set()

    def _add_if_live(candidate: str) -> None:
        cl = candidate.lower()
        if cl in avail_by_lower and cl not in seen_lower:
            seen_lower.add(cl)
            result.append(avail_by_lower[cl])

    # 1. Exact matches from env override, primary, and configured fallbacks.
    for cand in configured:
        _add_if_live(cand)

    # 2. Vendor-family preferred live models (remaps stale config defaults).
    for pref in VENDOR_FAMILY_PREFERRED_MODELS.get(family, ()):
        _add_if_live(pref)

    # 3. Any other live model matching this exact vendor family's prefixes.
    prefixes = VENDOR_FAMILY_PREFIXES.get(family, ())
    if prefixes:
        for m in available_models:
            ms = str(m or "").strip()
            ml = ms.lower()
            if ml in seen_lower:
                continue
            if any(ml.startswith(p) for p in prefixes):
                seen_lower.add(ml)
                result.append(ms)

    return result


def _iter_balanced_json_candidates(text: str) -> list[str]:
    """Scan `text` for balanced `{...}` substrings while respecting JSON string escapes."""
    candidates: list[str] = []
    n = len(text)
    idx = 0
    while idx < n:
        start = text.find("{", idx)
        if start < 0:
            break
        depth = 0
        in_string = False
        escaped = False
        end = -1
        for pos in range(start, n):
            ch = text[pos]
            if in_string:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_string = False
                continue
            if ch == '"':
                in_string = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = pos
                    break
        if end > start:
            candidates.append(text[start : end + 1])
            idx = end + 1
        else:
            idx = start + 1
    return candidates


def extract_balanced_json_object(raw_text: str | dict[str, Any]) -> dict[str, Any]:
    """
    Extract the first valid balanced JSON object from raw LLM output.

    Strips `<think>...</think>` reasoning blocks and ```json ... ``` markdown fences,
    then parses the first balanced `{...}` object using a string-aware brace scanner
    (preserving `{{row.L1-000.field}}` placeholders inside JSON strings).
    Returns `{"raw_text": cleaned}` if no valid JSON object is found.
    """
    if isinstance(raw_text, dict):
        return raw_text

    text = str(raw_text or "")
    # 1. Strip all <think>...</think> blocks.
    cleaned = _THINK_BLOCK_RE.sub("", text).strip()

    # 2. Try fenced blocks first (e.g. ```json ... ```), in order of appearance.
    fenced_blocks = [m.group(1).strip() for m in _FENCED_BLOCK_RE.finditer(cleaned) if m.group(1).strip()]
    for block in fenced_blocks:
        try:
            val = json.loads(block)
            if isinstance(val, dict):
                return val
        except Exception:
            pass
        for candidate in _iter_balanced_json_candidates(block):
            try:
                val = json.loads(candidate)
                if isinstance(val, dict):
                    return val
            except Exception:
                continue

    # 3. Strip outer fences if present and try direct parse.
    unfenced = cleaned
    if unfenced.startswith("```"):
        unfenced = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", unfenced)
        unfenced = re.sub(r"\s*```$", "", unfenced).strip()

    try:
        val = json.loads(unfenced)
        if isinstance(val, dict):
            return val
    except Exception:
        pass

    # 4. Scan for the first valid balanced `{...}` object.
    for candidate in _iter_balanced_json_candidates(unfenced):
        try:
            val = json.loads(candidate)
            if isinstance(val, dict):
                return val
        except Exception:
            continue

    return {"raw_text": unfenced}


def _extract_content_and_usage(data: Any, fallback_model: str) -> tuple[str, str, dict[str, Any]]:
    content = ""
    model_used = fallback_model
    usage: dict[str, Any] = {}

    if isinstance(data, dict):
        if data.get("model"):
            model_used = str(data["model"]).strip() or fallback_model
        raw_usage = data.get("usage")
        if isinstance(raw_usage, dict):
            usage = dict(raw_usage)

        choices = data.get("choices")
        if isinstance(choices, list) and choices:
            first = choices[0] if isinstance(choices[0], dict) else {}
            msg = first.get("message")
            if isinstance(msg, dict):
                raw_content = msg.get("content")
                if isinstance(raw_content, list):
                    content = "".join(
                        str(b.get("text", "")) for b in raw_content if isinstance(b, dict)
                    )
                elif raw_content is not None:
                    content = str(raw_content)
        if not content and isinstance(data.get("content"), list):
            content = "".join(
                str(b.get("text", "")) for b in data["content"] if isinstance(b, dict)
            )
        if not content and "output" in data:
            out = data["output"]
            content = out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)
        if not content:
            content = json.dumps(data, ensure_ascii=False)
    else:
        content = str(data or "")

    return content, model_used, usage


def _parse_retry_after(headers: Any, cap_seconds: float) -> float | None:
    if headers is None:
        return None
    try:
        raw = headers.get("Retry-After")
    except Exception:
        raw = None
    if not raw:
        return None
    try:
        sec = float(str(raw).strip())
        if sec >= 0:
            return min(cap_seconds, sec)
    except ValueError:
        return None
    return None


def invoke_proxy_chat_with_retry(
    *,
    model_id: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.2,
    max_tokens: int | None = None,
    thinking: str = "medium",
    proxy_url: str | None = None,
    api_key: str | None = None,
    timeout: float = 120.0,
    attempts: int = 4,
    base_backoff: float = 1.5,
    max_backoff: float = 30.0,
    unthrottled: bool = True,
    env: Mapping[str, str] | None = None,
    caller_service: str | None = None,
    _urlopen: Callable[..., Any] | None = None,
    _sleep: Callable[[float], None] | None = None,
) -> dict[str, Any]:
    """
    Invoke an OpenAI-compatible proxy `/v1/chat/completions` endpoint with:
      - Automatic `/v1` normalization and multi-env URL/key resolution.
      - Unthrottled output token handling: when `unthrottled=True` (default), omits
        `max_tokens` whenever `max_tokens is None` or `max_tokens <= 4096` so reasoning
        and frontier models are never truncated at 4096 tokens.
      - Exponential backoff + jitter across HTTP 408/429/5xx and transient network errors,
        honoring `Retry-After` headers when present.
      - Returns `{"content", "latency_ms", "model_used", "usage"}`.
    """
    env_map: Mapping[str, str] = env if env is not None else os.environ
    resolved_chat_url, _, resolved_key = resolve_proxy_endpoint_and_key(env_map)

    if proxy_url is not None and str(proxy_url).strip():
        raw_override = str(proxy_url).strip()
        if raw_override.lower().startswith("direct"):
            raise RuntimeError("direct proxy mode not supported in standalone consensus runner")
        chat_url, _ = _normalize_proxy_urls(raw_override)
    else:
        chat_url = resolved_chat_url

    if not chat_url:
        raise RuntimeError("LLM proxy URL not configured")

    key = _extract_first_key(api_key) if api_key else resolved_key
    caller = (
        caller_service
        or str(env_map.get("LLM_PROXY_CALLER_SERVICE") or "").strip()
        or str(env_map.get("K_SERVICE") or "").strip()
        or "seo-waterfall-v2-runner"
    )

    thinking_enabled = str(thinking or "").strip().lower() not in ("", "off", "none", "disabled")
    env_unthrottled = str(env_map.get("COUNCIL_UNTHROTTLED_OUTPUT", "true")).strip().lower() not in (
        "0",
        "false",
        "no",
    )
    effective_unthrottled = bool(unthrottled and env_unthrottled)

    payload: dict[str, Any] = {
        "model": model_id,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    # Never cap reasoning/frontier models at <=4096 tokens when unthrottled mode is enabled.
    if max_tokens is not None and int(max_tokens) > 0:
        if not effective_unthrottled or int(max_tokens) > 4096:
            payload["max_tokens"] = int(max_tokens)

    if not thinking_enabled:
        payload["thinking"] = {"type": "disabled"}

    opener = _urlopen or urllib.request.urlopen
    sleeper = _sleep or time.sleep
    max_attempts = max(1, int(attempts))
    last_err: Exception | None = None

    for attempt in range(max_attempts):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "X-Caller-Service": caller,
        }
        if key:
            headers["Authorization"] = f"Bearer {key}"
        req = urllib.request.Request(chat_url, data=body, headers=headers, method="POST")

        retry_after: float | None = None
        try:
            t0 = time.monotonic()
            with opener(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            latency_ms = int((time.monotonic() - t0) * 1000)
            data = json.loads(raw)
            content, model_used, usage = _extract_content_and_usage(data, model_id)
            return {
                "content": content,
                "latency_ms": latency_ms,
                "model_used": model_used,
                "usage": usage,
            }
        except urllib.error.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read().decode("utf-8", errors="replace")[:400]
            except Exception:
                pass
            last_err = RuntimeError(f"HTTP {exc.code}: {err_body}")
            if exc.code == 400:
                stripped = False
                if "thinking" in payload:
                    payload.pop("thinking", None)
                    stripped = True
                elif "temperature" in payload and "temperature" in err_body.lower():
                    payload.pop("temperature", None)
                    stripped = True
                if stripped and attempt < max_attempts - 1:
                    continue
            if exc.code not in _RETRYABLE_HTTP_CODES:
                raise last_err
            retry_after = _parse_retry_after(getattr(exc, "headers", None), max_backoff)
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
            last_err = exc
        except Exception as exc:
            last_err = exc

        if attempt < max_attempts - 1:
            if retry_after is not None:
                delay = retry_after + random.uniform(0.05, 0.35)
            else:
                delay = min(max_backoff, (base_backoff * (2 ** attempt)) + random.uniform(0.1, 0.75))
            sleeper(delay)

    raise RuntimeError(f"LLM proxy call failed after {max_attempts} attempts: {last_err}")


def _run_self_tests() -> None:
    """Built-in unit tests for all exported runtime parity helpers."""
    import io

    class _FakeResp:
        def __init__(self, body: str) -> None:
            self._data = body.encode("utf-8")

        def read(self) -> bytes:
            return self._data

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: Any) -> bool:
            return False

    # 1. resolve_proxy_endpoint_and_key precedence & /v1 normalization
    c_url, m_url, key = resolve_proxy_endpoint_and_key(
        {
            "FASTAPI_PROXY_URL": "https://fallback.example.com/v1/v1/chat/completions",
            "GATEWAY_API_KEY": "gw-key-1,gw-key-2",
        }
    )
    assert c_url == "https://fallback.example.com/v1/chat/completions", c_url
    assert m_url == "https://fallback.example.com/v1/models", m_url
    assert key == "gw-key-1", key

    c_url2, m_url2, key2 = resolve_proxy_endpoint_and_key(
        {
            "LLM_PROXY_URL": "https://primary.example.com/",
            "STATELESS_LLM_PROXY_URL": "https://secondary.example.com/v1",
            "STATELESS_PROXY_KEY": "stateless-key",
        }
    )
    assert c_url2 == "https://primary.example.com/v1/chat/completions", c_url2
    assert m_url2 == "https://primary.example.com/v1/models", m_url2
    assert key2 == "stateless-key", key2

    c_url3, m_url3, _ = resolve_proxy_endpoint_and_key(
        {"STATELESS_PROXY_URL": "https://proxy.example.com/v1/models"}
    )
    assert c_url3 == "https://proxy.example.com/v1/chat/completions", c_url3
    assert m_url3 == "https://proxy.example.com/v1/models", m_url3
    assert "/v1/v1" not in c_url3 and "/v1/v1" not in m_url3

    # 2. discover_live_proxy_models TTL cache
    clear_models_cache()
    fetch_calls = {"count": 0}

    def _fake_models_open(req: urllib.request.Request, timeout: float = 15.0) -> _FakeResp:
        fetch_calls["count"] += 1
        assert req.get_header("Authorization") == "Bearer test-key"
        return _FakeResp(
            json.dumps(
                {
                    "object": "list",
                    "data": [
                        {"id": "claude-opus-5-5"},
                        {"id": "claude-sonnet-5-5"},
                        {"id": "gpt-6-astra"},
                        {"id": "gemini-4-argon"},
                        {"id": "qwen4-max"},
                        {"id": "qwen3.8-max"},
                        {"id": "glm-5.4"},
                        {"id": "deepseek-v4-pro"},
                    ],
                }
            )
        )

    models_1 = discover_live_proxy_models(
        "https://proxy.example.com/v1/models", "test-key", _urlopen=_fake_models_open
    )
    models_2 = discover_live_proxy_models(
        "https://proxy.example.com/v1/models", "test-key", _urlopen=_fake_models_open
    )
    assert models_1 == models_2 and len(models_1) == 8
    assert fetch_calls["count"] == 1, f"Expected 1 cached fetch, got {fetch_calls['count']}"

    # 3. filter_live_candidates_for_slot vendor remapping
    stale_claude_slot = {
        "slot_id": "claude",
        "vendor": "anthropic",
        "provider": "claude",
        "env_model_key": "COUNCIL_MODEL_CLAUDE",
        "primary_model": "claude-opus-5-6",
        "fallback_models": ["claude-sonnet-5-6", "claude-haiku-5-5"],
    }
    live_claude = filter_live_candidates_for_slot(stale_claude_slot, models_1, env={})
    assert live_claude == ["claude-opus-5-5", "claude-sonnet-5-5"], live_claude

    stale_qwen_slot = {
        "slot_id": "qwen_token_plan",
        "vendor": "alibaba_qwen_token_plan",
        "provider": "qwen_token_plan",
        "env_model_key": "COUNCIL_MODEL_QWEN",
        "primary_model": "qwen3.8-max-token-plan",
        "fallback_models": ["qwen3.8-flash-token-plan"],
    }
    live_qwen = filter_live_candidates_for_slot(stale_qwen_slot, models_1, env={})
    assert live_qwen == ["qwen4-max", "qwen3.8-max"], live_qwen

    chinese_slot = {
        "slot_id": "chinese_llm",
        "vendor": "zhipu_glm",
        "provider": "chinese_llm",
        "env_model_key": "COUNCIL_MODEL_CHINESE",
        "primary_model": "glm-5.3",
        "fallback_models": ["kimi-k2.5"],
    }
    live_cn = filter_live_candidates_for_slot(chinese_slot, models_1, env={})
    assert live_cn == ["glm-5.4", "deepseek-v4-pro"], live_cn

    # Empty catalog falls back cleanly to configured candidates
    offline_claude = filter_live_candidates_for_slot(stale_claude_slot, [], env={})
    assert offline_claude == ["claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"]

    # 4. extract_balanced_json_object with <think>, fences, and {{row.*}} braces inside strings
    tricky_raw = (
        "<think>Considering {bad: json} and {{placeholder}} before answering.</think>\n"
        "Here is the proposal:\n"
        "```json\n"
        '{"instruction": "Use {{row.L1-000.title}} with {braces}", "score": 0.95, "nested": {"ok": true}}\n'
        "```\n"
        "Trailing note {not json}."
    )
    parsed = extract_balanced_json_object(tricky_raw)
    assert parsed["score"] == 0.95, parsed
    assert parsed["instruction"] == "Use {{row.L1-000.title}} with {braces}", parsed
    assert parsed["nested"]["ok"] is True, parsed

    # 5. invoke_proxy_chat_with_retry: unthrottled payload + 429/503 retry + usage/model_used
    seen_payloads: list[dict[str, Any]] = []
    sleeps: list[float] = []
    attempt_state = {"n": 0}

    def _fake_chat_open(req: urllib.request.Request, timeout: float = 120.0) -> _FakeResp:
        attempt_state["n"] += 1
        seen_payloads.append(json.loads(req.data.decode("utf-8")))
        if attempt_state["n"] == 1:
            raise urllib.error.HTTPError(
                req.full_url, 429, "Too Many Requests", {"Retry-After": "1"}, io.BytesIO(b"rate limit")
            )
        if attempt_state["n"] == 2:
            raise urllib.error.HTTPError(
                req.full_url, 503, "Service Unavailable", {}, io.BytesIO(b"upstream busy")
            )
        return _FakeResp(
            json.dumps(
                {
                    "model": "claude-opus-5-5",
                    "choices": [{"message": {"role": "assistant", "content": '{"ok": true}'}}],
                    "usage": {"prompt_tokens": 120, "completion_tokens": 6400, "total_tokens": 6520},
                }
            )
        )

    res = invoke_proxy_chat_with_retry(
        model_id="claude-opus-5-5",
        system_prompt="sys",
        user_prompt="usr",
        max_tokens=4096,
        thinking="medium",
        proxy_url="https://proxy.example.com/v1/v1",
        api_key="secret-k",
        attempts=4,
        _urlopen=_fake_chat_open,
        _sleep=sleeps.append,
    )
    assert res["content"] == '{"ok": true}', res
    assert res["model_used"] == "claude-opus-5-5", res
    assert res["usage"]["completion_tokens"] == 6400, res
    assert isinstance(res["latency_ms"], int) and res["latency_ms"] >= 0, res
    assert len(sleeps) == 2, sleeps
    assert "max_tokens" not in seen_payloads[0], f"Should not cap at 4096: {seen_payloads[0]}"

    print("consensus_runtime_patch self-tests PASSED (5/5)")


if __name__ == "__main__":
    _run_self_tests()
