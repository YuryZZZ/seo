"""Browser sign-in (OAuth 2.0 authorization code) for Google and Bing Webmaster Tools.

Google: a "Desktop app" client, loopback redirect and PKCE (developers.google.com OAuth2InstalledApp).
  Incremental authorization is not available to desktop apps, so Search Console and Google Ads are
  separate sign-ins, each with only the scope it needs.
Bing: a client registered under Bing Webmaster Tools > Settings > API access > OAuth client
  (learn.microsoft.com/bingwebmaster/oauth2). Its redirect address must match exactly.

Tokens live in the vault. No function returns a refresh token or puts a token in an error."""
from __future__ import annotations

import base64
import hashlib
import json
import math
import secrets
import threading
import time
import urllib.parse
from typing import Any

from . import http
from .auth import GSC_SCOPE
from .errors import NotConfigured, ProviderError
from .vault import Vault

GOOGLE_ADS_SCOPE = "https://www.googleapis.com/auth/adwords"
GOOGLE_REVOKE = "https://oauth2.googleapis.com/revoke"
FLOW_SECONDS = 600
KINDS: dict[str, dict[str, Any]] = {
    "google_search_console": {"family": "google", "scope": GSC_SCOPE},
    "google_ads": {"family": "google", "scope": GOOGLE_ADS_SCOPE},
    "bing": {"family": "bing", "scope": "Webmaster.read"},
}
ENDPOINTS = {
    "google": ("https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token"),
    "bing": ("https://www.bing.com/webmasters/oauth/authorize", "https://www.bing.com/webmasters/oauth/token"),
}


def _safe_positive_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    try:
        num = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return num if num > 0 else None


def parse_google_client(text: str) -> dict[str, str]:
    """Read the JSON file Google offers when a Desktop client is created."""
    if not isinstance(text, str):
        raise ValueError("This is not the JSON file from Google.")
    try:
        data = json.loads(text)
    except ValueError:
        raise ValueError("This is not the JSON file from Google.") from None
    if isinstance(data, dict) and "web" in data:
        raise ValueError("This client is for a website. Create one of type 'Desktop app' and use its file.")
    inner = data.get("installed") if isinstance(data, dict) else None
    if not isinstance(inner, dict) or not str(inner.get("client_id", "")).endswith(".apps.googleusercontent.com"):
        raise ValueError("This is not a Google 'Desktop app' client file.")
    return {"client_id": str(inner["client_id"]), "client_secret": str(inner.get("client_secret", "")),
            "project_id": str(inner.get("project_id", ""))}


def _post_form(provider: str, url: str, form: dict[str, str]) -> dict[str, Any]:
    body = urllib.parse.urlencode(form).encode()
    headers = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
    try:
        status, raw = http.TRANSPORT("POST", url, headers, body, 30.0)
    except Exception as exc:
        raise ProviderError(provider, None, f"could not reach the sign-in server ({type(exc).__name__})") from None
    try:
        data = json.loads(raw.decode("utf-8", "replace")) if raw else {}
    except ValueError:
        data = {}
    if not 200 <= status < 300:
        code = str(data.get("error", "")) if isinstance(data, dict) else ""
        text = str(data.get("error_description", "")) if isinstance(data, dict) else ""
        raise ProviderError(provider, status, http.redact(f"{code} {text}".strip()[:200]) or "sign-in failed")
    return data if isinstance(data, dict) else {}


