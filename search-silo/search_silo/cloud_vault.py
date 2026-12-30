"""Cloud-native encrypted credential vault & browser popup OAuth manager.

Backed by Cloud SQL (`cloud_credentials` table in Store) and encrypted with
`cryptography.fernet.Fernet` (AES-128-CBC + HMAC-SHA256) keyed from dedicated
`VAULT_ENCRYPTION_KEY` (with read-only rotation fallback across
`VAULT_LEGACY_KEYS`, `VAULT_ENCRYPTION_KEY_PREV`, `SESSION_SECRET_KEY`, and `SEARCH_SILO_API_TOKEN`).
Zero local files or Windows DPAPI.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import math
import os
import secrets
import time
import urllib.parse
import urllib.request
from typing import Any

from . import auth
from .http import no_redirect_urlopen, validate_credential_endpoint_url
from .providers import bing as bing_mod
from .store import Store, is_postgres_dsn

logger = logging.getLogger(__name__)

ALLOWED_KEY_NAMES = {
    "BRAVE_SEARCH_API_KEY",
    "GOOGLE_API_KEY",
    "SERPER_API_KEY",
    "SERPAPI_KEY",
    "BING_WEBMASTER_API_KEY",
    "OPEN_PAGERANK_API_KEY",
    "DATAFORSEO_LOGIN",
    "DATAFORSEO_PASSWORD",
    "GOOGLE_ADS_DEVELOPER_TOKEN",
    "GOOGLE_ADS_CUSTOMER_ID",
    "GOOGLE_ADS_LOGIN_CUSTOMER_ID",
    "INDEXNOW_KEY",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "STATELESS_LLM_PROXY_API_KEY",
    "ALLOWED_GOOGLE_EMAILS",
}

SENSITIVE_DESTINATION_KEYS = frozenset({
    "STATELESS_LLM_PROXY_URL",
    "LANGFUSE_HOST",
    "LANGFUSE_BASE_URL",
    "LANGFLOW_URL",
    "OAUTH_BROKER_URL",
    "OAUTH_BROKER_BASE_URL",
})

_DEFAULT_TRUSTED_HOSTS: dict[str, set[str]] = {
    "STATELESS_LLM_PROXY_URL": {"stateless-llm-proxy-nrlzg5ezsa-uc.a.run.app"},
    "LANGFUSE_HOST": {"langfuse.com", "cloud.langfuse.com", "us.cloud.langfuse.com", "eu.cloud.langfuse.com"},
    "LANGFUSE_BASE_URL": {"langfuse.com", "cloud.langfuse.com", "us.cloud.langfuse.com", "eu.cloud.langfuse.com"},
    "OAUTH_BROKER_URL": {"project-collector-oauth-broker-lbrrkcqwvq-uc.a.run.app"},
    "OAUTH_BROKER_BASE_URL": {"project-collector-oauth-broker-lbrrkcqwvq-uc.a.run.app"},
}

_DEV_FALLBACK_KEY = "search-silo-dev-key"  # Local/unit-test only; production fails closed.
LAST_DECRYPT_ERRORS: list[dict[str, str]] = []

POPUP_SERVICES: dict[str, dict[str, str]] = {
    "webui_admin": {
        "family": "google",
        "scope": "openid email profile",
        "title": "Search Silo Studio (Gmail Admin)",
    },
    "google_search_console": {
        "family": "google",
        "scope": "https://www.googleapis.com/auth/webmasters.readonly",
        "title": "Google Search Console",
    },
    "google_ads": {
        "family": "google",
        "scope": "https://www.googleapis.com/auth/adwords",
        "title": "Google Ads Keyword Planner",
    },
    "bing": {
        "family": "bing",
        "scope": "webmaster.manage",
        "title": "Bing Webmaster Tools",
    },
}

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
GOOGLE_TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"
BING_AUTH_URL = "https://www.bing.com/webmasters/oauth/authorize"
BING_TOKEN_URL = "https://www.bing.com/webmasters/oauth/token"
DEFAULT_OAUTH_BROKER_URL = "https://project-collector-oauth-broker-lbrrkcqwvq-uc.a.run.app"


def _is_production() -> bool:
    return bool(
        (os.getenv("K_SERVICE") or os.getenv("CLOUD_RUN_JOB") or "").strip()
        or (os.getenv("SEARCH_SILO_ENV") or "").strip().lower() == "production"
    )


def _is_strict_vault() -> bool:
    strict = (os.getenv("SEARCH_SILO_STRICT_VAULT") or "").strip().lower() in ("1", "true", "yes", "on")
    return _is_production() or strict


def _allow_dev_vault() -> bool:
    if _is_strict_vault():
        return False
    return any(
        (os.getenv(var) or "").strip().lower() in ("1", "true", "yes")
        for var in (
            "SEARCH_SILO_ALLOW_DEV_VAULT",
            "SEARCH_SILO_ALLOW_INSECURE_DEV_KEY",
            "ALLOW_INSECURE_DEV_VAULT",
        )
    )


def _derive_key(secret: str) -> bytes:
    return hashlib.sha256(secret.encode("utf-8")).digest()


def _raw_secret() -> bytes:
    """Primary vault encryption key (dedicated VAULT_ENCRYPTION_KEY; fails closed in production/strict mode)."""
    vault_key = (os.getenv("VAULT_ENCRYPTION_KEY") or "").strip()
    if vault_key:
        if vault_key == _DEV_FALLBACK_KEY and (_is_strict_vault() or not _allow_dev_vault()):
            raise RuntimeError(
                "Insecure dev fallback key cannot be used as VAULT_ENCRYPTION_KEY without SEARCH_SILO_ALLOW_INSECURE_DEV_KEY=1."
            )
        return _derive_key(vault_key)
    if _is_strict_vault():
        raise RuntimeError(
            "VAULT_ENCRYPTION_KEY must be set in production/strict mode; refusing fallback key."
        )
    session_key = (os.getenv("SESSION_SECRET_KEY") or "").strip()
    if session_key:
        logger.warning(
            "VAULT_ENCRYPTION_KEY is not set; falling back to SESSION_SECRET_KEY for vault encryption."
        )
        return _derive_key(session_key)
    if _allow_dev_vault():
        sec = (os.getenv("SEARCH_SILO_API_TOKEN") or _DEV_FALLBACK_KEY).strip()
        logger.warning("VAULT_ENCRYPTION_KEY is not set; using explicit dev vault key fallback.")
        return _derive_key(sec)
    raise RuntimeError(
        "VAULT_ENCRYPTION_KEY (or SESSION_SECRET_KEY) must be set; refusing to encrypt without a dedicated key."
    )


def _decryption_keys() -> list[bytes]:
    """Candidate keys for decryption & rotation (VAULT_ENCRYPTION_KEY, VAULT_LEGACY_KEYS, VAULT_ENCRYPTION_KEY_PREV, VAULT_PREVIOUS_ENCRYPTION_KEY, VAULT_PREVIOUS_ENCRYPTION_KEYS, SESSION_SECRET_KEY, SEARCH_SILO_API_TOKEN)."""
    vault_key = (os.getenv("VAULT_ENCRYPTION_KEY") or "").strip()
    if _is_strict_vault():
        if not vault_key:
            raise RuntimeError(
                "VAULT_ENCRYPTION_KEY must be set in production/strict mode; refusing fallback key."
            )
        if vault_key == _DEV_FALLBACK_KEY:
            raise RuntimeError("Insecure dev fallback key cannot be used as VAULT_ENCRYPTION_KEY in production/strict mode.")

    candidates: list[bytes] = []
    for var in (
        "VAULT_ENCRYPTION_KEY",
        "VAULT_LEGACY_KEYS",
        "VAULT_ENCRYPTION_KEY_PREV",
        "VAULT_PREVIOUS_ENCRYPTION_KEY",
        "VAULT_PREVIOUS_ENCRYPTION_KEYS",
    ):
        raw = (os.getenv(var) or "").strip()
        parts = [raw] if var == "VAULT_ENCRYPTION_KEY" else raw.split(",")
        for part in parts:
            val = part.strip()
            if not val:
                continue
            if val == _DEV_FALLBACK_KEY and (_is_strict_vault() or not _allow_dev_vault()):
                continue
            k = _derive_key(val)
            if k not in candidates:
                candidates.append(k)
    for var in ("SESSION_SECRET_KEY", "SEARCH_SILO_API_TOKEN"):
        val = (os.getenv(var) or "").strip()
        if val and (val != _DEV_FALLBACK_KEY or _allow_dev_vault()):
            k = _derive_key(val)
            if k not in candidates:
                candidates.append(k)
    if _allow_dev_vault():
        dk = _derive_key(_DEV_FALLBACK_KEY)
        if dk not in candidates:
            candidates.append(dk)
    if not candidates:
        raise RuntimeError(
            "VAULT_ENCRYPTION_KEY (or SESSION_SECRET_KEY) must be set to decrypt vault credentials."
        )
    return candidates


def _signing_secret() -> bytes:
    """Separate HMAC key for OAuth state signing (prefers SESSION_SECRET_KEY over encryption key)."""
    sec = (
        os.getenv("OAUTH_STATE_SIGNING_KEY")
        or os.getenv("SESSION_SECRET_KEY")
        or os.getenv("VAULT_ENCRYPTION_KEY")
        or ""
    ).strip()
    if not sec:
        if _is_strict_vault() or not _allow_dev_vault():
            raise RuntimeError("SESSION_SECRET_KEY or VAULT_ENCRYPTION_KEY must be set for OAuth state signing.")
        sec = (os.getenv("SEARCH_SILO_API_TOKEN") or _DEV_FALLBACK_KEY).strip()
    return _derive_key(sec)


def _record_decrypt_error(section: str, name: str, exc: Exception) -> None:
    logger.error("Failed to decrypt vault credential %s/%s: %s", section, name, type(exc).__name__)
    LAST_DECRYPT_ERRORS.append({"section": section, "name": name, "error": type(exc).__name__})
    if len(LAST_DECRYPT_ERRORS) > 50:
        del LAST_DECRYPT_ERRORS[:-50]


def last_decrypt_errors() -> list[dict[str, str]]:
    return list(LAST_DECRYPT_ERRORS)


_KEY_TRUSTED_HOST_ENVS: dict[str, tuple[str, ...]] = {
    "STATELESS_LLM_PROXY_URL": ("ALLOWED_EGRESS_HOSTS", "ALLOWED_CREDENTIAL_HOSTS", "TRUSTED_PROXY_HOSTS", "TRUSTED_LLM_PROXY_HOSTS", "STATELESS_LLM_ALLOWED_HOSTS"),
    "LANGFUSE_HOST": ("ALLOWED_EGRESS_HOSTS", "ALLOWED_CREDENTIAL_HOSTS", "TRUSTED_PROXY_HOSTS", "TRUSTED_LANGFUSE_HOSTS", "LANGFUSE_ALLOWED_HOSTS"),
    "LANGFUSE_BASE_URL": ("ALLOWED_EGRESS_HOSTS", "ALLOWED_CREDENTIAL_HOSTS", "TRUSTED_PROXY_HOSTS", "TRUSTED_LANGFUSE_HOSTS", "LANGFUSE_ALLOWED_HOSTS"),
    "LANGFLOW_URL": ("ALLOWED_EGRESS_HOSTS", "ALLOWED_CREDENTIAL_HOSTS", "TRUSTED_PROXY_HOSTS", "TRUSTED_LANGFLOW_HOSTS", "LANGFLOW_ALLOWED_HOSTS"),
    "OAUTH_BROKER_URL": ("ALLOWED_EGRESS_HOSTS", "ALLOWED_CREDENTIAL_HOSTS", "TRUSTED_PROXY_HOSTS", "TRUSTED_OAUTH_BROKER_HOSTS"),
    "OAUTH_BROKER_BASE_URL": ("ALLOWED_EGRESS_HOSTS", "ALLOWED_CREDENTIAL_HOSTS", "TRUSTED_PROXY_HOSTS", "TRUSTED_OAUTH_BROKER_HOSTS"),
}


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


def _safe_finite_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return num if math.isfinite(num) else None


def parse_trusted_proxy_hosts(
    raw: str | None = None,
    env_vars: tuple[str, ...] = ("ALLOWED_EGRESS_HOSTS", "ALLOWED_CREDENTIAL_HOSTS", "TRUSTED_PROXY_HOSTS"),
) -> set[str]:
    """Parse trusted host env var(s) into a normalized set of hostnames / host:port values."""
    src = raw if raw is not None else ",".join((os.getenv(v) or "") for v in env_vars)
    if not isinstance(src, str):
        return set()
    hosts: set[str] = set()
    for part in src.split(","):
        item = part.strip().lower()
        if not item or item == "*" or any(c.isspace() for c in item) or "@" in item:
            continue
        if "://" in item:
            parsed = _safe_urlsplit(item)
            if parsed is None:
                continue
            netloc = (parsed.netloc or "").lower()
        else:
            netloc = item.split("/", 1)[0].strip().lower()
        if netloc and netloc != "*" and "@" not in netloc:
            hosts.add(netloc)
    return hosts


def _host_matches_allowlist(netloc: str, hostname: str, allowlist: set[str]) -> bool:
    if netloc in allowlist:
        return True
    for entry in allowlist:
        if ":" in entry:
            continue
        if entry == hostname:
            return True
        if entry.startswith("*.") and len(entry) > 2:
            dom = entry[2:]
            if "." in dom and hostname.endswith("." + dom) and len(hostname) > len(dom) + 1:
                return True
    return False


def validate_trusted_destination_url(key_name: str, url: str) -> str:
    """Validate that a sensitive destination URL is https and explicitly allowlisted."""
    if not isinstance(url, str):
        raise ValueError(f"{key_name}: Invalid destination URL")
    clean = url.strip()
    env_vars = _KEY_TRUSTED_HOST_ENVS.get(key_name, ("ALLOWED_EGRESS_HOSTS", "TRUSTED_PROXY_HOSTS"))
    trusted = parse_trusted_proxy_hosts(env_vars=env_vars)
    trusted.update(_DEFAULT_TRUSTED_HOSTS.get(key_name, set()))

    suffixes: list[str] = [".a.run.app", ".run.app"]
    if key_name in ("LANGFUSE_HOST", "LANGFUSE_BASE_URL"):
        suffixes.append(".cloud.langfuse.com")
    for entry in list(trusted):
        if entry.startswith("*.") and len(entry) > 2:
            suffixes.append(entry[1:])
            trusted.discard(entry)

    env_candidates = [os.getenv(key_name) or ""]
    if key_name == "OAUTH_BROKER_URL":
        env_candidates.append(os.getenv("OAUTH_BROKER_BASE_URL") or "")
    elif key_name == "LANGFUSE_HOST":
        env_candidates.append(os.getenv("LANGFUSE_BASE_URL") or "")

    for ev in env_candidates:
        ev = ev.strip()
        if not ev:
            continue
        ep = _safe_urlsplit(ev)
        if ep is not None and ep.netloc and ep.username is None and ep.password is None:
            trusted.add(ep.netloc.lower())

    if not isinstance(url, str) or not clean:
        raise ValueError(f"{key_name}: Invalid destination URL")
    parsed_clean = _safe_urlsplit(clean)
    if parsed_clean is None:
        raise ValueError(f"{key_name}: Malformed destination URL")
    host = (parsed_clean.hostname or "").lower().rstrip(".")
    if host in ("run.app", "a.run.app"):
        raise ValueError(f"{key_name}: Untrusted bare suffix host rejected: '{host}'")

    try:
        return validate_credential_endpoint_url(
            clean,
            allowed_hosts=trusted,
            allow_host_suffixes=tuple(dict.fromkeys(suffixes)),
            allow_localhost_http=(not _is_production()),
        )
    except ValueError as exc:
        raise ValueError(f"{key_name}: {exc}") from None


def encrypt_value(data: Any) -> str:
    raw = json.dumps(data, separators=(",", ":"), allow_nan=False).encode("utf-8")
    key_bytes = _raw_secret()
    try:
        from cryptography.fernet import Fernet  # type: ignore
        fkey = base64.urlsafe_b64encode(key_bytes)
        return "fernet:" + Fernet(fkey).encrypt(raw).decode("ascii")
    except ImportError:
        nonce = secrets.token_bytes(16)
        stream = b"".join(
            hashlib.sha256(key_bytes + nonce + i.to_bytes(4, "big")).digest()
            for i in range((len(raw) // 32) + 1)
        )[: len(raw)]
        xored = bytes(a ^ b for a, b in zip(raw, stream))
        mac = hmac.new(key_bytes, nonce + xored, hashlib.sha256).digest()
        return "std:" + base64.urlsafe_b64encode(nonce + mac + xored).decode("ascii")


def _decrypt_with_key(token: str, key_bytes: bytes) -> Any:
    if token.startswith("fernet:"):
        from cryptography.fernet import Fernet  # type: ignore
        fkey = base64.urlsafe_b64encode(key_bytes)
        plain = Fernet(fkey).decrypt(token[7:].encode("ascii"))
        return json.loads(plain.decode("utf-8"))
    if token.startswith("std:"):
        blob = base64.urlsafe_b64decode(token[4:].encode("ascii"))
        nonce, mac, xored = blob[:16], blob[16:48], blob[48:]
        expected = hmac.new(key_bytes, nonce + xored, hashlib.sha256).digest()
        if not hmac.compare_digest(mac, expected):
            raise ValueError("Invalid credential MAC")
        stream = b"".join(
            hashlib.sha256(key_bytes + nonce + i.to_bytes(4, "big")).digest()
            for i in range((len(xored) // 32) + 1)
        )[: len(xored)]
        plain = bytes(a ^ b for a, b in zip(xored, stream))
        return json.loads(plain.decode("utf-8"))
    raise ValueError("Unrecognized encrypted credential prefix")


def decrypt_value(token: str) -> Any:
    if not isinstance(token, str) or not token.startswith(("fernet:", "std:")):
        logger.error("Unrecognized encrypted credential prefix")
        raise ValueError("Unrecognized encrypted credential prefix")
    last_exc: Exception | None = None
    for idx, key_bytes in enumerate(_decryption_keys()):
        try:
            val = _decrypt_with_key(token, key_bytes)
            if idx > 0:
                logger.warning("Decrypted vault credential using read-only rotation/legacy fallback key.")
            return val
        except Exception as exc:
            last_exc = exc
    logger.error("Vault credential decryption failed (%s)", type(last_exc).__name__ if last_exc else "Unknown")
    raise last_exc or ValueError("Credential decryption failed")


def put_secret(store: Store, section: str, name: str, value: Any) -> None:
    store.put_cloud_credential(section, name, encrypt_value(value))


def get_secret(store: Store, section: str, name: str, *, raise_on_error: bool = False) -> Any:
    raw = store.get_cloud_credential(section, name)
    if not raw:
        return None
    try:
        return decrypt_value(raw)
    except RuntimeError:
        raise
    except Exception as exc:
        _record_decrypt_error(section, name, exc)
        if raise_on_error:
            raise
        return None


def list_secret_names(store: Store, section: str) -> list[str]:
    return sorted(store.list_cloud_credentials(section).keys())


def save_api_keys(store: Store, keys: dict[str, str]) -> list[str]:
    saved: list[str] = []
    for k, v in keys.items():
        name = k.strip().upper()
        val = (v or "").strip()
        if name in SENSITIVE_DESTINATION_KEYS:
            raise ValueError(f"{name} cannot be mutated via vault keys; configure endpoint URLs via trusted environment config.")
        if name not in ALLOWED_KEY_NAMES:
            continue
        if val:
            put_secret(store, "keys", name, val)
            os.environ[name] = val
            saved.append(name)
        else:
            had_vault_entry = store.get_cloud_credential("keys", name) is not None
            store.delete_cloud_credential("keys", name)
            if had_vault_entry:
                os.environ.pop(name, None)
    return sorted(saved)


def sync_cloud_credentials_to_env(store: Store, *, strict: bool = False) -> list[str]:
    """Load all Cloud SQL stored API keys into os.environ and wire OAuth token sources."""
    loaded: list[str] = []
    for name, cipher in store.list_cloud_credentials("keys").items():
        if name in SENSITIVE_DESTINATION_KEYS or name not in ALLOWED_KEY_NAMES:
            continue
        try:
            val = decrypt_value(cipher)
        except RuntimeError:
            raise
        except Exception as exc:
            _record_decrypt_error("keys", name, exc)
            if strict:
                raise
            continue
        if isinstance(val, str) and val.strip():
            clean_val = val.strip()
            if name in SENSITIVE_DESTINATION_KEYS:
                try:
                    clean_val = validate_trusted_destination_url(name, clean_val)
                except ValueError as exc:
                    logger.warning("Ignoring untrusted stored destination URL for %s: %s", name, exc)
                    continue
            os.environ[name] = clean_val
            loaded.append(name)
    install_token_sources()
    return sorted(loaded)


def oauth_client_for(store: Store, family: str) -> dict[str, str] | None:
    saved = get_secret(store, "oauth_clients", family)
    if isinstance(saved, dict) and saved.get("client_id") and saved.get("client_secret"):
        return {"client_id": str(saved["client_id"]).strip(), "client_secret": str(saved["client_secret"]).strip(), "source": "cloud_sql"}
    if family == "google":
        cid = (os.getenv("GOOGLE_CLIENT_ID") or "").strip()
        csec = (os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()
        if cid and csec:
            return {"client_id": cid, "client_secret": csec, "source": "env"}
    elif family == "bing":
        cid = (os.getenv("BING_CLIENT_ID") or os.getenv("MS_CLIENT_ID") or "").strip()
        csec = (os.getenv("BING_CLIENT_SECRET") or os.getenv("MS_CLIENT_SECRET") or "").strip()
        if cid and csec:
            return {"client_id": cid, "client_secret": csec, "source": "env"}
    return None


def save_oauth_client(store: Store, family: str, client_id: str, client_secret: str) -> None:
    if family not in ("google", "bing"):
        raise ValueError("family must be 'google' or 'bing'")
    cid, csec = client_id.strip(), client_secret.strip()
    if not cid or not csec:
        raise ValueError("Both client_id and client_secret are required.")
    put_secret(store, "oauth_clients", family, {"client_id": cid, "client_secret": csec})


def _sign_state(payload: dict[str, Any]) -> str:
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":"), allow_nan=False).encode("utf-8")).decode("ascii")
    sig = hmac.new(_signing_secret(), body.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def _verify_state(state: str) -> dict[str, Any]:
    if not isinstance(state, str) or not state or "." not in state:
        raise ValueError("Invalid OAuth state")
    body, sig = state.rsplit(".", 1)
    expected = hmac.new(_signing_secret(), body.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        raise ValueError("OAuth state signature mismatch")
    pad = "=" * (-len(body) % 4)
    try:
        data = json.loads(base64.urlsafe_b64decode(body + pad).decode("utf-8"))
    except Exception:
        raise ValueError("Invalid OAuth state") from None
    exp = _safe_finite_number(data.get("exp")) if isinstance(data, dict) else None
    if not isinstance(data, dict) or exp is None or exp < time.time():
        raise ValueError("OAuth sign-in window expired; please try again.")
    return data


def _broker_signing_key() -> bytes:
    return (os.getenv("SESSION_SECRET_KEY") or "").strip().encode("utf-8")


def _sign_broker_state(payload: dict[str, Any]) -> str:
    body = dict(payload)
    body["exp"] = int(time.time()) + 900
    raw = base64.urlsafe_b64encode(json.dumps(body, allow_nan=False).encode("utf-8")).decode("utf-8")
    sig = hmac.new(_broker_signing_key(), raw.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def start_popup_oauth(store: Store, service: str, redirect_uri: str, public_base_url: str = "") -> str:
    if service not in POPUP_SERVICES:
        raise ValueError(f"Unsupported popup OAuth service: {service}")
    spec = POPUP_SERVICES[service]
    family = spec["family"]
    client = oauth_client_for(store, family)
    if not client:
        raise ValueError(f"OAuth client for {family} is not configured yet. Save Client ID & Secret in Connections first.")
    if family == "google":
        gcp_proj = (os.getenv("GCP_PROJECT") or os.getenv("GOOGLE_CLOUD_PROJECT") or "").strip()
        if "OAUTH_BROKER_BASE_URL" in os.environ or "OAUTH_BROKER_URL" in os.environ:
            broker_base = (os.getenv("OAUTH_BROKER_BASE_URL") or os.getenv("OAUTH_BROKER_URL") or "").strip().rstrip("/")
        elif _is_production() or (gcp_proj and gcp_proj != "leadenrich-a2b9d"):
            broker_base = ""
        else:
            broker_base = DEFAULT_OAUTH_BROKER_URL
        if broker_base:
            broker_hosts = parse_trusted_proxy_hosts(
                env_vars=("ALLOWED_CREDENTIAL_HOSTS", "TRUSTED_PROXY_HOSTS", "TRUSTED_OAUTH_BROKER_HOSTS")
            )
            if broker_base == DEFAULT_OAUTH_BROKER_URL:
                p_def = _safe_urlsplit(DEFAULT_OAUTH_BROKER_URL)
                if p_def is not None and p_def.netloc:
                    broker_hosts.add(p_def.netloc.lower())
            else:
                p_brk = _safe_urlsplit(broker_base)
                if p_brk is None:
                    raise ValueError("Malformed OAUTH_BROKER_BASE_URL")
                if p_brk.netloc:
                    broker_hosts.add(p_brk.netloc.lower())
            broker_base = validate_credential_endpoint_url(
                broker_base,
                allowed_hosts=broker_hosts,
                allow_localhost_http=(not _is_production()),
            )
        use_broker = (
            client.get("source") == "env"
            and bool(broker_base)
            and bool(public_base_url)
            and bool(_broker_signing_key())
        )
        if use_broker:
            broker_base = validate_trusted_destination_url("OAUTH_BROKER_BASE_URL", broker_base)
            eff_redirect = f"{broker_base}/oauth/google/callback"
            return_url = f"{public_base_url.rstrip('/')}/oauth/receive"
            state = _sign_broker_state({
                "port": 8080,
                "mode": "user",
                "provider": "google",
                "region": "EMEA",
                "return_url": return_url,
            })
        else:
            eff_redirect = redirect_uri
            state = _sign_state({"service": service, "family": family, "nonce": secrets.token_urlsafe(10), "exp": int(time.time()) + 600})
        params = {
            "client_id": client["client_id"],
            "redirect_uri": eff_redirect,
            "response_type": "code",
            "scope": spec["scope"],
            "state": state,
            "access_type": "offline",
            "prompt": "select_account" if service == "webui_admin" else "select_account consent",
        }
        return GOOGLE_AUTH_URL + "?" + urllib.parse.urlencode(params)
    state = _sign_state({"service": service, "family": family, "nonce": secrets.token_urlsafe(10), "exp": int(time.time()) + 600})
    params = {
        "client_id": client["client_id"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": spec["scope"],
        "state": state,
    }
    return BING_AUTH_URL + "?" + urllib.parse.urlencode(params)


def finish_broker_oauth(store: Store, service: str, encoded_payload: str) -> dict[str, Any]:
    if service not in POPUP_SERVICES:
        raise ValueError(f"Unsupported popup OAuth service: {service}")
    if not isinstance(encoded_payload, str) or not encoded_payload:
        raise ValueError("Missing broker OAuth payload")
    pad = "=" * (-len(encoded_payload) % 4)
    try:
        tok = json.loads(base64.urlsafe_b64decode(encoded_payload + pad).decode("utf-8"))
    except Exception:
        raise ValueError("Invalid broker OAuth payload") from None
    if not isinstance(tok, dict):
        raise ValueError("Invalid broker OAuth payload")
    raw_access = tok.get("access_token")
    access = raw_access.strip() if isinstance(raw_access, str) else ""
    if not access:
        raise ValueError("OAuth broker did not return an access_token")

    spec = POPUP_SERVICES[service]
    family = spec["family"]
    if family == "google" and service == "webui_admin":
        ureq = urllib.request.Request(GOOGLE_USERINFO_URL, headers={"Authorization": f"Bearer {access}"})
        with no_redirect_urlopen(ureq, timeout=15) as uresp:
            uinfo = json.loads(uresp.read().decode("utf-8"))
        email = (uinfo.get("email") or "").strip().lower() if isinstance(uinfo, dict) else ""
        if not email:
            raise ValueError("Google userinfo did not return a verified email address")
        return {"service": service, "email": email, "name": (uinfo.get("name") if isinstance(uinfo, dict) else None) or email}

    if family == "google":
        treq = urllib.request.Request(f"{GOOGLE_TOKENINFO_URL}?access_token={urllib.parse.quote(access)}")
        with no_redirect_urlopen(treq, timeout=15) as tresp:
            _ = json.loads(tresp.read().decode("utf-8"))

    existing = get_secret(store, "oauth_tokens", service) or {}
    raw_refresh = tok.get("refresh_token")
    refresh = (raw_refresh.strip() if isinstance(raw_refresh, str) else "") or existing.get("refresh_token")
    raw_exp = _safe_finite_number(tok.get("expires_at"))
    expires_at = int(raw_exp) if raw_exp is not None and raw_exp > 0 else (int(time.time()) + 3400)
    record = {
        "access_token": access,
        "refresh_token": refresh,
        "expires_at": expires_at,
        "scope": spec["scope"],
        "family": family,
    }
    put_secret(store, "oauth_tokens", service, record)
    install_token_sources()
    return {"service": service, "connected": True, "has_refresh_token": bool(refresh)}


def finish_popup_oauth(store: Store, family: str, code: str, state: str, redirect_uri: str) -> dict[str, Any]:
    st = _verify_state(state)
    if st.get("family") != family:
        raise ValueError("OAuth callback family mismatch")
    service = st["service"]
    client = oauth_client_for(store, family)
    if not client:
        raise ValueError(f"OAuth client for {family} is missing")
    token_url = GOOGLE_TOKEN_URL if family == "google" else BING_TOKEN_URL
    form = urllib.parse.urlencode({
        "code": code,
        "client_id": client["client_id"],
        "client_secret": client["client_secret"],
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }).encode("utf-8")
    req = urllib.request.Request(token_url, data=form, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with no_redirect_urlopen(req, timeout=20) as resp:
        tok = json.loads(resp.read().decode("utf-8"))
    access = tok.get("access_token")
    if not access:
        raise ValueError("OAuth provider did not return an access_token")

    email = ""
    if family == "google" and service == "webui_admin":
        ureq = urllib.request.Request(GOOGLE_USERINFO_URL, headers={"Authorization": f"Bearer {access}"})
        with no_redirect_urlopen(ureq, timeout=15) as uresp:
            uinfo = json.loads(uresp.read().decode("utf-8"))
        email = (uinfo.get("email") or "").strip().lower()
        return {"service": service, "email": email, "name": uinfo.get("name") or email}

    existing = get_secret(store, "oauth_tokens", service) or {}
    refresh = tok.get("refresh_token") or existing.get("refresh_token")
    record = {
        "access_token": access,
        "refresh_token": refresh,
        "expires_at": int(time.time()) + int(tok.get("expires_in") or 3500) - 60,
        "scope": POPUP_SERVICES[service]["scope"],
        "family": family,
    }
    put_secret(store, "oauth_tokens", service, record)
    install_token_sources()
    return {"service": service, "connected": True, "has_refresh_token": bool(refresh)}


def _refresh_oauth_record(store: Store, service: str) -> str | None:
    rec = get_secret(store, "oauth_tokens", service)
    if not isinstance(rec, dict):
        return None
    if rec.get("access_token") and rec.get("expires_at", 0) > time.time():
        return str(rec["access_token"])
    refresh = rec.get("refresh_token")
    family = rec.get("family") or POPUP_SERVICES.get(service, {}).get("family")
    if not refresh or not family:
        return None
    client = oauth_client_for(store, family)
    if not client:
        return None
    token_url = GOOGLE_TOKEN_URL if family == "google" else BING_TOKEN_URL
    form = urllib.parse.urlencode({
        "refresh_token": refresh,
        "client_id": client["client_id"],
        "client_secret": client["client_secret"],
        "grant_type": "refresh_token",
    }).encode("utf-8")
    req = urllib.request.Request(token_url, data=form, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with no_redirect_urlopen(req, timeout=15) as resp:
            tok = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None
    access = tok.get("access_token")
    if not access:
        return None
    rec["access_token"] = access
    if tok.get("refresh_token"):
        rec["refresh_token"] = tok["refresh_token"]
    rec["expires_at"] = int(time.time()) + int(tok.get("expires_in") or 3500) - 60
    put_secret(store, "oauth_tokens", service, rec)
    return str(access)


def _open_existing_vault_store() -> Store | None:
    target = (os.getenv("SEARCH_SILO_DB") or "").strip() or (os.getenv("DATABASE_URL") or "").strip()
    if is_postgres_dsn(target):
        return Store(target)
    if target and os.path.exists(target):
        return Store(target)
    return None


def _cloud_google_token_source(scopes: list[str]) -> str | None:
    wanted = " ".join(scopes)
    svc = None
    if "webmasters" in wanted:
        svc = "google_search_console"
    elif "adwords" in wanted:
        svc = "google_ads"
    if not svc:
        return None
    store = _open_existing_vault_store()
    if store is None:
        return None
    try:
        return _refresh_oauth_record(store, svc)
    finally:
        store.close()


def _cloud_bing_token_source() -> str | None:
    store = _open_existing_vault_store()
    if store is None:
        return None
    try:
        return _refresh_oauth_record(store, "bing")
    finally:
        store.close()


def install_token_sources() -> None:
    if _cloud_google_token_source not in auth.TOKEN_SOURCES:
        auth.TOKEN_SOURCES.insert(0, _cloud_google_token_source)
    bing_mod.TOKEN_SOURCE = _cloud_bing_token_source
