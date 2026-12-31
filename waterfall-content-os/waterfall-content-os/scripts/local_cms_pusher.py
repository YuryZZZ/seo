#!/usr/bin/env python3
"""
Draft-Only CMS Push Connector (`local_cms_pusher.py`) for Waterfall Content OS v2.

Hard safety rails:
  1. STRICTLY DRAFT-ONLY: forcibly locks WordPress `status="draft"`, Webflow
     `isDraft=True, isArchived=False`, Shopify `published=False`, and Next.js
     `draft: true` — live auto-publishing is structurally impossible.
  2. DRY-RUN BY DEFAULT (`dry_run=True`): returns the exact redacted target URL,
     headers, and draft-locked payload without making network or filesystem writes.
  3. SSRF & REDIRECT PROTECTION: requires public `https://` URLs (optional local
     loopback opt-in for dev), rejects embedded credentials, private/link-local/
     metadata IPs, and disables HTTP 3xx redirects.
  4. ZERO SECRET LEAKAGE: credentials/tokens are redacted from all responses & errors.
"""

from __future__ import annotations

import base64
import copy
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

SUPPORTED_CMS_TARGETS: tuple[str, ...] = (
    "wordpress_rest_v2",
    "webflow_cms_v2",
    "shopify_os2",
    "nextjs_app_router",
)

_DISALLOWED_HOST_SUFFIXES: tuple[str, ...] = (
    ".internal",
    ".local",
    ".localhost",
    ".home.arpa",
)
_LOOPBACK_HOSTS: frozenset[str] = frozenset({"localhost", "127.0.0.1", "::1"})
_SLUG_SAFE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,95}$")


class CMSPushValidationError(ValueError):
    """Raised when a CMS push request fails URL, target, path, or credential validation."""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        raise urllib.error.HTTPError(
            req.full_url,
            code,
            "HTTP redirects are blocked for CMS push requests (SSRF protection).",
            headers,
            fp,
        )


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {token!r}")


def _redact_secret(text: str, secrets: tuple[str, ...] = ()) -> str:
    out = str(text or "")
    for sec in secrets:
        s = str(sec or "").strip()
        if len(s) >= 4:
            out = out.replace(s, "[REDACTED]")
    out = re.sub(r"(Bearer|Basic)\s+[^\s\"',;]+", r"\1 [REDACTED]", out, flags=re.IGNORECASE)
    return out


def _is_unsafe_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address, *, allow_loopback: bool) -> bool:
    if ip_obj.is_loopback:
        return not allow_loopback
    if (
        ip_obj.is_private
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or not ip_obj.is_global
    ):
        return True
    return False


def validate_cms_endpoint_url(raw_url: str, *, allow_local_http: bool = False) -> str:
    """Validate an outbound CMS REST base URL with strict SSRF & credential checks."""
    raw = str(raw_url or "").strip()
    if not raw or any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise CMSPushValidationError("CMS endpoint URL must be a non-empty single-line URL.")
    try:
        parsed = urllib.parse.urlsplit(raw)
        _ = parsed.port
    except ValueError as exc:
        raise CMSPushValidationError(f"Malformed CMS endpoint URL: {exc}") from exc

    scheme = parsed.scheme.lower()
    if parsed.username or parsed.password:
        raise CMSPushValidationError("CMS endpoint URL must not contain embedded credentials.")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise CMSPushValidationError("CMS endpoint URL must include a hostname.")

    is_loopback_name = host in _LOOPBACK_HOSTS
    if scheme == "https":
        pass
    elif scheme == "http" and allow_local_http and is_loopback_name:
        pass
    else:
        raise CMSPushValidationError("CMS endpoint URL must use https:// (or http:// loopback only when explicitly allowed).")

    if not is_loopback_name and any(host == suf.lstrip(".") or host.endswith(suf) for suf in _DISALLOWED_HOST_SUFFIXES):
        raise CMSPushValidationError(f"CMS endpoint host '{host}' is not a public host.")

    # Direct IP literal check
    try:
        ip_lit = ipaddress.ip_address(host)
    except ValueError:
        ip_lit = None
    if ip_lit is not None:
        if _is_unsafe_ip(ip_lit, allow_loopback=allow_local_http):
            raise CMSPushValidationError(f"CMS endpoint IP '{host}' is blocked (non-global/private/metadata).")
    elif not is_loopback_name:
        # Resolve DNS when available to block private/metadata DNS rebinding
        try:
            infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
        except OSError:
            infos = []
        for info in infos:
            addr = info[4][0]
            try:
                resolved_ip = ipaddress.ip_address(addr)
            except ValueError:
                continue
            if _is_unsafe_ip(resolved_ip, allow_loopback=False):
                raise CMSPushValidationError(f"CMS endpoint host '{host}' resolves to a blocked non-public IP.")

    return raw.rstrip("/")