class OAuth:
    def __init__(self, vault: Vault, now=time.time) -> None:
        self.vault = vault
        self.now = now
        self._flows: dict[str, dict[str, Any]] = {}
        self._access: dict[str, tuple[str, float]] = {}
        self._lock = threading.RLock()

    # ---- clients
    def client(self, family: str) -> dict[str, str] | None:
        value = self.vault.get("clients", family)
        return value if isinstance(value, dict) and value.get("client_id") else None

    def set_client(self, family: str, value: dict[str, str]) -> None:
        old = self.client(family)
        self.vault.put("clients", {family: value})
        if old and old.get("client_id") != value.get("client_id"):
            for kind, spec in KINDS.items():      # tokens belong to the client that issued them
                if spec["family"] == family:
                    self.forget(kind)

    # ---- sign-in
    def start(self, kind: str, redirect_uri: str) -> str:
        spec = KINDS.get(kind)
        if not spec:
            raise ValueError("This service has no browser sign-in.")
        client = self.client(spec["family"])
        if not client:
            raise NotConfigured(kind, ["OAuth client"])
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
        with self._lock:
            cutoff = self.now() - FLOW_SECONDS
            self._flows = {s: f for s, f in self._flows.items() if f["at"] > cutoff and f["kind"] != kind}
            self._flows[state] = {"kind": kind, "verifier": verifier, "redirect_uri": redirect_uri, "at": self.now()}
        params = {"response_type": "code", "client_id": client["client_id"], "redirect_uri": redirect_uri,
                  "scope": spec["scope"], "state": state}
        if spec["family"] == "google":
            digest = hashlib.sha256(verifier.encode()).digest()
            params.update(code_challenge=base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
                          code_challenge_method="S256", access_type="offline", prompt="consent select_account")
        return ENDPOINTS[spec["family"]][0] + "?" + urllib.parse.urlencode(params)

    def finish(self, family: str, query: dict[str, str]) -> str:
        """Handle the redirect. Returns the connected kind; raises ValueError or ProviderError."""
        raw_state = query.get("state", "") if isinstance(query, dict) else ""
        state = raw_state if isinstance(raw_state, str) else ""
        with self._lock:
            flow = self._flows.pop(state, None)
        if not flow or self.now() - flow["at"] > FLOW_SECONDS or KINDS[flow["kind"]]["family"] != family:
            raise ValueError("This sign-in has expired or was not started here. Start again from the app.")
        kind = flow["kind"]
        if query.get("error"):
            err_val = str(query["error"])
            raise ValueError("Access was not granted." if err_val == "access_denied"
                             else f"The sign-in server refused: {err_val[:80]}")
        if not isinstance(query.get("code"), str) or not query.get("code"):
            raise ValueError("The sign-in server sent no code. Start again from the app.")
        client = self.client(family) or {}
        form = {"grant_type": "authorization_code", "code": query["code"], "client_id": client.get("client_id", ""),
                "redirect_uri": flow["redirect_uri"]}
        if client.get("client_secret"):
            form["client_secret"] = client["client_secret"]
        if family == "google":
            form["code_verifier"] = flow["verifier"]
        data = _post_form(kind, ENDPOINTS[family][1], form)
        wanted = KINDS[kind]["scope"]
        if family == "google" and wanted not in str(data.get("scope", "")).split():
            raise ValueError("The permission box was left unticked. Sign in again and tick it.")
        refresh, access = data.get("refresh_token"), data.get("access_token")
        if not isinstance(refresh, str) or not refresh or not isinstance(access, str) or not access:
            raise ProviderError(kind, None, "the sign-in server returned no lasting access")
        saved: dict[str, Any] = {"refresh_token": refresh, "connected_at": int(self.now())}
        if data.get("refresh_token_expires_in") is not None:
            lifetime = _safe_positive_int(data["refresh_token_expires_in"])
            if lifetime is None:
                raise ProviderError(kind, None, "the sign-in server returned an invalid token lifetime")
            saved["expires_at"] = int(self.now() + lifetime)
        self._remember(kind, data)
        self.vault.put("tokens", {kind: saved})
        return kind

    def _remember(self, kind: str, data: dict[str, Any]) -> str:
        access = data.get("access_token")
        if not isinstance(access, str) or not access:
            raise ProviderError(kind, None, "the sign-in server returned no access token")
        expires_in = _safe_positive_int(data.get("expires_in"))
        if expires_in is None:
            expires_in = 3600
        with self._lock:
            self._access[kind] = (access, self.now() + expires_in - 120)
        return access

    # ---- use
    def info(self, kind: str) -> dict[str, Any] | None:
        if kind not in KINDS:
            return None
        saved = self.vault.get("tokens", kind)
        if not isinstance(saved, dict):
            return None
        refresh = saved.get("refresh_token")
        if not isinstance(refresh, str) or not refresh:
            return None
        return {"connected_at": saved.get("connected_at"), "expires_at": saved.get("expires_at"),
                "broken": bool(saved.get("broken"))}

    def token(self, kind: str) -> str | None:
        """A valid access token, refreshed when needed. None when not signed in."""
        spec = KINDS.get(kind)
        if not spec:
            return None
        with self._lock:
            cached = self._access.get(kind)
            if cached and cached[1] > self.now():
                return cached[0]
            saved = self.vault.get("tokens", kind)
            client = self.client(spec["family"])
            refresh = saved.get("refresh_token") if isinstance(saved, dict) else None
            if not isinstance(refresh, str) or not refresh or not client:
                return None
            form = {"grant_type": "refresh_token", "refresh_token": refresh,
                    "client_id": client["client_id"]}
            if client.get("client_secret"):
                form["client_secret"] = client["client_secret"]
            try:
                data = _post_form(kind, ENDPOINTS[spec["family"]][1], form)
            except ProviderError as exc:
                if exc.status in (400, 401):
                    self.vault.put("tokens", {kind: {**saved, "broken": True}})
                    raise NotConfigured(kind, ["the sign-in has expired or was revoked; sign in again"]) from None
                raise
            access = data.get("access_token")
            if not isinstance(access, str) or not access:
                raise ProviderError(kind, None, "the sign-in server returned no access token")
            new_refresh = data.get("refresh_token")
            if isinstance(new_refresh, str) and new_refresh and new_refresh != refresh:
                self.vault.put("tokens", {kind: {**saved, "refresh_token": new_refresh}})
            return self._remember(kind, data)

    def forget(self, kind: str) -> None:
        with self._lock:
            self._access.pop(kind, None)
            self.vault.drop("tokens", [kind])

    def disconnect(self, kind: str) -> bool:
        """Revoke at Google where possible, then delete locally. Returns whether it was revoked remotely."""
        spec = KINDS.get(kind)
        saved = self.vault.get("tokens", kind)
        refresh = saved.get("refresh_token") if isinstance(saved, dict) else None
        revoked = False
        if spec and spec["family"] == "google" and isinstance(refresh, str) and refresh:
            try:
                _post_form(kind, GOOGLE_REVOKE, {"token": refresh})
                revoked = True
            except ProviderError:
                pass
        self.forget(kind)
        return revoked

    def google_source(self, scopes: list[str]) -> str | None:
        """For auth.TOKEN_SOURCES."""
        for kind, spec in KINDS.items():
            if spec["family"] == "google" and list(scopes) == [spec["scope"]]:
                return self.token(kind)
        return None
