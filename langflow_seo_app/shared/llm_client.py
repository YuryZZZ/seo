"""Direct approved-model LLM caller with JSON repair escalation and optional Langfuse logging."""
from __future__ import annotations

import base64
import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any

UNAPPROVED_MODELS: frozenset[str] = frozenset(
    {
        "gemini-3.1-pro-preview",
        "gemini-3-flash-preview",
        "gemini-2.5-flash",
        "claude-haiku-5-5",
    }
)
HIGH_OUTPUT_ESCALATION_MODELS: tuple[str, ...] = ("claude-sonnet-5-6", "deepseek-reasoner", "claude-opus-5-6")
DEEPSEEK_API_URL = "https://api.deepseek.com/chat/completions"
ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"


def assert_model_approved(model_id: str) -> str:
    """Hard-reject any unapproved or LegalAI SFT model identifier."""
    m = str(model_id or "").strip()
    ml = m.lower()
    if not m:
        raise ValueError("Model identifier cannot be empty.")
    if m in UNAPPROVED_MODELS or ml in UNAPPROVED_MODELS or "legalai" in ml or "sft" in ml:
        raise ValueError(f"Unapproved model rejected by policy: {m!r}")
    return m


def _extract_json_block(text: str) -> Any:
    raw = str(text or "").strip()
    if not raw:
        raise ValueError("Empty LLM response")
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", raw)
        if not m:
            raise
        return json.loads(m.group(1))


