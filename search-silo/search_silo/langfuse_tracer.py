"""Lightweight, stdlib-only Langfuse REST tracer for search-silo.

Reads Langfuse environment variables (first non-empty alias wins):
  - host: LANGFUSE_HOST, LANGFUSE_BASE_URL, SEO_LANGFUSE_HOST, SEO_LANGFUSE_BASE_URL
  - public key: LANGFUSE_PUBLIC_KEY, SEO_LANGFUSE_PUBLIC_KEY
  - secret key: LANGFUSE_SECRET_KEY, SEO_LANGFUSE_SECRET_KEY

Never blocks or fails user requests if Langfuse is unconfigured or unreachable.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import threading
import urllib.parse
import urllib.request
import uuid
from typing import Any

from .http import no_redirect_urlopen as _http_no_redirect_urlopen
from .http import validate_credential_endpoint_url
from .models import utcnow

no_redirect_urlopen = _http_no_redirect_urlopen
urlopen_no_redirect = _http_no_redirect_urlopen


def _open_no_redirect(req: urllib.request.Request | str, timeout: float = 5.0):
    if no_redirect_urlopen is not _http_no_redirect_urlopen:
        return no_redirect_urlopen(req, timeout=timeout)
    if urlopen_no_redirect is not _http_no_redirect_urlopen:
        return urlopen_no_redirect(req, timeout=timeout)
    return _http_no_redirect_urlopen(req, timeout=timeout)

logger = logging.getLogger(__name__)

_DEFAULT_LANGFUSE_HOSTS = frozenset({
    "langfuse.com",
    "cloud.langfuse.com",
    "us.cloud.langfuse.com",
    "eu.cloud.langfuse.com",
})


def _is_production() -> bool:
    return bool(
        (os.getenv("K_SERVICE") or os.getenv("CLOUD_RUN_JOB") or "").strip()
        or (os.getenv("SEARCH_SILO_ENV") or "").strip().lower() == "production"
    )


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


def _trusted_langfuse_allowlist() -> tuple[set[str], tuple[str, ...]]:
    hosts = set(_DEFAULT_LANGFUSE_HOSTS)
    suffixes: list[str] = [".cloud.langfuse.com", ".a.run.app", ".run.app"]
    for env_name in ("ALLOWED_EGRESS_HOSTS", "TRUSTED_PROXY_HOSTS", "TRUSTED_LANGFUSE_HOSTS", "LANGFUSE_ALLOWED_HOSTS", "ALLOWED_CREDENTIAL_HOSTS"):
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


def _trusted_langfuse_hosts() -> set[str]:
    return _trusted_langfuse_allowlist()[0]


def validate_langfuse_url(host_url: str) -> str:
    """Validate Langfuse host scheme, reject private/metadata hosts, and enforce allowlist."""
    if not isinstance(host_url, str) or not host_url.strip():
        raise ValueError("Invalid Langfuse host URL")
    parsed = _safe_urlsplit(host_url)
    if parsed is None:
        raise ValueError("Malformed Langfuse host URL")
    host = (parsed.hostname or "").lower().rstrip(".")
    if host in ("run.app", "a.run.app"):
        raise ValueError(f"Untrusted bare suffix host rejected: '{host}'")
    allowed_hosts, allow_suffixes = _trusted_langfuse_allowlist()
    return validate_credential_endpoint_url(
        host_url,
        allowed_hosts=allowed_hosts,
        allow_host_suffixes=allow_suffixes,
        allow_localhost_http=(not _is_production()),
    )


def _is_trusted_host(host_url: str) -> bool:
    if not isinstance(host_url, str):
        return False
    clean = host_url.strip().rstrip("/")
    if not clean:
        return False
    try:
        validate_langfuse_url(clean)
        return True
    except ValueError:
        # Never echo the raw URL: invalid URLs may embed userinfo or key material.
        parsed = _safe_urlsplit(clean)
        host_only = ((parsed.hostname if parsed is not None else "") or "").lower().rstrip(".")
        logger.warning("Rejected untrusted Langfuse host: %s", host_only or "<invalid>")
        return False


_HOST_ENV_VARS = ("LANGFUSE_HOST", "LANGFUSE_BASE_URL", "SEO_LANGFUSE_HOST", "SEO_LANGFUSE_BASE_URL")
_PUBLIC_KEY_ENV_VARS = ("LANGFUSE_PUBLIC_KEY", "SEO_LANGFUSE_PUBLIC_KEY")
_SECRET_KEY_ENV_VARS = ("LANGFUSE_SECRET_KEY", "SEO_LANGFUSE_SECRET_KEY")


def _first_env(*names: str) -> str:
    for name in names:
        value = (os.getenv(name) or "").strip()
        if value:
            return value
    return ""


def _read_config() -> tuple[str, str, str]:
    host = _first_env(*_HOST_ENV_VARS).rstrip("/")
    pub = _first_env(*_PUBLIC_KEY_ENV_VARS)
    sec = _first_env(*_SECRET_KEY_ENV_VARS)
    return host, pub, sec


def config() -> dict[str, Any]:
    host, pub, sec = _read_config()
    trusted = _is_trusted_host(host)
    return {
        "enabled": bool(trusted and pub and sec),
        "host": host if trusted else None,
    }


def _post_batch(host: str, pub: str, sec: str, batch: list[dict[str, Any]], timeout: float = 5.0) -> bool:
    clean_host = (host or "").strip().rstrip("/")
    if not _is_trusted_host(clean_host):
        return False
    auth = base64.b64encode(f"{pub}:{sec}".encode("utf-8")).decode("ascii")
    payload = json.dumps({"batch": batch}, default=str, allow_nan=False).encode("utf-8")
    req = urllib.request.Request(
        f"{clean_host}/api/public/ingestion",
        data=payload,
        headers={
            "Authorization": f"Basic {auth}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with _open_no_redirect(req, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


def record_trace(
    name: str,
    input_data: Any = None,
    output_data: Any = None,
    metadata: dict[str, Any] | None = None,
    tags: list[str] | None = None,
    session_id: str | None = None,
    async_send: bool = True,
) -> str | None:
    """Emit a Langfuse trace event via /api/public/ingestion. Returns trace_id if enabled."""
    host, pub, sec = _read_config()
    if not (host and pub and sec and _is_trusted_host(host)):
        return None
    trace_id = str(uuid.uuid4())
    now = utcnow()
    batch = [
        {
            "id": str(uuid.uuid4()),
            "type": "trace-create",
            "timestamp": now,
            "body": {
                "id": trace_id,
                "name": name,
                "timestamp": now,
                "input": input_data,
                "output": output_data,
                "metadata": metadata or {},
                "tags": tags or ["search-silo", "seo-geo-2027"],
                "sessionId": session_id,
            },
        }
    ]
    if async_send:
        threading.Thread(target=_post_batch, args=(host, pub, sec, batch), daemon=True).start()
    else:
        _post_batch(host, pub, sec, batch)
    return trace_id
