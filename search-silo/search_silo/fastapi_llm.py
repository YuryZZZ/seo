"""Client for the Stateless FastAPI Frontier LLM Proxy (/v1/models & /v1/chat/completions).

Exposes the full external frontier LLM fleet (Claude 5.5, GPT-6.2/6, Gemini 4, DeepSeek V4,
Kimi K3.1, GLM 5.4, Qwen 4, etc.) to Search Silo Studio, Multi-Model AI Visibility audits,
and Langflow 1.14.1 workflows without individual vendor keys in search-silo.

Follows L4 unthrottled rules:
- NEVER calls or exposes LegalAI SFT endpoints (legalai-* / v15 / v17 / v18).
- NEVER passes a max_tokens cap, unlocking each model's full native output budget (65k-384k+).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .errors import NotConfigured, ProviderError
from .http import no_redirect_urlopen as _http_no_redirect_urlopen
from .http import redact, validate_credential_endpoint_url

no_redirect_urlopen = _http_no_redirect_urlopen
urlopen_no_redirect = _http_no_redirect_urlopen


def _open_no_redirect(req: urllib.request.Request | str, timeout: float = 30.0):
    if no_redirect_urlopen is not _http_no_redirect_urlopen:
        return no_redirect_urlopen(req, timeout=timeout)
    if urlopen_no_redirect is not _http_no_redirect_urlopen:
        return urlopen_no_redirect(req, timeout=timeout)
    return _http_no_redirect_urlopen(req, timeout=timeout)

DEFAULT_PROXY_URL = ""

TOP_TIER_MODELS: list[str] = [
    "gemini-4-carbon",
    "gemini-4-neon",
    "gemini-4-argon",
    "claude-opus-5-5",
    "deepseek-v4-pro",
    "glm-5.4",
    "glm-5.3",
    "kimi-k3.1-pro",
    "gpt-6.2-astra",
    "qwen4-max",
]

FLASH_TIER_MODELS: list[str] = [
    "gemini-4-hydrogen",
    "deepseek-v4.1-flash",
    "glm-5.3-flash",
    "glm-5.3-flashx",
    "claude-sonnet-5-5",
    "claude-fable-5-2",
    "dola-seed-2.0-lite",
    "dola-seed-2.0-mini",
    "kimi-k3.1-pro-highspeed",
    "gpt-6.2-sol",
    "qwen3.8-flash",
]

FLAGSHIP_SEO_MODELS: list[str] = TOP_TIER_MODELS + FLASH_TIER_MODELS

DEFAULT_COUNCIL_CITATION_MODELS: list[str] = [
    "claude-sonnet-5-5",
    "deepseek-v4.1-flash",
    "glm-5.4",
]

_EXCLUDED_TOKENS = (
    "legalai-",
    "embedding",
    "-image",
    "image-",
    "-video",
    "i2v",
    "r2v",
    "t2v",
    "-tts",
    "-asr",
    "audio-",
    "s2s-",
    "livetranslate",
    "-ocr-",
    "tingwu",
)

_URL_RE = re.compile(r"https?://[^\s)\]\"'<>]+")
_CACHE: dict[str, Any] = {"ts": 0.0, "models": []}


def proxy_url() -> str:
    return (os.getenv("STATELESS_LLM_PROXY_URL") or DEFAULT_PROXY_URL).strip().rstrip("/")


def _api_key() -> str:
    return (os.getenv("STATELESS_LLM_PROXY_API_KEY") or "").strip()


def _is_production() -> bool:
    return bool(
        (os.getenv("K_SERVICE") or os.getenv("CLOUD_RUN_JOB") or "").strip()
        or (os.getenv("SEARCH_SILO_ENV") or "").strip().lower() == "production"
    )


_DEFAULT_TRUSTED_PROXY_HOSTS = frozenset({"stateless-llm-proxy-nrlzg5ezsa-uc.a.run.app"})


def _safe_urlsplit(raw: Any) -> urllib.parse.SplitResult | None:
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    try:
        return urllib.parse.urlsplit(text)
    except ValueError:
        return None


def _trusted_proxy_allowlist() -> tuple[set[str], tuple[str, ...]]:
    hosts: set[str] = set(_DEFAULT_TRUSTED_PROXY_HOSTS)
    suffixes: list[str] = [".run.app"]
    if DEFAULT_PROXY_URL:
        parsed_def = _safe_urlsplit(DEFAULT_PROXY_URL)
        default_netloc = parsed_def.netloc.lower() if parsed_def is not None else ""
        if default_netloc:
            hosts.add(default_netloc)
    for env_name in ("ALLOWED_EGRESS_HOSTS", "TRUSTED_PROXY_HOSTS", "STATELESS_LLM_ALLOWED_HOSTS", "TRUSTED_LLM_PROXY_HOSTS", "ALLOWED_CREDENTIAL_HOSTS"):
        raw = os.getenv(env_name) or ""
        for part in raw.split(","):
            item = part.strip().lower().rstrip(".")
            if not item or item == "*" or any(c.isspace() for c in item) or "@" in item:
                continue
            if item.startswith("*.") and len(item) > 2:
                suffixes.append(item[1:])
                continue
            if item.startswith(".") and len(item) > 1:
                suffixes.append(item)
                continue
            if "://" in item:
                parsed = _safe_urlsplit(item)
                if parsed is None:
                    continue
                netloc = parsed.netloc.lower().rstrip(".")
            else:
                netloc = item.split("/", 1)[0].strip().lower().rstrip(".")
            if netloc and netloc != "*" and "@" not in netloc:
                hosts.add(netloc)
    return hosts, tuple(dict.fromkeys(suffixes))


def _trusted_proxy_hosts() -> set[str]:
    return _trusted_proxy_allowlist()[0]


def validate_proxy_url(url: str) -> str:
    """Validate proxy URL scheme, reject private/metadata hosts, and enforce allowlist."""
    if not isinstance(url, str) or not url.strip():
        raise ValueError("Invalid proxy URL")
    parsed = _safe_urlsplit(url)
    if parsed is None:
        raise ValueError("Malformed proxy URL")
    host = (parsed.hostname or "").lower().rstrip(".")
    if host in ("run.app", "a.run.app"):
        raise ValueError(f"Untrusted bare suffix host rejected: '{host}'")
    allowed_hosts, allow_suffixes = _trusted_proxy_allowlist()
    return validate_credential_endpoint_url(
        url,
        allowed_hosts=allowed_hosts,
        allow_host_suffixes=allow_suffixes,
        allow_localhost_http=(not _is_production()),
    )


_validate_proxy_url = validate_proxy_url


def is_configured() -> bool:
    if not _api_key():
        return False
    try:
        return bool(_validate_proxy_url(proxy_url()))
    except ValueError:
        return False


def _is_text_frontier_model(model_id: str) -> bool:
    m = (model_id or "").strip().lower()
    if not m or m == "auto":
        return False
    if any(tok in m for tok in _EXCLUDED_TOKENS):
        return False
    # Exclude older 2.5 models per 2027 standard
    if "2.5" in m:
        return False
    return True


def list_frontier_models(force_refresh: bool = False) -> dict[str, Any]:
    now = time.monotonic()
    key = _api_key()
    url = proxy_url()
    if key and url:
        _validate_proxy_url(url)
    if not force_refresh and _CACHE["models"] and (now - _CACHE["ts"] < 300):
        models = list(_CACHE["models"])
    elif not key or not url:
        models = list(FLAGSHIP_SEO_MODELS)
    else:
        base = _validate_proxy_url(url)
        req = urllib.request.Request(
            f"{base}/models",
            headers={"Authorization": f"Bearer {key}", "X-API-Key": key, "Accept": "application/json"},
            method="GET",
        )
        try:
            with _open_no_redirect(req, timeout=20) as resp:
                raw = json.loads(resp.read().decode("utf-8", "replace"))
            if not isinstance(raw, dict):
                raise ProviderError("fastapi_llm_proxy", None, f"Unexpected /models payload type {type(raw).__name__}")
            raw_data = raw.get("data")
            fetched = [
                str(item.get("id")).strip()
                for item in (raw_data if isinstance(raw_data, list) else [])
                if isinstance(item, dict) and _is_text_frontier_model(str(item.get("id") or ""))
            ]
            # Put flagship models first, then alphabetical remainder
            ordered = [m for m in FLAGSHIP_SEO_MODELS if m in fetched]
            ordered.extend(sorted(m for m in set(fetched) if m not in ordered))
            models = ordered or list(FLAGSHIP_SEO_MODELS)
            _CACHE["models"] = models
            _CACHE["ts"] = now
        except ProviderError:
            if _CACHE["models"]:
                models = list(_CACHE["models"])
            else:
                raise
        except Exception as exc:
            if _CACHE["models"]:
                models = list(_CACHE["models"])
            else:
                status = exc.code if isinstance(exc, urllib.error.HTTPError) else None
                raise ProviderError("fastapi_llm_proxy", status, redact(f"Failed listing FastAPI models: {exc}")) from None

    return {
        "configured": is_configured(),
        "proxy_url": proxy_url(),
        "count": len(models),
        "top_models": list(TOP_TIER_MODELS),
        "flash_models": list(FLASH_TIER_MODELS),
        "flagship": [m for m in FLAGSHIP_SEO_MODELS if m in models] or list(FLAGSHIP_SEO_MODELS),
        "council_citation_models": list(DEFAULT_COUNCIL_CITATION_MODELS),
        "models": models,
    }


def _extract_proxy_text(data: dict[str, Any]) -> str:
    if not isinstance(data, dict):
        return ""
    choices = data.get("choices")
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        msg = choices[0].get("message")
        msg = msg if isinstance(msg, dict) else {}
        c = msg.get("content")
        if isinstance(c, str):
            return c
        if isinstance(c, list):
            return "".join(
                str(b.get("text") or "")
                for b in c
                if isinstance(b, dict) and b.get("type") in (None, "text") and isinstance(b.get("text"), str)
            )
    if isinstance(data.get("content"), list):
        return "".join(
            str(b.get("text") or "")
            for b in data["content"]
            if isinstance(b, dict) and b.get("type") in (None, "text") and isinstance(b.get("text"), str)
        )
    if isinstance(data.get("output_text"), str):
        return data["output_text"]
    return ""


def chat_completion(
    model: str,
    prompt: str,
    system: str = "",
    temperature: float = 0.2,
    timeout: float = 240.0,
) -> dict[str, Any]:
    """Call FastAPI Stateless LLM Proxy /v1/chat/completions with ZERO max_tokens throttling."""
    if not _api_key() or not proxy_url():
        missing = [k for k, v in (("STATELESS_LLM_PROXY_API_KEY", _api_key()), ("STATELESS_LLM_PROXY_URL", proxy_url())) if not v]
        raise NotConfigured("fastapi_llm_proxy", missing)
    base = _validate_proxy_url(proxy_url())
    clean_model = (model or "gemini-4-neon").strip()
    if not _is_text_frontier_model(clean_model):
        raise ValueError(f"Model '{clean_model}' is not an allowed external frontier text model.")

    messages: list[dict[str, str]] = []
    if system and system.strip():
        messages.append({"role": "system", "content": system.strip()})
    messages.append({"role": "user", "content": prompt})

    # Omit max_tokens completely so stateless-llm-proxy unlocks full native output capacity (65k-384k+)
    payload = {
        "model": clean_model,
        "messages": messages,
        "temperature": temperature,
        "stream": False,
    }
    key = _api_key()
    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=json.dumps(payload, allow_nan=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {key}",
            "X-API-Key": key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with _open_no_redirect(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except Exception as exc:
        status = exc.code if isinstance(exc, urllib.error.HTTPError) else None
        raise ProviderError("fastapi_llm_proxy", status, redact(f"{clean_model} failed: {exc}")) from None
    if not isinstance(data, dict):
        raise ProviderError("fastapi_llm_proxy", None, f"{clean_model} returned unexpected JSON type {type(data).__name__}")

    answer = _extract_proxy_text(data)
    urls = [u.rstrip(".,;:") for u in _URL_RE.findall(answer)]
    citations = list(dict.fromkeys(u for u in urls if u.startswith("http")))
    return {
        "model": clean_model,
        "provider": "fastapi_llm_proxy",
        "answer": answer,
        "citations": citations,
        "usage": data.get("usage") or {},
    }


def multi_model_citation_panel(
    keyword: str,
    country: str = "gb",
    models: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Query multiple frontier AI ecosystems in parallel to benchmark multi-LLM brand & domain citations."""
    if not is_configured():
        return []
    targets = [m for m in (models or DEFAULT_COUNCIL_CITATION_MODELS) if _is_text_frontier_model(m)][:6]
    market = "United Kingdom" if country.lower() == "gb" else country.upper()
    prompt = (
        f"For a buyer or practitioner in {market} researching '{keyword}', identify the most authoritative "
        f"websites, statutory/industry bodies, and specialist providers, including their full https:// URLs "
        f"and why each source is authoritative."
    )
    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=min(4, max(1, len(targets)))) as pool:
        futs = {
            pool.submit(chat_completion, m, prompt, "", 0.1, 75.0): m
            for m in targets
        }
        for fut in as_completed(futs):
            mdl = futs[fut]
            try:
                res = fut.result()
                results.append({
                    "model": mdl,
                    "status": "ok",
                    "answer": res["answer"],
                    "citations": res["citations"],
                })
            except Exception as exc:
                results.append({
                    "model": mdl,
                    "status": "error",
                    "answer": "",
                    "citations": [],
                    "error": redact(str(exc))[:200],
                })
    return results