def enforce_draft_only(target: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Return a deep copy of `payload` with live auto-publishing unconditionally disabled."""
    if target not in SUPPORTED_CMS_TARGETS:
        raise CMSPushValidationError(f"Unsupported CMS target '{target}'. Supported: {', '.join(SUPPORTED_CMS_TARGETS)}")
    if not isinstance(payload, dict) or not payload:
        raise CMSPushValidationError("CMS payload must be a non-empty JSON object.")

    safe = copy.deepcopy(payload)
    if target == "wordpress_rest_v2":
        safe["status"] = "draft"
    elif target == "webflow_cms_v2":
        safe["isDraft"] = True
        safe["isArchived"] = False
    elif target == "shopify_os2":
        safe["published"] = False
        safe.pop("published_at", None)
    elif target == "nextjs_app_router":
        meta = safe.get("metadata")
        if not isinstance(meta, dict):
            meta = {}
            safe["metadata"] = meta
        meta["draft"] = True
        fm = str(safe.get("mdx_frontmatter") or "").strip()
        if fm and "draft:" not in fm:
            if fm.endswith("---"):
                fm = fm[:-3].rstrip() + "\ndraft: true\n---"
            safe["mdx_frontmatter"] = fm
    return safe


def _sanitize_slug(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9_-]+", "-", str(raw or "").strip().lower()).strip("-_")[:90]
    if not cleaned or not _SLUG_SAFE_RE.match(cleaned):
        return "draft-article"
    return cleaned


def _build_remote_request(
    target: str,
    draft_payload: dict[str, Any],
    *,
    endpoint_url: str,
    auth_token: str,
    auth_username: str,
    collection_id: str,
    blog_id: str,
    allow_local_http: bool,
) -> tuple[str, dict[str, str], dict[str, Any]]:
    base = validate_cms_endpoint_url(endpoint_url, allow_local_http=allow_local_http)
    headers: dict[str, str] = {"Content-Type": "application/json", "Accept": "application/json"}

    if target == "wordpress_rest_v2":
        url = base if base.endswith("/wp-json/wp/v2/posts") else f"{base}/wp-json/wp/v2/posts"
        if auth_username and auth_token:
            b64 = base64.b64encode(f"{auth_username}:{auth_token}".encode("utf-8")).decode("ascii")
            headers["Authorization"] = f"Basic {b64}"
        elif auth_token:
            headers["Authorization"] = f"Bearer {auth_token}"
        return url, headers, draft_payload

    if target == "webflow_cms_v2":
        if "/collections/" in base and base.endswith("/items"):
            url = base
        else:
            cid = str(collection_id or "").strip()
            if not cid or not re.match(r"^[A-Za-z0-9_-]{4,128}$", cid):
                raise CMSPushValidationError("Webflow push requires a valid `collection_id` (or full /collections/{id}/items URL).")
            url = f"{base}/collections/{cid}/items"
        if auth_token:
            headers["Authorization"] = f"Bearer {auth_token}"
        return url, headers, draft_payload

    if target == "shopify_os2":
        if "/blogs/" in base and base.endswith("/articles.json"):
            url = base
        else:
            bid = str(blog_id or "").strip()
            if not bid or not re.match(r"^[0-9]{1,32}$", bid):
                raise CMSPushValidationError("Shopify push requires a numeric `blog_id` (or full /blogs/{id}/articles.json URL).")
            url = f"{base}/admin/api/2025-01/blogs/{bid}/articles.json"
        if auth_token:
            headers["X-Shopify-Access-Token"] = auth_token
        return url, headers, {"article": draft_payload}

    raise CMSPushValidationError(f"Target '{target}' does not use remote HTTP push.")


def _redact_headers(headers: dict[str, str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in headers.items():
        kl = k.lower()
        if any(tok in kl for tok in ("auth", "token", "key", "secret", "cookie")):
            out[k] = "[REDACTED]"
        else:
            out[k] = v
    return out


def _default_http_transport(url: str, headers: dict[str, str], body: dict[str, Any], timeout: float) -> tuple[int, dict[str, Any]]:
    raw = json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8")
    req = urllib.request.Request(url, data=raw, headers=headers, method="POST")
    opener = urllib.request.build_opener(_NoRedirectHandler)
    with opener.open(req, timeout=timeout) as resp:  # noqa: S310
        text = resp.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(text, parse_constant=_reject_non_finite_constant)
            if not isinstance(parsed, dict):
                parsed = {"raw": parsed}
        except ValueError:
            parsed = {"raw_text": text[:1000]}
        return int(resp.status), parsed


def push_cms_draft(
    target: str,
    payload: dict[str, Any],
    *,
    endpoint_url: str = "",
    output_dir: str = "",
    slug: str = "",
    auth_token: str = "",
    auth_username: str = "",
    collection_id: str = "",
    blog_id: str = "",
    dry_run: bool = True,
    allow_local_http: bool = False,
    allowed_output_root: Path | None = None,
    timeout: float = 20.0,
    transport: Callable[[str, dict[str, str], dict[str, Any], float], tuple[int, dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Preview (default `dry_run=True`) or push a strictly draft-locked CMS payload."""
    draft_payload = enforce_draft_only(target, payload)
    secrets_tuple = tuple(s for s in (auth_token, auth_username) if s)

    if target == "nextjs_app_router":
        if allowed_output_root is None:
            raise CMSPushValidationError("Next.js draft export requires a configured `allowed_output_root`.")
        root = allowed_output_root.expanduser().resolve()
        sub = str(output_dir or "").strip()
        if sub:
            if "\x00" in sub or ".." in Path(sub).parts or Path(sub).is_absolute():
                raise CMSPushValidationError("`output_dir` must be a safe relative path without traversal.")
            dest_base = (root / sub).resolve()
        else:
            dest_base = root
        if not dest_base.is_relative_to(root):
            raise CMSPushValidationError("Next.js export directory escapes allowed local export root.")

        meta = draft_payload.get("metadata") if isinstance(draft_payload.get("metadata"), dict) else {}
        article_slug = _sanitize_slug(slug or str(meta.get("title") or "draft-article"))
        article_dir = (dest_base / article_slug).resolve()
        if not article_dir.is_relative_to(root):
            raise CMSPushValidationError("Article output path escapes allowed local export root.")

        fm = str(draft_payload.get("mdx_frontmatter") or "---\ndraft: true\n---").strip()
        html_body = str(draft_payload.get("html_body") or "").strip()
        mdx_content = f"{fm}\n\n{html_body}\n"
        planned_files = [
            str(article_dir / "page.mdx"),
            str(article_dir / "metadata.json"),
            str(article_dir / "json_ld_graph.json"),
        ]
        if dry_run:
            return {
                "status": "ok",
                "mode": "dry_run_preview",
                "target": target,
                "draft_locked": True,
                "dry_run": True,
                "output_dir": str(article_dir),
                "planned_files": planned_files,
                "payload_preview": draft_payload,
            }

        article_dir.mkdir(parents=True, exist_ok=True)
        (article_dir / "page.mdx").write_text(mdx_content, encoding="utf-8")
        (article_dir / "metadata.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8"
        )
        (article_dir / "json_ld_graph.json").write_text(
            json.dumps(draft_payload.get("json_ld_graph") or {}, ensure_ascii=False, indent=2, allow_nan=False),
            encoding="utf-8",
        )
        return {
            "status": "ok",
            "mode": "written_local_draft",
            "target": target,
            "draft_locked": True,
            "dry_run": False,
            "output_dir": str(article_dir),
            "written_files": planned_files,
        }

    url, headers, wire_body = _build_remote_request(
        target,
        draft_payload,
        endpoint_url=endpoint_url,
        auth_token=auth_token,
        auth_username=auth_username,
        collection_id=collection_id,
        blog_id=blog_id,
        allow_local_http=allow_local_http,
    )
    redacted_headers = _redact_headers(headers)

    if dry_run:
        return {
            "status": "ok",
            "mode": "dry_run_preview",
            "target": target,
            "draft_locked": True,
            "dry_run": True,
            "method": "POST",
            "target_url": url,
            "headers": redacted_headers,
            "credentials_supplied": bool(auth_token),
            "payload_preview": wire_body,
        }

    if not str(auth_token or "").strip():
        raise CMSPushValidationError("Live draft push (`dry_run=false`) requires an `auth_token` credential.")

    send_fn = transport or _default_http_transport
    try:
        http_status, resp_body = send_fn(url, headers, wire_body, float(timeout))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(
            _redact_secret(f"CMS push HTTP {exc.code}: {exc.reason}", secrets_tuple)
        ) from exc
    except Exception as exc:
        raise RuntimeError(
            _redact_secret(f"CMS push failed ({type(exc).__name__}): {exc}", secrets_tuple)
        ) from exc

    return {
        "status": "ok",
        "mode": "pushed_draft",
        "target": target,
        "draft_locked": True,
        "dry_run": False,
        "method": "POST",
        "target_url": url,
        "headers": redacted_headers,
        "http_status": http_status,
        "remote_response": resp_body,
    }
