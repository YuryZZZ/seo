"""Google OAuth 2.0 (Gmail) session authentication for the Cloud Run WebUI.

Allows only the configured Gmail address(es) in ALLOWED_GOOGLE_EMAILS (comma-separated)
to sign into Search Silo Studio via standard browser Google Sign-In, issuing an
HMAC-SHA256 signed HttpOnly/Secure session cookie.

Machine-to-machine callers (Langflow, Cloud Scheduler, pipelines) can still use
`X-Silo-Token: $SEARCH_SILO_API_TOKEN` or `Authorization: Bearer $SEARCH_SILO_API_TOKEN`.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import os
import secrets
import time
import urllib.parse
import urllib.request
from typing import Any

COOKIE_NAME = "silo_session"
SESSION_TTL_S = 86400 * 7   # 7 days
STATE_TTL_S = 600           # 10 minutes
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"


def _secret() -> bytes:
    raw = (os.getenv("SESSION_SECRET_KEY") or os.getenv("SEARCH_SILO_API_TOKEN") or "").strip()
    if not raw:
        raise RuntimeError("SESSION_SECRET_KEY or SEARCH_SILO_API_TOKEN must be set")
    return raw.encode("utf-8")


def allowed_emails() -> set[str]:
    raw = os.getenv("ALLOWED_GOOGLE_EMAILS") or ""
    return {e.strip().lower() for e in raw.split(",") if e.strip()}


def is_enabled() -> bool:
    return bool((os.getenv("GOOGLE_CLIENT_ID") or "").strip()
                and (os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()
                and allowed_emails())


def _sign(payload: dict[str, Any]) -> str:
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":"), allow_nan=False).encode("utf-8")).decode("ascii")
    sig = hmac.new(_secret(), body.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def _verify(token: str | None) -> dict[str, Any] | None:
    if not token or not isinstance(token, str) or "." not in token:
        return None
    body, sig = token.rsplit(".", 1)
    try:
        body_bytes = body.encode("ascii")
        sig_bytes = sig.encode("ascii")
    except UnicodeEncodeError:
        return None
    expected = hmac.new(_secret(), body_bytes, hashlib.sha256).hexdigest().encode("ascii")
    if not hmac.compare_digest(sig_bytes, expected):
        return None
    try:
        pad = "=" * (-len(body) % 4)
        data = json.loads(base64.urlsafe_b64decode(body + pad))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    exp = data.get("exp")
    if (
        not isinstance(exp, (int, float))
        or isinstance(exp, bool)
        or not math.isfinite(exp)
        or exp < time.time()
    ):
        return None
    return data


def make_session_cookie(email: str, name: str = "") -> str:
    return _sign({"email": email.lower(), "name": name, "exp": int(time.time()) + SESSION_TTL_S})


def read_session(cookie_value: str | None) -> dict[str, Any] | None:
    data = _verify(cookie_value)
    if not data:
        return None
    raw_email = data.get("email")
    if not isinstance(raw_email, str):
        return None
    email = raw_email.strip().lower()
    if not email:
        return None
    allowed = allowed_emails()
    if allowed and email not in allowed:
        return None
    return data


def build_login_url(redirect_uri: str) -> str:
    state = _sign({"nonce": secrets.token_urlsafe(12), "exp": int(time.time()) + STATE_TTL_S})
    params = {
        "client_id": (os.getenv("GOOGLE_CLIENT_ID") or "").strip(),
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
    }
    return GOOGLE_AUTH_URL + "?" + urllib.parse.urlencode(params)


def exchange_code(code: str, state: str, redirect_uri: str) -> dict[str, Any]:
    if not _verify(state):
        raise ValueError("Invalid or expired sign-in state. Please try signing in again.")
    form = urllib.parse.urlencode({
        "code": code,
        "client_id": (os.getenv("GOOGLE_CLIENT_ID") or "").strip(),
        "client_secret": (os.getenv("GOOGLE_CLIENT_SECRET") or "").strip(),
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }).encode("utf-8")
    req = urllib.request.Request(GOOGLE_TOKEN_URL, data=form, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        tok = json.loads(resp.read().decode("utf-8"))
    access = tok.get("access_token")
    if not access:
        raise ValueError("Google sign-in did not return an access token.")
    ureq = urllib.request.Request(GOOGLE_USERINFO_URL, headers={"Authorization": f"Bearer {access}"})
    with urllib.request.urlopen(ureq, timeout=15) as resp:
        info = json.loads(resp.read().decode("utf-8"))
    email = (info.get("email") or "").strip().lower()
    if not email or not info.get("email_verified", True):
        raise ValueError("Google account email is missing or unverified.")
    allowed = allowed_emails()
    if allowed and email not in allowed:
        raise PermissionError(f"Access denied for {email}.")
    return {"email": email, "name": info.get("name") or email}
