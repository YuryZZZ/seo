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
_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)
_MIN_UNTHROTTLED_PROXY_TOKENS = 16_384

_PROHIBITED_SFT_EXACT: frozenset[str] = frozenset(
    {
        "v15",
        "v17",
        "v18",
        "v19.6",
        "v19.7",
        "dual_19",
        "av1",
        "av15",
        "av17",
        "av18",
        "avc",
        "council",
    }
)


@dataclass(frozen=True)
class FastAPIModelSpec:
    id: str
    provider: str
    provider_label: str
    context_window: int
    native_max_output: int
    tier: str  # "canonical" | "fast_variant" | "waterfall_v2"
    role: str


# Full external untuned FastAPI frontier model catalog (excludes LegalAI Gemini SFT models).
FASTAPI_MODEL_CATALOG: tuple[FastAPIModelSpec, ...] = (
    # Anthropic (3)
    FastAPIModelSpec("claude-opus-5-5", "anthropic", "Anthropic", 1_000_000, 128_000, "canonical", "Flagship reasoning & authority drafting"),
    FastAPIModelSpec("claude-fable-5-1", "anthropic", "Anthropic", 1_000_000, 128_000, "canonical", "Long-form narrative & editorial precision"),
    FastAPIModelSpec("claude-sonnet-5-5", "anthropic", "Anthropic", 1_000_000, 128_000, "canonical", "Balanced architecture & structured prose"),
    # OpenAI (5)
    FastAPIModelSpec("gpt-6-astra", "openai", "OpenAI", 1_050_000, 128_000, "canonical", "Flagship synthesis & strategic direction"),
    FastAPIModelSpec("gpt-6.1-sol", "openai", "OpenAI", 1_050_000, 128_000, "fast_variant", "Fast frontier flagship variant"),
    FastAPIModelSpec("gpt-5.6-sol", "openai", "OpenAI", 1_050_000, 128_000, "canonical", "High-precision technical & compliance drafting"),
    FastAPIModelSpec("gpt-5.6-terra", "openai", "OpenAI", 1_050_000, 128_000, "canonical", "Impartial audit & quality evaluation"),
    FastAPIModelSpec("gpt-5.6-luna", "openai", "OpenAI", 1_050_000, 128_000, "canonical", "Forensic reconciliation & data verification"),
    # Google Gemini (3)
    FastAPIModelSpec("gemini-4-argon", "gemini", "Google Gemini", 1_048_576, 65_536, "canonical", "Deep technical & structural engineering"),
    FastAPIModelSpec("gemini-3.1-pro", "gemini", "Google Gemini", 1_048_576, 65_536, "canonical", "Regulatory & standards compliance"),
    FastAPIModelSpec("gemini-3.8-flash", "gemini", "Google Gemini", 1_048_576, 65_536, "canonical", "Rapid evidence grounding & extraction"),
    # DeepSeek (2)
    FastAPIModelSpec("deepseek-v4-pro", "deepseek", "DeepSeek", 1_000_000, 384_000, "canonical", "Deep analytical & long-output reasoning"),
    FastAPIModelSpec("deepseek-v4.1-flash", "deepseek", "DeepSeek", 1_000_000, 384_000, "fast_variant", "Fast high-output DeepSeek variant"),
    # Moonshot / Kimi (2)
    FastAPIModelSpec("kimi-k3", "moonshot", "Moonshot (Kimi)", 1_048_576, 1_048_576, "canonical", "Ultra-long context & tactical synthesis"),
    FastAPIModelSpec("kimi-k2.7-code-highspeed", "moonshot", "Moonshot (Kimi)", 262_144, 262_144, "canonical", "High-speed structured verification"),
    # Z.AI / Zhipu GLM (3)
    FastAPIModelSpec("glm-5.4", "zai", "Z.AI (GLM)", 1_048_576, 131_072, "waterfall_v2", "Waterfall v2 primary reasoning/writer GLM"),
    FastAPIModelSpec("glm-5.3", "zai", "Z.AI (GLM)", 1_048_576, 131_072, "canonical", "Editorial register & executive polish"),
    FastAPIModelSpec("glm-5.3-flash", "zai", "Z.AI (GLM)", 1_048_576, 131_072, "fast_variant", "Fast GLM extraction & validation"),
    # Qwen / DashScope (3)
    FastAPIModelSpec("qwen3.8-max-token-plan", "qwen", "Qwen (DashScope)", 1_000_000, 131_072, "waterfall_v2", "Waterfall v2 Qwen max reasoning & writing"),
    FastAPIModelSpec("qwen3.8-flash-token-plan", "qwen", "Qwen (DashScope)", 1_000_000, 131_072, "waterfall_v2", "Waterfall v2 fast JSON/schema extraction"),
    FastAPIModelSpec("qwen3.6-plus-token-plan", "qwen", "Qwen (DashScope)", 1_000_000, 131_072, "waterfall_v2", "Waterfall v2 balanced Qwen fallback"),
)

