"""Keyless Google auth: Application Default Credentials, then the metadata server.

On Cloud Run the attached service account is used automatically. Locally, run
`gcloud auth application-default login` (or impersonate the service account).
No key file and no pasted token is ever needed.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from typing import Callable

from .errors import NotConfigured
from .http import redact

GSC_SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
_METADATA = ("http://metadata.google.internal/computeMetadata/v1/instance/"
             "service-accounts/default/token?scopes=")
_GOOGLE_TOKEN = re.compile(r"(ya29\.|1//)[A-Za-z0-9._\-]+")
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
