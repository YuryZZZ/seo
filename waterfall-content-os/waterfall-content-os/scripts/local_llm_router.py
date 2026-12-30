#!/usr/bin/env python3
"""
Multi-Provider Local LLM Router for Enterprise Waterfall v2 (`local_llm_router.py`).

Zero external dependencies and zero GCP/Vertex requirement.
Supports:
  - `STATELESS_LLM_PROXY_URL` (OpenAI-compatible proxy)
  - `OPENROUTER_API_KEY`
  - `OPENAI_API_KEY`
  - `ANTHROPIC_API_KEY`
  - `DEEPSEEK_API_KEY`
  - `GEMINI_API_KEY`
  - `ZAI_API_KEY`
  - `QWEN_API_KEY` (alias: `DASHSCOPE_API_KEY`)
  - Local Ollama (`http://127.0.0.1:11434/v1` / `OLLAMA_BASE_URL`)

Provides:
  - Thread-safe per-provider circuit breaker with TTL cooldown & auto-recovery
  - Automatic failover across configured, healthy providers
  - Strict secret redaction (API keys/tokens are never logged or returned)
  - Read-only `get_provider_status()` summary for `GET /v2/local-providers`
"""

from __future__ import annotations

import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Mapping

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(Bearer\s+)[^\s\"',;]+", re.IGNORECASE),
    re.compile(r"((?:x-api-key|authorization|api[_-]?key)\s*[:=]\s*)[^\s\"',;]+", re.IGNORECASE),
    re.compile(r"\bsk-(?:or-v1-|ant-|proj-)?[A-Za-z0-9_\-]{12,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}\b"),
)

_DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434/v1"


@dataclass(frozen=True)
class ProviderSpec:
    id: str
    name: str
    env_var: str
    default_base_url: str
    default_model: str
    wire_format: str = "openai"  # "openai" | "anthropic"
    requires_api_key: bool = True
    is_local: bool = False
    base_url_env: str = ""
    model_env: str = ""
    alias_env_vars: tuple[str, ...] = ()


PROVIDER_SPECS: tuple[ProviderSpec, ...] = (
    ProviderSpec(
        id="stateless_llm_proxy",
        name="Stateless LLM Proxy",
        env_var="STATELESS_LLM_PROXY_URL",
        default_base_url="",
        default_model="deepseek-chat",
        wire_format="openai",
        requires_api_key=False,
        is_local=False,
        base_url_env="STATELESS_LLM_PROXY_URL",
        model_env="STATELESS_LLM_PROXY_MODEL",
        alias_env_vars=("STATELESS_LLM_PROXY_API_KEY", "LLM_PROXY_API_KEY"),
    ),
    ProviderSpec(
        id="openrouter",
        name="OpenRouter",
        env_var="OPENROUTER_API_KEY",
        default_base_url="https://openrouter.ai/api/v1",
        default_model="deepseek/deepseek-chat",
        wire_format="openai",
        requires_api_key=True,
        base_url_env="OPENROUTER_BASE_URL",
        model_env="OPENROUTER_MODEL",
    ),
    ProviderSpec(
        id="openai",
        name="OpenAI",
        env_var="OPENAI_API_KEY",
        default_base_url="https://api.openai.com/v1",
        default_model="gpt-4o-mini",
        wire_format="openai",
        requires_api_key=True,
        base_url_env="OPENAI_BASE_URL",
        model_env="OPENAI_MODEL",
    ),
    ProviderSpec(
        id="anthropic",
        name="Anthropic",
        env_var="ANTHROPIC_API_KEY",
        default_base_url="https://api.anthropic.com/v1",
        default_model="claude-3-5-sonnet-latest",
        wire_format="anthropic",
        requires_api_key=True,
        base_url_env="ANTHROPIC_BASE_URL",
        model_env="ANTHROPIC_MODEL",
    ),
    ProviderSpec(
        id="deepseek",
        name="DeepSeek",
        env_var="DEEPSEEK_API_KEY",
        default_base_url="https://api.deepseek.com/v1",
        default_model="deepseek-chat",
        wire_format="openai",
        requires_api_key=True,
        base_url_env="DEEPSEEK_BASE_URL",
        model_env="DEEPSEEK_MODEL",
    ),
    ProviderSpec(
        id="gemini",
        name="Google Gemini",
        env_var="GEMINI_API_KEY",
        default_base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        default_model="gemini-2.5-flash",
        wire_format="openai",
        requires_api_key=True,
        base_url_env="GEMINI_BASE_URL",
        model_env="GEMINI_MODEL",
    ),
    ProviderSpec(
        id="zai",
        name="Z.AI (GLM)",
        env_var="ZAI_API_KEY",
        default_base_url="https://api.z.ai/api/paas/v4",
        default_model="glm-4.5",
        wire_format="openai",
        requires_api_key=True,
        base_url_env="ZAI_BASE_URL",
        model_env="ZAI_MODEL",
    ),
    ProviderSpec(
        id="qwen",
        name="Qwen (DashScope)",
        env_var="QWEN_API_KEY",
        default_base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        default_model="qwen-plus",
        wire_format="openai",
        requires_api_key=True,
        base_url_env="QWEN_BASE_URL",
        model_env="QWEN_MODEL",
        alias_env_vars=("DASHSCOPE_API_KEY",),
    ),
    ProviderSpec(
        id="ollama",
        name="Local Ollama",
        env_var="OLLAMA_BASE_URL",
        default_base_url=_DEFAULT_OLLAMA_BASE_URL,
        default_model="llama3.2",
        wire_format="openai",
        requires_api_key=False,
        is_local=True,
        base_url_env="OLLAMA_BASE_URL",
        model_env="OLLAMA_MODEL",
    ),
)

