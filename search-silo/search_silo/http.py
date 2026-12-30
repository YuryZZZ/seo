"""Tiny stdlib HTTP client with retry. `TRANSPORT` is swappable in tests."""
from __future__ import annotations

import ipaddress
import json
import re
import time
import types
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

from .errors import ProviderError

RETRY_STATUS = {429, 500, 502, 503, 504}


MAX_RESPONSE_BYTES = 20_000_000
_SECRET_PATTERNS = [
    (re.compile(r"(?i)\b((?:api_?key|apikey|key|token|access_token|password)=)[^&\s\"'<>]+"), r"\1***"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/\-]{8,}"), r"\1***"),
    (re.compile(r"(?i)(authorization\s*[:=]\s*basic\s+)[A-Za-z0-9._~+/\-=]{6,}"), r"\1***"),
    (
        re.compile(
            r"\b((?i:basic[ \t]+))(?=[A-Za-z0-9+/\-=]*(?:[0-9+/=]|[a-z][A-Za-z0-9+/\-=]*[A-Z]|[A-Z]{2,}[A-Za-z0-9+/\-=]*[a-z]))[A-Za-z0-9+/\-=]{8,}"
        ),
        r"\1***",
    ),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}"), "sk-***"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{20,}"), "AIza***"),
    (re.compile(r"\bpplx-[0-9A-Za-z_-]{16,}"), "pplx-***"),
    (
        re.compile(
            r'(?i)("(?:[a-z0-9_-]*[-_])?(?:api[-_]?key|apikey|token|secret|password)"\s*:\s*")((?:\\.|[^"\\])+)(")'
        ),
        r"\1***\3",
    ),
]


