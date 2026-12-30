"""Keyless Google auth: Application Default Credentials, then the metadata server.

On Cloud Run the attached service account is used automatically. Locally, run
`gcloud auth application-default login` (or impersonate the service account).
No key file and no pasted token is ever needed.
"""
from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request
from typing import Callable

from .errors import NotConfigured
from .http import redact

GSC_SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
_METADATA = ("http://metadata.google.internal/computeMetadata/v1/instance/"
             "service-accounts/default/token?scopes=")
_IDENTITY_PATH = "/computeMetadata/v1/instance/service-accounts/default/identity"
_GOOGLE_TOKEN = re.compile(r"(ya29\.|1//)[A-Za-z0-9._\-]+")
_JWT = re.compile(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$")
_REASON_MAX = 200

# Extra sources tried first: callables(scopes) -> token or None. The desktop app adds its browser sign-in.
TOKEN_SOURCES: list[Callable[[list[str]], "str | None"]] = []


def _reason(label: str, exc: Exception) -> str:
    """Exception class and a short, redacted message. Never a token: google.auth messages can
    echo token fragments, so both the generic and the Google-specific patterns are removed."""
    text = redact(_GOOGLE_TOKEN.sub(r"\1***", str(exc)))
    text = " ".join(text.split())[:_REASON_MAX]
    return f"{label}: {type(exc).__name__}" + (f": {text}" if text else "")


def google_access_token(scopes: list[str]) -> str:
    for source in TOKEN_SOURCES:
        token = source(scopes)
        if token:
            return token
    reasons: list[str] = []
    try:
        import google.auth  # type: ignore
        import google.auth.transport.requests  # type: ignore

        creds, _ = google.auth.default(scopes=scopes)
        creds.refresh(google.auth.transport.requests.Request())
        if creds.token:
            return creds.token
    except Exception as exc:  # a missing library, bad key file, refused scope: keep the reason
        reasons.append(_reason("application default credentials failed", exc))
    if os.getenv("K_SERVICE") or os.getenv("GCE_METADATA_HOST"):
        try:
            req = urllib.request.Request(_METADATA + ",".join(scopes), headers={"Metadata-Flavor": "Google"})
            with urllib.request.urlopen(req, timeout=5) as resp:
                return json.loads(resp.read())["access_token"]
        except Exception as exc:
            reasons.append(_reason("metadata server failed", exc))
    missing = ["Application Default Credentials (service account or gcloud ADC login)", *reasons]
    raise NotConfigured("google_auth", missing)


def cloud_run_origin(url: str) -> str | None:
    """Return the https origin for a Cloud Run *.run.app URL, else None."""
    if not isinstance(url, str):
        return None
    try:
        parts = urllib.parse.urlsplit(url.strip())
        port = parts.port
    except Exception:
        return None
    if parts.scheme.lower() != "https" or parts.username or parts.password:
        return None
    host = (parts.hostname or "").lower().rstrip(".")
    if host in ("run.app", "a.run.app") or not host.endswith(".run.app"):
        return None
    if not host[:-len(".run.app")] or (port not in (None, 443)):
        return None
    return f"https://{host}"


def google_identity_token(audience: str) -> str | None:
    """Fetch a Google-signed identity token for a Cloud Run audience from the metadata server.

    Returns None when not running on GCP (so tests and local runs never touch metadata) or on any failure.
    The token is never logged, raised or included in error messages.
    """
    if not (os.getenv("K_SERVICE") or os.getenv("CLOUD_RUN_JOB") or os.getenv("GCE_METADATA_HOST")):
        return None
    if not isinstance(audience, str):
        return None
    aud = audience.strip().rstrip("/")
    try:
        parts = urllib.parse.urlsplit(aud)
        _ = parts.port
    except ValueError:
        return None
    if parts.scheme.lower() != "https" or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
        return None
    host = os.getenv("GCE_METADATA_HOST", "").strip().rstrip("/")
    if host and not host.startswith(("http://", "https://")):
        host = "http://" + host
    metadata_base = host or "http://metadata.google.internal"
    url = f"{metadata_base}{_IDENTITY_PATH}?audience={urllib.parse.quote(aud, safe='')}&format=full"
    try:
        req = urllib.request.Request(url, headers={"Metadata-Flavor": "Google"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            token = resp.read().decode("utf-8", "replace").strip()
    except Exception:
        return None
    return token if _JWT.match(token) else None