PROVIDER_SPECS_BY_ID: dict[str, ProviderSpec] = {spec.id: spec for spec in PROVIDER_SPECS}


class AllProvidersFailedError(RuntimeError):
    """Raised when no configured/healthy local LLM provider succeeds."""

    def __init__(self, message: str, attempts: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.attempts: list[dict[str, Any]] = list(attempts or [])


def redact_secrets(text: str, extra_secrets: tuple[str, ...] | list[str] = ()) -> str:
    """Redact API keys, bearer tokens, and any supplied secret values from `text`."""
    out = str(text or "")
    for secret in extra_secrets:
        s = str(secret or "").strip()
        if len(s) >= 6:
            out = out.replace(s, "[REDACTED]")
    for pat in _SECRET_PATTERNS:
        if pat.groups >= 1:
            out = pat.sub(r"\1[REDACTED]", out)
        else:
            out = pat.sub("[REDACTED]", out)
    return out


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {token!r}")


def _sanitize_url_for_display(url: str) -> str:
    """Strip any embedded userinfo, control chars, or query params from a URL before returning in status."""
    raw = "".join(ch for ch in str(url or "") if ord(ch) >= 32 and ord(ch) != 127).strip()
    if not raw:
        return ""
    if "?" in raw:
        raw = raw.split("?", 1)[0]
    if "://" in raw:
        scheme, rest = raw.split("://", 1)
        if "@" in rest.split("/", 1)[0]:
            host_part = rest.split("/", 1)[0].split("@", 1)[-1]
            tail = "/" + rest.split("/", 1)[1] if "/" in rest else ""
            raw = f"{scheme}://{host_part}{tail}"
    return raw.rstrip("/")


class LocalLLMRouter:
    """
    Thread-safe multi-provider local LLM router with automatic failover,
    per-provider circuit breaker, and strict secret redaction.
    """

    def __init__(
        self,
        *,
        env: Mapping[str, str] | None = None,
        failure_threshold: int = 2,
        cooldown_seconds: float = 300.0,
        clock_fn: Callable[[], float] | None = None,
        priority_order: list[str] | tuple[str, ...] | None = None,
    ) -> None:
        self._env_override: Mapping[str, str] | None = env
        self.failure_threshold: int = max(1, int(failure_threshold))
        cooldown_val = float(cooldown_seconds)
        if not math.isfinite(cooldown_val):
            raise ValueError(f"cooldown_seconds must be a finite number, got {cooldown_seconds!r}")
        self.cooldown_seconds: float = max(1.0, cooldown_val)
        self._clock: Callable[[], float] = clock_fn or time.monotonic
        self._priority_order: tuple[str, ...] = tuple(
            pid for pid in (priority_order or [s.id for s in PROVIDER_SPECS]) if pid in PROVIDER_SPECS_BY_ID
        )
        self._lock = threading.RLock()
        self._circuits: dict[str, dict[str, Any]] = {}

    def _env(self) -> Mapping[str, str]:
        return self._env_override if self._env_override is not None else os.environ

    def _get_env(self, key: str) -> str:
        if not key:
            return ""
        return str(self._env().get(key) or "").strip()

    def _resolve_api_key(self, spec: ProviderSpec) -> str:
        if spec.id == "stateless_llm_proxy":
            for alias in spec.alias_env_vars:
                val = self._get_env(alias)
                if val:
                    return val
            return ""
        if not spec.requires_api_key:
            return ""
        val = self._get_env(spec.env_var)
        if val:
            return val
        for alias in spec.alias_env_vars:
            val = self._get_env(alias)
            if val:
                return val
        return ""

    def _resolve_base_url(self, spec: ProviderSpec) -> str:
        override = self._get_env(spec.base_url_env) if spec.base_url_env else ""
        if override:
            return override.rstrip("/")
        return spec.default_base_url.rstrip("/")

    def _resolve_model(self, spec: ProviderSpec) -> str:
        override = self._get_env(spec.model_env) if spec.model_env else ""
        return override or spec.default_model

    def _is_configured(self, spec: ProviderSpec) -> bool:
        if spec.id == "stateless_llm_proxy":
            return bool(self._resolve_base_url(spec))
        if spec.id == "ollama":
            enabled_flag = self._get_env("OLLAMA_ENABLED").lower() in ("1", "true", "yes")
            return bool(self._get_env("OLLAMA_BASE_URL") or self._get_env("OLLAMA_MODEL") or enabled_flag)
        return bool(self._resolve_api_key(spec))

    def _collect_all_secrets(self) -> list[str]:
        secrets: list[str] = []
        for spec in PROVIDER_SPECS:
            k = self._resolve_api_key(spec)
            if k:
                secrets.append(k)
        return secrets

    # ------------------------------------------------------------------
    # Circuit breaker state management
    # ------------------------------------------------------------------
    def _circuit_state_unlocked(self, provider_id: str) -> dict[str, Any]:
        now = float(self._clock())
        rec = self._circuits.get(provider_id)
        if not rec:
            return {
                "circuit_state": "closed",
                "failure_count": 0,
                "cooldown_remaining_seconds": 0.0,
                "last_error": None,
            }
        open_until = float(rec.get("open_until") or 0.0)
        if open_until > now:
            return {
                "circuit_state": "open",
                "failure_count": int(rec.get("failure_count") or 0),
                "cooldown_remaining_seconds": round(open_until - now, 2),
                "last_error": rec.get("last_error"),
            }
        # Cooldown elapsed -> auto-close
        if open_until > 0.0:
            rec["open_until"] = 0.0
            rec["failure_count"] = 0
        return {
            "circuit_state": "closed",
            "failure_count": int(rec.get("failure_count") or 0),
            "cooldown_remaining_seconds": 0.0,
            "last_error": rec.get("last_error"),
        }

    def is_circuit_open(self, provider_id: str) -> bool:
        with self._lock:
            return self._circuit_state_unlocked(provider_id)["circuit_state"] == "open"

    def record_success(self, provider_id: str) -> None:
        with self._lock:
            self._circuits[provider_id] = {
                "failure_count": 0,
                "open_until": 0.0,
                "last_error": None,
            }

    def record_failure(
        self,
        provider_id: str,
        reason: str,
        *,
        trip_immediately: bool = False,
    ) -> dict[str, Any]:
        safe_reason = redact_secrets(reason, self._collect_all_secrets())
        with self._lock:
            rec = self._circuits.setdefault(
                provider_id,
                {"failure_count": 0, "open_until": 0.0, "last_error": None},
            )
            rec["failure_count"] = int(rec.get("failure_count") or 0) + 1
            rec["last_error"] = safe_reason
            if trip_immediately or rec["failure_count"] >= self.failure_threshold:
                rec["open_until"] = float(self._clock()) + self.cooldown_seconds
            return self._circuit_state_unlocked(provider_id)

    def reset_circuit(self, provider_id: str | None = None) -> None:
        with self._lock:
            if provider_id is None:
                self._circuits.clear()
            else:
                self._circuits.pop(provider_id, None)

    # ------------------------------------------------------------------
    # Read-only provider status for `GET /v2/local-providers`
    # ------------------------------------------------------------------
    def get_provider_status(self) -> dict[str, Any]:
        """Return read-only provider availability and circuit status with ZERO secrets."""
        providers_out: list[dict[str, Any]] = []
        active_provider: str | None = None
        configured_count = 0
        healthy_count = 0

        with self._lock:
            for pid in self._priority_order:
                spec = PROVIDER_SPECS_BY_ID[pid]
                configured = self._is_configured(spec)
                cstate = self._circuit_state_unlocked(pid)
                available = configured and cstate["circuit_state"] == "closed"
                if configured:
                    configured_count += 1
                if available:
                    healthy_count += 1
                    if active_provider is None:
                        active_provider = pid
                providers_out.append(
                    {
                        "id": spec.id,
                        "name": spec.name,
                        "env_var": spec.env_var,
                        "configured": configured,
                        "available": available,
                        "requires_api_key": spec.requires_api_key,
                        "is_local": spec.is_local,
                        "wire_format": spec.wire_format,
                        "base_url": _sanitize_url_for_display(self._resolve_base_url(spec)),
                        "default_model": self._resolve_model(spec),
                        "circuit_state": cstate["circuit_state"],
                        "failure_count": cstate["failure_count"],
                        "cooldown_remaining_seconds": cstate["cooldown_remaining_seconds"],
                        "last_error": cstate["last_error"],
                    }
                )

        return {
            "status": "ok",
            "read_only": True,
            "configured_count": configured_count,
            "healthy_count": healthy_count,
            "total_providers": len(providers_out),
            "active_provider": active_provider,
            "failure_threshold": self.failure_threshold,
            "cooldown_seconds": self.cooldown_seconds,
            "providers": providers_out,
        }

    # ------------------------------------------------------------------
    # Request building & multi-provider failover execution
    # ------------------------------------------------------------------
    def _build_request(
        self,
        spec: ProviderSpec,
        messages: list[dict[str, str]],
        *,
        model: str | None,
        temperature: float,
        max_tokens: int,
    ) -> tuple[str, dict[str, str], dict[str, Any]]:
        base_url = self._resolve_base_url(spec)
        if not base_url:
            raise ValueError(f"Provider {spec.id!r} has no configured base_url")
        chosen_model = str(model or self._resolve_model(spec)).strip()
        api_key = self._resolve_api_key(spec)

        temp_val = float(temperature)
        if not math.isfinite(temp_val):
            raise ValueError(f"temperature must be finite, got {temperature!r}")
        if spec.wire_format == "anthropic":
            url = f"{base_url}/messages"
            headers = {
                "Content-Type": "application/json",
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
            }
            system_parts = [m["content"] for m in messages if m.get("role") == "system" and m.get("content")]
            non_system = [
                {"role": m.get("role", "user"), "content": m.get("content", "")}
                for m in messages
                if m.get("role") != "system"
            ]
            payload: dict[str, Any] = {
                "model": chosen_model,
                "max_tokens": int(max_tokens),
                "temperature": temp_val,
                "messages": non_system or [{"role": "user", "content": ""}],
            }
            if system_parts:
                payload["system"] = "\n\n".join(system_parts)
            return url, headers, payload

        url = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        payload = {
            "model": chosen_model,
            "messages": messages,
            "temperature": temp_val,
            "max_tokens": int(max_tokens),
        }
        return url, headers, payload

    @staticmethod
    def _default_transport(
        _spec: ProviderSpec,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        timeout: float,
    ) -> dict[str, Any]:
        raw = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        req = urllib.request.Request(url, data=raw, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            body = resp.read().decode("utf-8")
            parsed = json.loads(body, parse_constant=_reject_non_finite_constant)
            if not isinstance(parsed, dict):
                raise ValueError(f"Provider returned non-object JSON payload: {type(parsed).__name__}")
            return parsed

    @staticmethod
    def _extract_content(spec: ProviderSpec, response_data: dict[str, Any]) -> str:
        if not isinstance(response_data, dict):
            return ""
        if spec.wire_format == "anthropic":
            blocks = response_data.get("content") or []
            if isinstance(blocks, list):
                texts = [str(b.get("text") or "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
                return "\n".join(t for t in texts if t).strip()
        choices = response_data.get("choices") or []
        if isinstance(choices, list) and choices:
            first = choices[0] if isinstance(choices[0], dict) else {}
            msg = first.get("message") if isinstance(first.get("message"), dict) else {}
            if isinstance(msg.get("content"), str):
                return msg["content"]
            if isinstance(first.get("text"), str):
                return first["text"]
        if isinstance(response_data.get("content"), str):
            return response_data["content"]
        return ""

    def select_candidates(self, *, preferred_provider: str | None = None) -> list[ProviderSpec]:
        ordered: list[ProviderSpec] = []
        seen: set[str] = set()
        if preferred_provider and preferred_provider in PROVIDER_SPECS_BY_ID:
            spec = PROVIDER_SPECS_BY_ID[preferred_provider]
            # Allow explicit ollama even if env var isn't set (uses default 127.0.0.1:11434/v1)
            if (self._is_configured(spec) or spec.id == "ollama") and not self.is_circuit_open(spec.id):
                ordered.append(spec)
                seen.add(spec.id)
        for pid in self._priority_order:
            if pid in seen:
                continue
            spec = PROVIDER_SPECS_BY_ID[pid]
            if self._is_configured(spec) and not self.is_circuit_open(pid):
                ordered.append(spec)
                seen.add(pid)
        return ordered

    def complete(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        provider: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        timeout: float = 30.0,
        transport: Callable[[ProviderSpec, str, dict[str, str], dict[str, Any], float], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Execute a chat completion with automatic failover across configured, healthy providers.
        Never exposes API keys/tokens in returned payloads or exceptions.
        """
        candidates = self.select_candidates(preferred_provider=provider)
        if not candidates:
            raise AllProvidersFailedError(
                "No configured and healthy local LLM providers available.",
                attempts=[],
            )

        call_fn = transport or self._default_transport
        secrets = self._collect_all_secrets()
        attempts: list[dict[str, Any]] = []

        for spec in candidates:
            chosen_model = model if (provider and spec.id == provider and model) else None
            try:
                url, headers, payload = self._build_request(
                    spec,
                    messages,
                    model=chosen_model,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                resp_data = call_fn(spec, url, headers, payload, float(timeout))
                content = self._extract_content(spec, resp_data)
                self.record_success(spec.id)
                attempts.append({"provider": spec.id, "model": payload["model"], "status": "ok"})
                return {
                    "status": "ok",
                    "provider": spec.id,
                    "model": payload["model"],
                    "content": content,
                    "usage": resp_data.get("usage") if isinstance(resp_data, dict) else None,
                    "attempts": attempts,
                }
            except urllib.error.HTTPError as exc:
                safe_err = redact_secrets(f"HTTP {exc.code}: {exc.reason}", secrets)
                trip_now = exc.code in (401, 402, 403, 429)
                self.record_failure(spec.id, safe_err, trip_immediately=trip_now)
                attempts.append(
                    {
                        "provider": spec.id,
                        "status": "error",
                        "http_status": exc.code,
                        "error": safe_err,
                    }
                )
            except Exception as exc:
                safe_err = redact_secrets(f"{type(exc).__name__}: {exc}", secrets)
                trip_now = any(tok in safe_err.lower() for tok in ("402", "429", "quota", "insufficient"))
                self.record_failure(spec.id, safe_err, trip_immediately=trip_now)
                attempts.append(
                    {
                        "provider": spec.id,
                        "status": "error",
                        "error": safe_err,
                    }
                )

        raise AllProvidersFailedError(
            redact_secrets(
                f"All {len(attempts)} local LLM provider attempts failed.",
                secrets,
            ),
            attempts=attempts,
        )