def _call_deepseek(model_id: str, system: str, prompt: str, *, json_mode: bool, timeout_s: int) -> str:
    api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("DEEPSEEK_API_KEY is not set.")
    sys_msg = system
    if json_mode and "json" not in f"{system}\n{prompt}".lower():
        sys_msg = f"{system}\n\nReturn valid JSON only."
    payload: dict[str, Any] = {
        "model": model_id,
        "messages": [
            {"role": "system", "content": sys_msg},
            {"role": "user", "content": prompt},
        ],
    }
    if json_mode and model_id != "deepseek-reasoner":
        payload["response_format"] = {"type": "json_object"}
    req = urllib.request.Request(
        DEEPSEEK_API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return str(data["choices"][0]["message"]["content"] or "")


def _call_anthropic(model_id: str, system: str, prompt: str, *, timeout_s: int) -> str:
    api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY is not set.")
    payload: dict[str, Any] = {
        "model": model_id,
        "max_tokens": 32768,
        "system": system,
        "messages": [{"role": "user", "content": prompt}],
    }
    req = urllib.request.Request(
        ANTHROPIC_API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    blocks = data.get("content") or []
    return "".join(str(b.get("text") or "") for b in blocks if isinstance(b, dict))


def _call_proxy(model_id: str, system: str, prompt: str, *, json_mode: bool, timeout_s: int) -> str:
    proxy_url = os.getenv("STATELESS_LLM_PROXY_URL", "").strip().rstrip("/")
    proxy_key = os.getenv("STATELESS_LLM_PROXY_API_KEY", "").strip()
    if not proxy_url:
        raise RuntimeError("STATELESS_LLM_PROXY_URL is not configured.")
    endpoint = f"{proxy_url}/v1/chat/completions" if not proxy_url.endswith("/chat/completions") else proxy_url
    sys_msg = system
    if json_mode and "json" not in f"{system}\n{prompt}".lower():
        sys_msg = f"{system}\n\nReturn valid JSON only."
    payload: dict[str, Any] = {
        "model": model_id,
        "messages": [
            {"role": "system", "content": sys_msg},
            {"role": "user", "content": prompt},
        ],
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    headers = {"Content-Type": "application/json"}
    if proxy_key:
        headers["Authorization"] = f"Bearer {proxy_key}"
    req = urllib.request.Request(endpoint, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return str(data["choices"][0]["message"]["content"] or "")


def _available_model(preferred: str) -> str:
    pref = assert_model_approved(preferred)
    if pref.startswith("deepseek") and os.getenv("DEEPSEEK_API_KEY"):
        return pref
    if pref.startswith("claude") and os.getenv("ANTHROPIC_API_KEY"):
        return pref
    if os.getenv("STATELESS_LLM_PROXY_URL"):
        return pref
    if os.getenv("DEEPSEEK_API_KEY"):
        return "deepseek-chat"
    if os.getenv("ANTHROPIC_API_KEY"):
        return "claude-sonnet-5-6"
    return pref


def _log_langfuse_event(trace_name: str, model_id: str, latency_ms: float, status: str) -> None:
    host = (os.getenv("LANGFUSE_HOST") or os.getenv("SEO_LANGFUSE_HOST") or "").strip().rstrip("/")
    pk = (os.getenv("LANGFUSE_PUBLIC_KEY") or os.getenv("SEO_LANGFUSE_PUBLIC_KEY") or "").strip()
    sk = (os.getenv("LANGFUSE_SECRET_KEY") or os.getenv("SEO_LANGFUSE_SECRET_KEY") or "").strip()
    if not (host and pk and sk):
        return
    try:
        auth = base64.b64encode(f"{pk}:{sk}".encode("utf-8")).decode("ascii")
        body = {
            "batch": [
                {
                    "id": f"evt-{int(time.time() * 1000)}",
                    "type": "generation-create",
                    "body": {
                        "name": trace_name,
                        "model": model_id,
                        "metadata": {"status": status, "latency_ms": round(latency_ms, 2)},
                    },
                }
            ]
        }
        req = urllib.request.Request(
            f"{host}/api/public/ingestion",
            data=json.dumps(body).encode("utf-8"),
            headers={"Authorization": f"Basic {auth}", "Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=5).close()
    except Exception:
        pass


def call_approved_llm(
    *,
    system: str,
    prompt: str,
    model_id: str = "deepseek-chat",
    fallback_model: str = "deepseek-reasoner",
    expect_json: bool = False,
    timeout_s: int = 240,
    trace_name: str = "langflow_seo_node",
) -> tuple[Any, str]:
    """Call an approved LLM with automatic fallback and JSON-truncation repair escalation."""
    primary = _available_model(model_id)
    fb = assert_model_approved(fallback_model)
    candidates = [primary]
    for m in (fb,) + HIGH_OUTPUT_ESCALATION_MODELS:
        if m not in candidates:
            candidates.append(m)

    last_err: Exception | None = None
    cur_prompt = prompt
    for attempt_idx, cand in enumerate(candidates):
        if cand.startswith("claude") and not os.getenv("ANTHROPIC_API_KEY") and not os.getenv("STATELESS_LLM_PROXY_URL"):
            continue
        if cand.startswith("deepseek") and not os.getenv("DEEPSEEK_API_KEY") and not os.getenv("STATELESS_LLM_PROXY_URL"):
            continue
        t0 = time.perf_counter()
        try:
            if cand.startswith("claude") and os.getenv("ANTHROPIC_API_KEY"):
                raw = _call_anthropic(cand, system, cur_prompt, timeout_s=timeout_s)
            elif cand.startswith("deepseek") and os.getenv("DEEPSEEK_API_KEY"):
                raw = _call_deepseek(cand, system, cur_prompt, json_mode=expect_json, timeout_s=timeout_s)
            else:
                raw = _call_proxy(cand, system, cur_prompt, json_mode=expect_json, timeout_s=timeout_s)
            parsed = _extract_json_block(raw) if expect_json else raw.strip()
            _log_langfuse_event(trace_name, cand, (time.perf_counter() - t0) * 1000.0, "ok")
            return parsed, cand
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError, RuntimeError) as exc:
            last_err = exc
            _log_langfuse_event(trace_name, cand, (time.perf_counter() - t0) * 1000.0, f"retry_{attempt_idx}")
            if expect_json and isinstance(exc, (json.JSONDecodeError, ValueError)):
                cur_prompt = (
                    f"{prompt}\n\nPREVIOUS ATTEMPT RETURNED INVALID OR TRUNCATED JSON ({exc}). "
                    "Return ONE compact, complete, syntactically valid JSON object with all braces closed."
                )
            continue
    raise RuntimeError(f"All approved LLM routes failed for {trace_name}: {last_err}")
