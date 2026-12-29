"""Prompt-approval status check for the generation path (review gap W14).

The generation path must be able to consult five-agent prompt-approval status
without ever crashing a request when Langfuse or the repo manifest is
unavailable. By default this check is **advisory** (`strict=False`): it reports
the status but never blocks generation. Explicit opt-in strict mode
(`PROMPT_APPROVAL_STRICT=1` / `true` / `yes` / `on`, or `strict=True`) blocks
whenever approval cannot be confirmed.

Lookup order:
1. Live Langfuse Prompt API (`GET /api/public/v2/prompts/<name>?label=<label>`)
   when `LANGFUSE_HOST` (or `LANGFUSE_BASE_URL`) and API keys are configured
   and the host passes `langfuse_tracer.validate_langfuse_url`. Uses no-redirect
   HTTP with a short bounded timeout and aborts remaining live calls on fatal
   transport/auth errors.
2. Repo manifest
   `waterfall-content-os/waterfall-content-os/data/imports/enterprise_v2/langfuse_5agent_prompt_approval_manifest.json`
   (override with `PROMPT_APPROVAL_MANIFEST` or `WATERFALL_PROMPT_APPROVAL_MANIFEST`).
3. Safe fallback: `source="unconfigured"`, never raises, zero network calls when
   nothing is configured or the configured host is rejected.

No secrets are ever returned, logged, or embedded in error summaries.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from . import http as _http
from . import langfuse_tracer

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST_PATH = (
    _REPO_ROOT
    / "waterfall-content-os"
    / "waterfall-content-os"
    / "data"
    / "imports"
    / "enterprise_v2"
    / "langfuse_5agent_prompt_approval_manifest.json"
)
DEFAULT_REQUIRED_LABEL = "production"
DEFAULT_MIN_APPROVAL_SCORE = 0.90
DEFAULT_TIMEOUT = 3.0

_TRUTHY = frozenset({"1", "true", "yes", "on"})
_APPROVED_MANIFEST_STATUSES = frozenset({"approved", "production", "active", "live"})
_MAX_RESPONSE_BYTES = 1_000_000


def _first_env(*names: str) -> str:
    for name in names:
        value = (os.environ.get(name) or "").strip()
        if value:
            return value
    return ""


def is_strict_mode(strict: bool | None = None) -> bool:
    """Return True when strict prompt-approval blocking is requested."""
    if strict is not None:
        return bool(strict)
    return _first_env("PROMPT_APPROVAL_STRICT").lower() in _TRUTHY


def _normalize_prompt_names(prompt_names: Any) -> list[str] | None:
    if prompt_names is None:
        return None
    if isinstance(prompt_names, str):
        raw_items = prompt_names.split(",")
    elif isinstance(prompt_names, (list, tuple, set, frozenset)):
        raw_items = []
        for item in prompt_names:
            if isinstance(item, str):
                raw_items.extend(item.split(","))
            elif item is not None:
                raw_items.append(str(item))
    else:
        raw_items = [str(prompt_names)]

    names: list[str] = []
    seen: set[str] = set()
    for raw in raw_items:
        name = str(raw).strip()
        if name and name not in seen:
            seen.add(name)
            names.append(name)
    return names


def _manifest_path() -> Path:
    override = _first_env("PROMPT_APPROVAL_MANIFEST", "WATERFALL_PROMPT_APPROVAL_MANIFEST")
    if override:
        return Path(override)
    return DEFAULT_MANIFEST_PATH


def _load_manifest(path: Path | None = None) -> tuple[dict[str, Any] | None, str | None]:
    """Load the manifest JSON without raising. Returns (manifest, error_code)."""
    target = path or _manifest_path()
    try:
        if not target.is_file():
            return None, "missing"
        raw = target.read_text(encoding="utf-8")
        parsed = json.loads(raw)
    except (OSError, ValueError, UnicodeDecodeError):
        return None, "invalid"
    if not isinstance(parsed, dict) or not isinstance(parsed.get("columns"), list):
        return None, "invalid"
    return parsed, None


def _coerce_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _approved_manifest_status(status: Any) -> bool:
    return str(status or "").strip().lower() in _APPROVED_MANIFEST_STATUSES


def _manifest_prompt_entries(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    columns = manifest.get("columns")
    if not isinstance(columns, list):
        return entries
    for col in columns:
        if not isinstance(col, dict):
            continue
        name = col.get("langfuse_prompt_name")
        if not isinstance(name, str):
            continue
        name = name.strip()
        if not name or name in seen:
            continue
        seen.add(name)
        raw_status = col.get("approval_status")
        approved = (
            col.get("approved") is True
            or _approved_manifest_status(raw_status)
        )
        required_label = col.get("langfuse_required_label")
        if not isinstance(required_label, str) or not required_label.strip():
            required_label = DEFAULT_REQUIRED_LABEL
        min_score = _coerce_float(col.get("min_approval_score"))
        if min_score is None:
            min_score = DEFAULT_MIN_APPROVAL_SCORE
        score = _coerce_float(col.get("approval_score"))
        field_id = col.get("field_id") if isinstance(col.get("field_id"), str) else None
        entries.append(
            {
                "name": name,
                "field_id": field_id,
                "status": "approved" if approved else "unapproved",
                "approved": approved,
                "required_label": required_label.strip(),
                "version": None,
                "labels": [],
                "approval_score": score,
                "min_approval_score": min_score,
                "approval_status": str(raw_status) if raw_status is not None else "UNKNOWN",
                "detail": f"manifest approval_status={raw_status or 'UNKNOWN'}",
            }
        )
    return entries


def _scrub(text: Any, secrets: tuple[str, ...] = ()) -> str:
    out = _http.redact(str(text or ""))
    for secret in secrets:
        if secret:
            out = out.replace(secret, "***")
    return out


def _live_config() -> tuple[str | None, str | None, str | None, str | None]:
    """Return (validated_host, pub, sec, issue).

    issue is None when live Langfuse is configured and trusted, "not_configured"
    when credentials are absent, and "untrusted_host" when a configured host
    fails `langfuse_tracer.validate_langfuse_url`.
    """
    host = _first_env(
        "LANGFUSE_HOST",
        "LANGFUSE_BASE_URL",
        "SEO_LANGFUSE_HOST",
        "SEO_LANGFUSE_BASE_URL",
    ).rstrip("/")
    pub = _first_env("LANGFUSE_PUBLIC_KEY", "SEO_LANGFUSE_PUBLIC_KEY")
    sec = _first_env("LANGFUSE_SECRET_KEY", "SEO_LANGFUSE_SECRET_KEY")
    if not (host and pub and sec):
        return None, None, None, "not_configured"
    try:
        validated = langfuse_tracer.validate_langfuse_url(host).rstrip("/")
    except Exception:
        # Never include host/exception text; it may carry credentials.
        logger.warning("Prompt approval: untrusted or invalid LANGFUSE_HOST rejected.")
        return None, None, None, "untrusted_host"
    return validated, pub, sec, None


def _timeout() -> float:
    raw = _first_env("PROMPT_APPROVAL_TIMEOUT")
    if not raw:
        return DEFAULT_TIMEOUT
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_TIMEOUT
    if value <= 0 or value > 30:
        return DEFAULT_TIMEOUT
    return value


def _parse_live_prompt(
    name: str,
    payload: Any,
    *,
    required_label: str = DEFAULT_REQUIRED_LABEL,
    field_id: str | None = None,
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "name": name,
        "field_id": field_id,
        "status": "unapproved",
        "approved": False,
        "required_label": required_label,
        "version": None,
        "labels": [],
        "approval_score": None,
        "min_approval_score": DEFAULT_MIN_APPROVAL_SCORE,
        "detail": "",
    }
    if not isinstance(payload, dict):
        entry["status"] = "unknown"
        entry["detail"] = "invalid Langfuse response payload"
        return entry

    version = payload.get("version")
    if isinstance(version, int) and not isinstance(version, bool):
        entry["version"] = version

    labels_raw = payload.get("labels")
    labels: list[str] = []
    if isinstance(labels_raw, list):
        labels = [str(lbl) for lbl in labels_raw if isinstance(lbl, str)]
    elif isinstance(labels_raw, str):
        labels = [labels_raw]
    entry["labels"] = labels

    cfg = payload.get("config")
    config = cfg if isinstance(cfg, dict) else {}
    min_score = _coerce_float(config.get("min_approval_score"))
    if min_score is None:
        min_score = _coerce_float(payload.get("min_approval_score"))
    if min_score is None:
        min_score = DEFAULT_MIN_APPROVAL_SCORE
    entry["min_approval_score"] = min_score

    score = _coerce_float(config.get("approval_score"))
    if score is None:
        score = _coerce_float(payload.get("approval_score"))
    entry["approval_score"] = score

    label_present = any(
        lbl.strip().lower() == required_label.strip().lower() for lbl in labels
    )
    score_ok = score is None or score >= min_score
    if label_present and score_ok:
        entry["status"] = "approved"
        entry["approved"] = True
        entry["detail"] = f"Langfuse label '{required_label}' present"
    elif not label_present:
        entry["status"] = "unapproved"
        entry["detail"] = f"required Langfuse label '{required_label}' missing"
    else:
        entry["status"] = "unapproved"
        entry["detail"] = (
            f"approval_score {score} below min_approval_score {min_score}"
        )
    return entry


def _fetch_live_prompt(
    name: str,
    host: str,
    pub: str,
    sec: str,
    *,
    required_label: str = DEFAULT_REQUIRED_LABEL,
    field_id: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> tuple[dict[str, Any], str | None]:
    """Fetch one prompt from Langfuse. Returns (entry, fatal_error_code)."""
    token = base64.b64encode(f"{pub}:{sec}".encode("utf-8")).decode("ascii")
    secrets = (pub, sec, token)
    quoted_name = urllib.parse.quote(name, safe="")
    quoted_label = urllib.parse.quote(required_label, safe="")
    url = (
        f"{host}/api/public/v2/prompts/{quoted_name}"
        f"?label={quoted_label}"
    )
    req = urllib.request.Request(
        url,
        method="GET",
        headers={
            "Authorization": f"Basic {token}",
            "Accept": "application/json",
        },
    )
    entry: dict[str, Any] = {
        "name": name,
        "field_id": field_id,
        "status": "unknown",
        "approved": False,
        "required_label": required_label,
        "version": None,
        "labels": [],
        "approval_score": None,
        "min_approval_score": DEFAULT_MIN_APPROVAL_SCORE,
        "detail": "",
    }
    try:
        with _http.no_redirect_urlopen(req, timeout=timeout) as resp:
            status = int(getattr(resp, "status", 0) or 0)
            raw = resp.read(_MAX_RESPONSE_BYTES)
    except urllib.error.HTTPError as exc:
        code = int(getattr(exc, "code", 0) or 0)
        if code == 404:
            entry["status"] = "unapproved"
            entry["detail"] = "prompt or required label not found in Langfuse (HTTP 404)"
            return entry, None
        entry["detail"] = f"Langfuse HTTP {code}"
        fatal = code in (401, 403) or 300 <= code < 400
        return entry, ("auth_or_redirect_error" if fatal else None)
    except Exception as exc:
        entry["detail"] = _scrub(f"Langfuse unreachable ({type(exc).__name__})", secrets)
        return entry, "transport_error"

    if not (200 <= status < 300):
        if status == 404:
            entry["status"] = "unapproved"
            entry["detail"] = "prompt or required label not found in Langfuse (HTTP 404)"
            return entry, None
        entry["detail"] = f"Langfuse HTTP {status}"
        fatal = status in (401, 403) or 300 <= status < 400
        return entry, ("auth_or_redirect_error" if fatal else None)

    try:
        text = raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else str(raw or "")
        payload = json.loads(text) if text else {}
    except (ValueError, UnicodeDecodeError):
        entry["detail"] = "invalid JSON from Langfuse"
        return entry, None

    parsed = _parse_live_prompt(
        name,
        payload,
        required_label=required_label,
        field_id=field_id,
    )
    return parsed, None


def _unknown_entry(
    name: str,
    *,
    required_label: str = DEFAULT_REQUIRED_LABEL,
    field_id: str | None = None,
    detail: str = "approval status unavailable",
) -> dict[str, Any]:
    return {
        "name": name,
        "field_id": field_id,
        "status": "unknown",
        "approved": False,
        "required_label": required_label,
        "version": None,
        "labels": [],
        "approval_score": None,
        "min_approval_score": DEFAULT_MIN_APPROVAL_SCORE,
        "detail": detail,
    }


def _aggregate_status(entries: list[dict[str, Any]]) -> tuple[bool, str]:
    if not entries:
        return False, "unconfigured"
    approved = all(bool(e.get("approved")) for e in entries)
    if approved:
        return True, "approved"
    if any(e.get("status") == "unapproved" for e in entries):
        return False, "unapproved"
    if any(e.get("status") == "unknown" for e in entries):
        return False, "unknown"
    return False, "unapproved"


def _result(
    *,
    mode: str,
    approved: bool,
    status: str,
    source: str,
    summary: str,
    prompts: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "mode": mode,
        "approved": bool(approved),
        "status": status,
        "blocked": bool(mode == "strict" and not approved),
        "source": source,
        "summary": summary,
        "prompts": prompts,
    }


def evaluate_generation_approval(
    prompt_names: Any = None,
    strict: bool | None = None,
) -> dict[str, Any]:
    """Evaluate prompt-approval status for generation.

    Args:
        prompt_names: prompt name or list of names; None uses all prompts listed
            in the manifest.
        strict: True -> strict mode (block when not approved); False -> advisory;
            None -> read `PROMPT_APPROVAL_STRICT` (defaults to advisory).

    Returns a JSON-serialisable dict with `mode`, `approved`, `status`,
    `blocked`, `source`, `summary`, and `prompts`. Never raises on missing or
    malformed inputs/config and performs zero network calls when Langfuse is
    unconfigured or its host is rejected.
    """
    mode = "strict" if is_strict_mode(strict) else "advisory"
    requested = _normalize_prompt_names(prompt_names)

    manifest, manifest_error = _load_manifest()
    manifest_entries = _manifest_prompt_entries(manifest) if manifest is not None else []
    manifest_by_name = {entry["name"]: entry for entry in manifest_entries}
    manifest_usable = manifest is not None and manifest_error is None and bool(manifest_entries)

    if requested is not None:
        target_names = requested
    elif manifest_entries:
        target_names = list(manifest_by_name.keys())
    else:
        target_names = []

    live_host, live_pub, live_sec, live_issue = _live_config()

    def _manifest_result(prefix: str = "") -> dict[str, Any]:
        if requested is not None:
            prompts = [
                dict(manifest_by_name[name])
                if name in manifest_by_name
                else _unknown_entry(name, detail="not listed in approval manifest")
                for name in target_names
            ]
        else:
            prompts = [dict(entry) for entry in manifest_entries]
        approved, status = _aggregate_status(prompts)
        n_approved = sum(1 for p in prompts if p.get("approved"))
        base = (
            f"{mode.capitalize()} prompt approval: {n_approved}/{len(prompts)} "
            f"prompts approved (source=manifest)"
        )
        if mode == "strict" and not approved:
            base = f"Strict mode blocked generation: {base}."
        else:
            base = f"{base}."
        return _result(
            mode=mode,
            approved=approved,
            status=status,
            source="manifest",
            summary=f"{prefix}{base}" if prefix else base,
            prompts=prompts,
        )

    # No target prompts known (unconfigured / missing or corrupt manifest).
    if not target_names:
        if manifest is not None and manifest_error is None:
            return _result(
                mode=mode,
                approved=False,
                status="unconfigured",
                source="manifest",
                summary=(
                    "Strict mode blocked generation: approval manifest lists no prompts."
                    if mode == "strict"
                    else "Advisory prompt approval: approval manifest lists no prompts."
                ),
                prompts=[],
            )
        if manifest_error == "invalid":
            status = "unknown"
            summary = "Prompt approval status unknown: approval manifest is malformed."
            source = "unconfigured"
        elif live_issue == "untrusted_host":
            status = "unknown"
            summary = (
                "Prompt approval status unknown: Langfuse host rejected and approval "
                "manifest unavailable."
            )
            source = "unconfigured"
        else:
            status = "unconfigured"
            summary = (
                "Prompt approval unconfigured: no Langfuse credentials and no "
                "approval manifest available."
            )
            source = "unconfigured"
        if mode == "strict":
            summary = f"Strict mode blocked generation: {summary}"
        else:
            summary = f"Advisory only (not blocked): {summary}"
        return _result(
            mode=mode,
            approved=False,
            status=status,
            source=source,
            summary=summary,
            prompts=[],
        )

    # 1) Try live Langfuse when configured and host validated.
    if live_issue is None and live_host and live_pub and live_sec:
        live_entries: list[dict[str, Any]] = []
        fatal_reason: str | None = None
        for idx, name in enumerate(target_names):
            manifest_entry = manifest_by_name.get(name)
            required_label = (
                manifest_entry["required_label"]
                if manifest_entry
                else DEFAULT_REQUIRED_LABEL
            )
            field_id = manifest_entry["field_id"] if manifest_entry else None
            entry, fatal = _fetch_live_prompt(
                name,
                live_host,
                live_pub,
                live_sec,
                required_label=required_label,
                field_id=field_id,
                timeout=_timeout(),
            )
            live_entries.append(entry)
            if fatal:
                fatal_reason = fatal
                for remaining in target_names[idx + 1:]:
                    rem_manifest = manifest_by_name.get(remaining)
                    live_entries.append(
                        _unknown_entry(
                            remaining,
                            required_label=(
                                rem_manifest["required_label"]
                                if rem_manifest
                                else DEFAULT_REQUIRED_LABEL
                            ),
                            field_id=rem_manifest["field_id"] if rem_manifest else None,
                            detail=f"aborted after {fatal}",
                        )
                    )
                break

        if fatal_reason is None:
            approved, status = _aggregate_status(live_entries)
            n_approved = sum(1 for p in live_entries if p.get("approved"))
            summary = (
                f"{mode.capitalize()} prompt approval: {n_approved}/{len(live_entries)} "
                f"prompts approved (source=langfuse)."
            )
            if mode == "strict" and not approved:
                summary = f"Strict mode blocked generation: {summary}"
            return _result(
                mode=mode,
                approved=approved,
                status=status,
                source="langfuse",
                summary=summary,
                prompts=live_entries,
            )

        # Fatal live failure: prefer manifest fallback when usable.
        if manifest_usable:
            return _manifest_result(
                prefix="Langfuse check failed; fell back to approval manifest. "
            )
        # No manifest to fall back to: report per-prompt unknown/fatal entries.
        approved, status = _aggregate_status(live_entries)
        summary = (
            f"{mode.capitalize()} prompt approval: Langfuse unavailable "
            f"({fatal_reason}); no approval manifest fallback available."
        )
        if mode == "strict" and not approved:
            summary = f"Strict mode blocked generation: {summary}"
        return _result(
            mode=mode,
            approved=approved,
            status=status,
            source="langfuse",
            summary=summary,
            prompts=live_entries,
        )

    # 2) Live Langfuse not attempted: manifest fallback if usable.
    if manifest_usable:
        prefix = (
            "Langfuse host rejected; fell back to approval manifest. "
            if live_issue == "untrusted_host"
            else ""
        )
        return _manifest_result(prefix=prefix)

    # 3) Neither live nor manifest available.
    prompts = [
        _unknown_entry(
            name,
            detail=(
                "Langfuse host rejected and approval manifest unavailable"
                if live_issue == "untrusted_host"
                else "no Langfuse credentials and approval manifest unavailable"
            ),
        )
        for name in target_names
    ]
    status = "unknown" if (live_issue == "untrusted_host" or manifest_error == "invalid") else "unconfigured"
    summary = (
        "Langfuse host rejected" if live_issue == "untrusted_host"
        else (
            "approval manifest is malformed" if manifest_error == "invalid"
            else "no Langfuse credentials and no approval manifest available"
        )
    )
    if mode == "strict":
        summary = f"Strict mode blocked generation: prompt approval unconfirmed ({summary})."
    else:
        summary = f"Advisory only (not blocked): prompt approval unconfirmed ({summary})."
    return _result(
        mode=mode,
        approved=False,
        status=status,
        source="unconfigured",
        summary=summary,
        prompts=prompts,
    )