FASTAPI_MODELS_BY_ID: dict[str, FastAPIModelSpec] = {m.id: m for m in FASTAPI_MODEL_CATALOG}


def is_prohibited_sft_model(model_id: str | None) -> bool:
    """Return True if `model_id` names a LegalAI Gemini SFT checkpoint that must bypass FastAPI/local router."""
    low = str(model_id or "").strip().lower()
    if not low:
        return False
    if low in _PROHIBITED_SFT_EXACT:
        return True
    if low.startswith("legalai-") or low.startswith("legalai_"):
        return True
    return False


def resolve_provider_for_model(model_id: str | None) -> str | None:
    """Infer the owning direct provider ID for a canonical FastAPI or vendor model ID."""
    raw = str(model_id or "").strip()
    if not raw:
        return None
    spec = FASTAPI_MODELS_BY_ID.get(raw)
    if spec is not None:
        return spec.provider
    low = raw.lower()
    if low.startswith("claude-"):
        return "anthropic"
    if low.startswith(("gpt-", "o3", "o4")):
        return "openai"
    if low.startswith(("gemini-", "google/gemini-")):
        return "gemini"
    if low.startswith("deepseek-"):
        return "deepseek"
    if low.startswith(("kimi-", "moonshot-")):
        return "moonshot"
    if low.startswith("glm-"):
        return "zai"
    if low.startswith("qwen"):
        return "qwen"
    if "/" in raw:
        return "openrouter"
    return None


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
        default_model="gpt-6-astra",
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
        default_model="deepseek/deepseek-v4-pro",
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
        default_model="gpt-6-astra",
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
        default_model="claude-opus-5-5",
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
        default_model="deepseek-v4-pro",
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
        default_model="gemini-4-argon",
        wire_format="openai",
        requires_api_key=True,
        base_url_env="GEMINI_BASE_URL",
        model_env="GEMINI_MODEL",
    ),
    ProviderSpec(
        id="moonshot",
        name="Moonshot (Kimi)",
        env_var="MOONSHOT_API_KEY",
        default_base_url="https://api.moonshot.ai/v1",
        default_model="kimi-k3",
        wire_format="openai",
        requires_api_key=True,
        base_url_env="MOONSHOT_BASE_URL",
        model_env="MOONSHOT_MODEL",
        alias_env_vars=("KIMI_API_KEY",),
    ),
    ProviderSpec(
        id="zai",
        name="Z.AI (GLM)",
        env_var="ZAI_API_KEY",
        default_base_url="https://api.z.ai/api/paas/v4",
        default_model="glm-5.3",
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
        default_model="qwen3.8-max-token-plan",
        wire_format="openai",
        requires_api_key=True,
        base_url_env="QWEN_BASE_URL",
        model_env="QWEN_MODEL",
        alias_env_vars=("DASHSCOPE_API_KEY", "QWEN_TOKEN_PLAN_API_KEY"),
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

        catalog = self.get_model_catalog()
        return {
            "status": "ok",
            "read_only": True,
            "configured_count": configured_count,
            "healthy_count": healthy_count,
            "total_providers": len(providers_out),
            "active_provider": active_provider,
            "failure_threshold": self.failure_threshold,
            "cooldown_seconds": self.cooldown_seconds,
            "fastapi_models_total": catalog["total_models"],
            "fastapi_models_ready": catalog["ready_models"],
            "providers": providers_out,
        }

    def get_model_catalog(self) -> dict[str, Any]:
        """Return the full external FastAPI frontier model catalog with live route availability (zero secrets)."""
        with self._lock:
            proxy_spec = PROVIDER_SPECS_BY_ID["stateless_llm_proxy"]
            proxy_ready = self._is_configured(proxy_spec) and self._circuit_state_unlocked("stateless_llm_proxy")["circuit_state"] == "closed"
            provider_ready_map: dict[str, bool] = {}
            for spec in PROVIDER_SPECS:
                provider_ready_map[spec.id] = (
                    self._is_configured(spec)
                    and self._circuit_state_unlocked(spec.id)["circuit_state"] == "closed"
                )

        models_out: list[dict[str, Any]] = []
        ready_count = 0
        for m in FASTAPI_MODEL_CATALOG:
            direct_ready = provider_ready_map.get(m.provider, False)
            if proxy_ready:
                route_via = "stateless_llm_proxy"
                available = True
            elif direct_ready:
                route_via = m.provider
                available = True
            else:
                route_via = None
                available = False
            if available:
                ready_count += 1
            models_out.append(
                {
                    "id": m.id,
                    "provider": m.provider,
                    "provider_label": m.provider_label,
                    "context_window": m.context_window,
                    "native_max_output": m.native_max_output,
                    "tier": m.tier,
                    "role": m.role,
                    "available": available,
                    "route_via": route_via,
                }
            )

        return {
            "status": "ok",
            "read_only": True,
            "catalog_name": "fastapi_frontier_full",
            "sft_models_excluded": True,
            "proxy_ready": proxy_ready,
            "total_models": len(models_out),
            "ready_models": ready_count,
            "models": models_out,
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
        max_tokens: int | None,
    ) -> tuple[str, dict[str, str], dict[str, Any]]:
        base_url = self._resolve_base_url(spec)
        if not base_url:
            raise ValueError(f"Provider {spec.id!r} has no configured base_url")
        chosen_model = str(model or self._resolve_model(spec)).strip()
        if is_prohibited_sft_model(chosen_model):
            raise ValueError(
                f"Model {chosen_model!r} is a LegalAI Gemini SFT model and must NOT be routed through FastAPI/local_llm_router."
            )
        api_key = self._resolve_api_key(spec)

        temp_val = float(temperature)
        if not math.isfinite(temp_val):
            raise ValueError(f"temperature must be finite, got {temperature!r}")

        # Provider wire quirks (Kimi/Moonshot requires temperature=1.0 on reasoning models).
        if spec.id == "moonshot" or chosen_model.lower().startswith("kimi-"):
            temp_val = 1.0

        # Direct provider wire-ID normalization (preserve canonical alias when routing via stateless_llm_proxy).
        wire_model = chosen_model
        if spec.id == "qwen" and wire_model.lower().endswith("-token-plan"):
            wire_model = wire_model[:-11]
        elif spec.id == "deepseek" and wire_model.lower() == "deepseek-v4.1-flash":
            wire_model = "deepseek-flash"
        elif spec.id == "deepseek" and wire_model.lower() in (
            "deepseek-v4-pro",
            "deepseek-v4.1-flash",
            "deepseek-v4-flash",
        ):
            wire_model = "deepseek-chat"

        model_meta = FASTAPI_MODELS_BY_ID.get(chosen_model)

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
            ant_max = int(max_tokens) if max_tokens is not None and int(max_tokens) > 0 else (
                model_meta.native_max_output if model_meta else 16_384
            )
            payload: dict[str, Any] = {
                "model": wire_model,
                "max_tokens": ant_max,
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
            "model": wire_model,
            "messages": messages,
            "temperature": temp_val,
        }
        # Zero artificial token throttling: omit low/unset max_tokens on stateless_llm_proxy
        # (and when unset on direct OpenAI-compatible endpoints) so native ceiling applies.
        if max_tokens is not None and int(max_tokens) > 0:
            if not (spec.id == "stateless_llm_proxy" and int(max_tokens) < _MIN_UNTHROTTLED_PROXY_TOKENS):
                payload["max_tokens"] = int(max_tokens)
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
        raw_text = ""
        if spec.wire_format == "anthropic":
            blocks = response_data.get("content") or []
            if isinstance(blocks, list):
                texts = [str(b.get("text") or "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
                raw_text = "\n".join(t for t in texts if t).strip()
        if not raw_text:
            choices = response_data.get("choices") or []
            if isinstance(choices, list) and choices:
                first = choices[0] if isinstance(choices[0], dict) else {}
                msg = first.get("message") if isinstance(first.get("message"), dict) else {}
                if isinstance(msg.get("content"), str):
                    raw_text = msg["content"]
                elif isinstance(first.get("text"), str):
                    raw_text = first["text"]
        if not raw_text and isinstance(response_data.get("content"), str):
            raw_text = response_data["content"]
        if raw_text and "<think>" in raw_text:
            stripped = _THINK_BLOCK_RE.sub("", raw_text).strip()
            if stripped:
                return stripped
        return raw_text

    def select_candidates(
        self,
        *,
        preferred_provider: str | None = None,
        model: str | None = None,
    ) -> list[ProviderSpec]:
        ordered: list[ProviderSpec] = []
        seen: set[str] = set()
        inferred_provider = resolve_provider_for_model(model) if model else None
        # When a specific FastAPI frontier model is requested:
        # 1) Prefer explicit `preferred_provider` if given.
        # 2) Else prefer `stateless_llm_proxy` if configured/healthy, then the model's owning direct provider.
        priority_hints: list[str] = []
        if preferred_provider and preferred_provider in PROVIDER_SPECS_BY_ID:
            priority_hints.append(preferred_provider)
        elif inferred_provider:
            priority_hints.append("stateless_llm_proxy")
            if inferred_provider in PROVIDER_SPECS_BY_ID:
                priority_hints.append(inferred_provider)

        for pid in priority_hints:
            if pid in seen:
                continue
            spec = PROVIDER_SPECS_BY_ID[pid]
            if (self._is_configured(spec) or (pid == "ollama" and preferred_provider == "ollama")) and not self.is_circuit_open(spec.id):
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
        max_tokens: int | None = None,
        timeout: float = 120.0,
        transport: Callable[[ProviderSpec, str, dict[str, str], dict[str, Any], float], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Execute a chat completion with automatic failover across configured, healthy providers.
        Never exposes API keys/tokens in returned payloads or exceptions.
        """
        if model and is_prohibited_sft_model(model):
            raise ValueError(
                f"Model {model!r} is a LegalAI Gemini SFT model and must NOT be routed through FastAPI/local_llm_router."
            )
        candidates = self.select_candidates(preferred_provider=provider, model=model)
        if not candidates:
            raise AllProvidersFailedError(
                "No configured and healthy local LLM providers available.",
                attempts=[],
            )

        call_fn = transport or self._default_transport
        secrets = self._collect_all_secrets()
        attempts: list[dict[str, Any]] = []
        inferred_owner = resolve_provider_for_model(model) if model else None

        for spec in candidates:
            if model and (
                (provider and spec.id == provider)
                or spec.id == "stateless_llm_proxy"
                or (inferred_owner and spec.id == inferred_owner)
            ):
                chosen_model = model
            else:
                chosen_model = None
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