def redact(text: str) -> str:
    """Strip anything that looks like a credential before text is raised, stored or printed."""
    if not text:
        return ""
    for pattern, repl in _SECRET_PATTERNS:
        text = pattern.sub(repl, text)
    return text


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """API calls never follow redirects: urllib would forward auth headers and key
    parameters to whatever host the redirect names."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

    http_error_301 = urllib.request.HTTPRedirectHandler.http_error_302
    http_error_303 = urllib.request.HTTPRedirectHandler.http_error_302
    http_error_307 = urllib.request.HTTPRedirectHandler.http_error_302
    http_error_308 = urllib.request.HTTPRedirectHandler.http_error_302


_NoRedirect = _NoRedirectHandler
_OPENER = urllib.request.build_opener(_NoRedirectHandler)
_ORIG_URLOPEN = urllib.request.urlopen

_LOCAL_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
_METADATA_HOST_NAMES = {"metadata", "metadata.google.internal", "metadata.goog"}
_INTERNAL_HOST_SUFFIXES = (".internal", ".local", ".localhost")


def no_redirect_urlopen(req: urllib.request.Request | str, timeout: float = 30.0):
    """Open a request with redirects disabled so credentials are never forwarded on 3xx.

    Raises `urllib.error.HTTPError` on 3xx responses when unpatched; honors unit-test
    monkeypatches on `urllib.request.urlopen`.
    """
    url_str = req.full_url if isinstance(req, urllib.request.Request) else str(req)
    try:
        parts = urllib.parse.urlsplit(url_str)
        _ = parts.port
    except ValueError as exc:
        raise ValueError("Malformed URL for outbound request.") from exc
    scheme = (parts.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise ValueError(f"Unsupported URL scheme for outbound request: {scheme!r}")
    current_urlopen = urllib.request.urlopen
    if (
        current_urlopen is not _ORIG_URLOPEN
        or not isinstance(current_urlopen, types.FunctionType)
        or getattr(current_urlopen, "__module__", "") != "urllib.request"
    ):
        return current_urlopen(req, timeout=timeout)
    return _OPENER.open(req, timeout=timeout)


urlopen_no_redirect = no_redirect_urlopen


def build_no_redirect_opener() -> urllib.request.OpenerDirector:
    """Return a reusable urllib opener that refuses all HTTP 3xx redirects."""
    return urllib.request.build_opener(_NoRedirectHandler)


def _match_host_entry(netloc: str, host: str, entry: str) -> bool:
    if entry == netloc or entry == host:
        return True
    if ":" not in entry and entry.startswith("*.") and len(entry) > 2:
        dom = entry[2:]
        if "." in dom and host.endswith("." + dom) and len(host) > len(dom) + 1:
            return True
    return False


def validate_credential_endpoint_url(
    url: str,
    *,
    allowed_hosts: set[str] | None = None,
    allow_host_suffixes: tuple[str, ...] = (),
    allow_any_public_https: bool = False,
    allow_localhost_http: bool = True,
) -> str:
    """Validate an outbound credential-bearing endpoint URL before attaching secrets.

    Requires `https` (or `http` strictly for loopback when `allow_localhost_http=True`),
    rejects embedded userinfo credentials, metadata/internal hostnames, private/link-local
    IP literals, and enforces an explicit host allowlist unless `allow_any_public_https=True`.
    """
    raw = (url or "").strip().rstrip("/")
    if not raw:
        raise ValueError("Endpoint URL must not be empty.")
    try:
        parts = urllib.parse.urlsplit(raw)
        _ = parts.port
    except ValueError as exc:
        raise ValueError("Endpoint URL is malformed or has an invalid port.") from exc
    scheme = (parts.scheme or "").lower()
    if scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("Endpoint URL must be an http(s) URL with a valid host.")
    if parts.username is not None or parts.password is not None or parts.query or parts.fragment:
        raise ValueError("Endpoint URL must not contain embedded userinfo, query parameters, or fragments.")

    host = parts.hostname.lower().rstrip(".")
    netloc = (parts.netloc or "").lower()
    is_loopback = host in _LOCAL_LOOPBACK_HOSTS
    normalized_allowed = {h.lower().rstrip(".") for h in (allowed_hosts or set()) if h}
    explicit_host_match = any(
        not entry.startswith("*.") and _match_host_entry(netloc, host, entry)
        for entry in normalized_allowed
    )

    if scheme == "http" and not (allow_localhost_http and is_loopback):
        raise ValueError(f"Endpoint URL must use https:// (got {scheme}://{host})")

    if host in _METADATA_HOST_NAMES or (host.endswith(_INTERNAL_HOST_SUFFIXES) and not explicit_host_match):
        raise ValueError(f"Metadata or internal endpoint host rejected: {host}")

    if host in ("run.app", "a.run.app") and not explicit_host_match:
        raise ValueError(f"Untrusted bare suffix host rejected: '{host}'")

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None

    if ip is not None:
        if is_loopback and (allow_localhost_http or explicit_host_match):
            pass
        elif (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
            or not ip.is_global
        ):
            raise ValueError(f"Private, loopback, metadata, or non-global IP endpoint rejected: {host}")

    if not allow_any_public_https:
        host_match = any(_match_host_entry(netloc, host, entry) for entry in normalized_allowed)
        suffix_match = any(
            host.endswith(suf if suf.startswith(".") else "." + suf)
            and len(host) > len(suf if suf.startswith(".") else "." + suf)
            for suf in allow_host_suffixes
            if suf
        )
        loopback_match = is_loopback and allow_localhost_http
        if not (loopback_match or host_match or suffix_match):
            raise ValueError(f"Untrusted credential endpoint host rejected: '{netloc}'")

    return raw


def _urllib_transport(method: str, url: str, headers: dict, body: bytes | None, timeout: float):
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            return resp.status, resp.read(MAX_RESPONSE_BYTES)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(MAX_RESPONSE_BYTES)


TRANSPORT: Callable[..., tuple[int, bytes]] = _urllib_transport
SLEEP: Callable[[float], None] = time.sleep


def request_json(
    provider: str,
    method: str,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    json_body: Any = None,
    raw_body: bytes | None = None,
    timeout: float = 30.0,
    retries: int = 2,
    retry_post: bool = False,
) -> Any:
    """GET is retried on 429 and 5xx. Other methods are retried only on 429 (the request was
    not processed), because a 5xx after a paid POST may already have been billed."""
    if params:
        clean = {k: v for k, v in params.items() if v is not None}
        url = f"{url}{'&' if '?' in url else '?'}{urllib.parse.urlencode(clean)}"
    hdrs = {"Accept": "application/json", "User-Agent": "search-silo/0.1"}
    hdrs.update(headers or {})
    body = raw_body
    if json_body is not None:
        body = json.dumps(json_body, allow_nan=False).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    last: tuple[int | None, str] = (None, "no attempt")
    for attempt in range(retries + 1):
        retryable = RETRY_STATUS if (method.upper() == "GET" or retry_post) else {429}
        try:
            status, raw = TRANSPORT(method, url, hdrs, body, timeout)
        except Exception as exc:  # DNS, reset, timeout, malformed URL: never let a raw URL escape
            last = (None, redact(f"{type(exc).__name__}: {exc}"))
            if method.upper() != "GET" and not retry_post:
                break
        else:
            if 200 <= status < 300:
                if not raw:
                    return {}
                try:
                    return json.loads(raw.decode("utf-8"))
                except ValueError as exc:
                    raise ProviderError(provider, status, f"non-JSON response: {exc}") from exc
            last = (status, redact(raw.decode("utf-8", "replace")[:500]))
            if status not in retryable:
                break
        if attempt < retries:
            SLEEP(1.5 * (attempt + 1))
    raise ProviderError(provider, last[0], last[1])
