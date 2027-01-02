#!/usr/bin/env python3
"""Stdlib-only zero-token preflight guard for Langflow SEO briefs and live providers."""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

GCP_PROJECT = "leadenrich-a2b9d"
_GCLOUD_ATTRIBUTION = "agent-skills/1.0 (skill:gcloud; plugin:google-cloud-developer)"
DEEPSEEK_BALANCE_URL = "https://api.deepseek.com/user/balance"
DEFAULT_LANGFUSE_PROMPT = "seo-L1-905"
DEFAULT_LANGFUSE_LABEL = "production"

REQUIRED_BRIEF_KEYS: tuple[str, ...] = (
    "webpage_kind",
    "keyword",
    "brand_name",
    "site_base_url",
    "source_text",
    "engagement_flow_rule",
)

_PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|Lorem\s+ipsum)\b", re.IGNORECASE)
_FORBIDDEN_URL_PREFIXES: tuple[str, ...] = ("javascript:", "data:", "file:", "mailto:", "tel:")


def _validate_http_url(url: str, *, allow_http_warn: bool = False) -> tuple[bool, bool, str]:
    """Validate an http(s) URL. Returns (is_valid, is_http_warning, reason)."""
    raw = url.strip()
    if not raw:
        return False, False, "empty URL"
    low = raw.lower()
    if low.startswith(_FORBIDDEN_URL_PREFIXES) or raw.startswith("#"):
        return False, False, "forbidden scheme or fragment"
    parsed = urllib.parse.urlparse(raw)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https") or not parsed.netloc or not parsed.hostname:
        return False, False, "must start with https:// or http:// and include a host"
    return True, (allow_http_warn and scheme == "http"), ""


def _validate_asset_url(slot_key: str, raw_url: Any) -> str | None:
    """Validate one asset manifest URL (https://, http://, or relative /...)."""
    if not isinstance(raw_url, str) or not raw_url.strip():
        return f"asset_manifest slot '{slot_key}' URL must be a non-empty string."
    val = raw_url.strip()
    low = val.lower()
    if low.startswith(_FORBIDDEN_URL_PREFIXES) or val.startswith("#"):
        return f"asset_manifest slot '{slot_key}' uses forbidden URL scheme or fragment."
    if val.startswith("/"):
        if val.startswith("//"):
            return f"asset_manifest slot '{slot_key}' must not use protocol-relative // URL."
        return None
    ok, _, reason = _validate_http_url(val, allow_http_warn=False)
    if not ok:
        return f"asset_manifest slot '{slot_key}' URL invalid ({reason}); must use https://, http://, or relative /..."
    return None


def _validate_manifest_mapping(
    manifest: dict[str, Any],
    field_label: str,
    errors: list[str],
) -> None:
    for slot_k, entry in manifest.items():
        if not isinstance(slot_k, str) or not slot_k.strip():
            errors.append(f"{field_label} contains an empty slot key.")
            continue
        if isinstance(entry, str):
            err = _validate_asset_url(slot_k, entry)
            if err:
                errors.append(err)
        elif isinstance(entry, dict):
            if "url" not in entry:
                errors.append(f"{field_label} slot '{slot_k}' object is missing required 'url' key.")
            else:
                err = _validate_asset_url(slot_k, entry.get("url"))
                if err:
                    errors.append(err)
        else:
            errors.append(f"{field_label} slot '{slot_k}' must map to a URL string or dict with 'url'.")


def _scan_placeholders(obj: Any, path: str, errors: list[str]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            sub_path = f"{path}.{k}" if path else str(k)
            _scan_placeholders(v, sub_path, errors)
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            _scan_placeholders(item, f"{path}[{idx}]", errors)
    elif isinstance(obj, str):
        match = _PLACEHOLDER_RE.search(obj)
        if match:
            errors.append(f"Placeholder token '{match.group(0)}' found in brief field '{path}'.")


def validate_brief(brief: dict[str, Any] | None) -> dict[str, Any]:
    """Validate brief required fields, live URL wiring, asset manifest JSON, and placeholder tokens."""
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(brief, dict):
        return {
            "passed": False,
            "status": "FAIL",
            "errors": ["Brief must be a JSON object."],
            "warnings": [],
            "checked_keys": [],
        }

    for key in REQUIRED_BRIEF_KEYS:
        val = brief.get(key)
        if not isinstance(val, str) or not val.strip():
            errors.append(f"Missing or empty required brief key '{key}'.")

    site_url = brief.get("site_base_url")
    if isinstance(site_url, str) and site_url.strip():
        ok, _, reason = _validate_http_url(site_url)
        if not ok:
            errors.append(f"Invalid 'site_base_url': {reason}.")
        else:
            parsed_site = urllib.parse.urlparse(site_url.strip())
            host = (parsed_site.hostname or "").lower()
            if host.endswith(".run.app") or ".run.app" in parsed_site.netloc.lower():
                warnings.append(
                    "site_base_url uses a .run.app host; verify this is the intended production domain."
                )

    if "form_action_url" in brief and brief.get("form_action_url") is not None:
        raw_action = brief.get("form_action_url")
        if not isinstance(raw_action, str):
            errors.append("Invalid 'form_action_url': must be a string.")
        else:
            action = raw_action.strip()
            if action:
                low = action.lower()
                if low.startswith("mailto:"):
                    errors.append("Invalid 'form_action_url': mailto: is not allowed.")
                elif action.startswith("#"):
                    errors.append("Invalid 'form_action_url': self-link fragment (#...) is not allowed.")
                elif low.startswith("javascript:"):
                    errors.append("Invalid 'form_action_url': javascript: is not allowed.")
                elif low.startswith(_FORBIDDEN_URL_PREFIXES):
                    errors.append("Invalid 'form_action_url': disallowed URI scheme.")
                elif action.startswith("/"):
                    if action.startswith("//"):
                        errors.append("Invalid 'form_action_url': protocol-relative // URL is not allowed.")
                else:
                    ok, is_http, reason = _validate_http_url(action, allow_http_warn=True)
                    if not ok:
                        errors.append(f"Invalid 'form_action_url': {reason}.")
                    elif is_http:
                        warnings.append("form_action_url uses http://; prefer https:// in production.")

    if "asset_manifest_json" in brief and brief.get("asset_manifest_json") is not None:
        raw_manifest = brief.get("asset_manifest_json")
        if not isinstance(raw_manifest, str):
            errors.append("Invalid 'asset_manifest_json': must be a JSON string.")
        elif raw_manifest.strip():
            try:
                parsed_manifest = json.loads(raw_manifest)
            except ValueError as exc:
                errors.append(f"Invalid 'asset_manifest_json': invalid JSON ({exc.msg}).")
            else:
                if not isinstance(parsed_manifest, dict):
                    errors.append("Invalid 'asset_manifest_json': must parse to a JSON object.")
                else:
                    _validate_manifest_mapping(parsed_manifest, "asset_manifest_json", errors)

    if "asset_manifest" in brief and brief.get("asset_manifest") not in (None, "", {}):
        raw_dict_manifest = brief.get("asset_manifest")
        if not isinstance(raw_dict_manifest, dict):
            errors.append("Invalid 'asset_manifest': must be a JSON object.")
        else:
            _validate_manifest_mapping(raw_dict_manifest, "asset_manifest", errors)

    _scan_placeholders(brief, "", errors)

    passed = len(errors) == 0
    return {
        "passed": passed,
        "status": "PASS" if passed else "FAIL",
        "errors": errors,
        "warnings": warnings,
        "checked_keys": sorted(str(k) for k in brief.keys()),
    }


def _fetch_secret_in_memory(secret_name: str, *, timeout_s: int = 10) -> str:
    """Fetch a single secret in-memory from GCP Secret Manager without printing or touching disk."""
    bin_cmd = shutil.which("gcloud.cmd") or shutil.which("gcloud") or "gcloud"
    env = {
        **os.environ,
        "CLOUDSDK_METRICS_REQUEST_ATTRIBUTION": _GCLOUD_ATTRIBUTION,
    }
    try:
        return subprocess.check_output(
            [
                bin_cmd,
                "secrets",
                "versions",
                "access",
                "latest",
                f"--secret={secret_name}",
                f"--project={GCP_PROJECT}",
                "--quiet",
            ],
            text=True,
            stderr=subprocess.DEVNULL,
            env=env,
            timeout=timeout_s,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _resolve_secret(
    env_names: tuple[str, ...],
    secret_name: str,
    *,
    allow_secret_manager: bool,
    timeout_s: int,
    strip_trailing_slash: bool = False,
) -> tuple[str, str]:
    """Resolve credential from env first, falling back to Secret Manager only when missing."""
    for name in env_names:
        val = os.getenv(name, "").strip()
        if val:
            return (val.rstrip("/") if strip_trailing_slash else val), "env"
    if not allow_secret_manager:
        return "", "missing"
    fetched = _fetch_secret_in_memory(secret_name, timeout_s=timeout_s)
    if fetched:
        return (fetched.rstrip("/") if strip_trailing_slash else fetched), "secret_manager"
    return "", "missing"


def _probe_deepseek(api_key: str, key_source: str, *, timeout_s: int = 10) -> dict[str, Any]:
    """Zero-token GET /user/balance probe against DeepSeek."""
    if not api_key:
        return {
            "status": "FAIL",
            "key_present": False,
            "key_source": key_source,
            "is_available": None,
            "total_balance": None,
            "currency": None,
            "balances": [],
            "http_status": None,
            "message": "DEEPSEEK_API_KEY is missing.",
        }

    req = urllib.request.Request(
        DEEPSEEK_BALANCE_URL,
        headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            status_code = int(getattr(resp, "status", 200))
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return {
            "status": "FAIL",
            "key_present": True,
            "key_source": key_source,
            "is_available": None,
            "total_balance": None,
            "currency": None,
            "balances": [],
            "http_status": int(exc.code),
            "message": f"DeepSeek balance probe failed with HTTP {int(exc.code)}.",
        }
    except Exception as exc:
        return {
            "status": "FAIL",
            "key_present": True,
            "key_source": key_source,
            "is_available": None,
            "total_balance": None,
            "currency": None,
            "balances": [],
            "http_status": None,
            "message": f"DeepSeek balance probe error: {type(exc).__name__}.",
        }

    try:
        payload = json.loads(raw) if raw.strip() else {}
    except ValueError:
        return {
            "status": "FAIL",
            "key_present": True,
            "key_source": key_source,
            "is_available": None,
            "total_balance": None,
            "currency": None,
            "balances": [],
            "http_status": status_code,
            "message": "DeepSeek balance probe returned invalid JSON.",
        }

    if not isinstance(payload, dict):
        return {
            "status": "FAIL",
            "key_present": True,
            "key_source": key_source,
            "is_available": None,
            "total_balance": None,
            "currency": None,
            "balances": [],
            "http_status": status_code,
            "message": "DeepSeek balance probe returned non-object JSON.",
        }

    is_available = payload.get("is_available")
    balances: list[dict[str, Any]] = []
    total_balance: float | None = None
    currency: str | None = None

    balance_infos = payload.get("balance_infos")
    if isinstance(balance_infos, list):
        for item in balance_infos:
            if not isinstance(item, dict) or item.get("total_balance") is None:
                continue
            try:
                bal_val = float(item["total_balance"])
            except (TypeError, ValueError):
                continue
            cur = str(item.get("currency") or "").strip()
            balances.append({"currency": cur, "total_balance": bal_val})
        if balances:
            total_balance = round(sum(b["total_balance"] for b in balances), 6)
            usd = next((b for b in balances if b["currency"].upper() == "USD"), None)
            currency = usd["currency"] if usd else (balances[0]["currency"] or None)
    elif payload.get("total_balance") is not None:
        try:
            total_balance = float(payload["total_balance"])
            currency = str(payload.get("currency") or "USD").strip() or "USD"
            balances.append({"currency": currency, "total_balance": total_balance})
        except (TypeError, ValueError):
            total_balance = None

    ok = (is_available is True) and (total_balance is not None) and (total_balance > 0)
    cur_suffix = f" {currency}" if currency else ""
    if ok:
        msg = f"DeepSeek balance available: {total_balance}{cur_suffix}."
    else:
        msg = (
            f"DeepSeek balance unavailable (is_available={is_available!r}, "
            f"total_balance={total_balance}{cur_suffix})."
        )

    return {
        "status": "PASS" if ok else "FAIL",
        "key_present": True,
        "key_source": key_source,
        "is_available": bool(is_available) if isinstance(is_available, bool) else None,
        "total_balance": total_balance,
        "currency": currency,
        "balances": balances,
        "http_status": status_code,
        "message": msg,
    }


def _probe_langfuse(
    host: str,
    pk: str,
    sk: str,
    cred_source: str,
    *,
    prompt_name: str = DEFAULT_LANGFUSE_PROMPT,
    label: str = DEFAULT_LANGFUSE_LABEL,
    timeout_s: int = 10,
) -> dict[str, Any]:
    """Read-only GET check against Langfuse production prompt without leaking credentials."""
    if not (host and pk and sk):
        return {
            "status": "FAIL",
            "credentials_present": False,
            "credential_source": cred_source,
            "prompt_name": prompt_name,
            "label": label,
            "http_status": None,
            "version": None,
            "message": "Langfuse credentials missing (SEO_LANGFUSE_HOST/PUBLIC_KEY/SECRET_KEY).",
        }

    ok_host, _, host_err = _validate_http_url(host)
    if not ok_host:
        return {
            "status": "FAIL",
            "credentials_present": True,
            "credential_source": cred_source,
            "prompt_name": prompt_name,
            "label": label,
            "http_status": None,
            "version": None,
            "message": f"Invalid Langfuse host URL ({host_err}).",
        }

    encoded_name = urllib.parse.quote(prompt_name, safe="")
    encoded_label = urllib.parse.quote(label, safe="")
    url = f"{host}/api/public/v2/prompts/{encoded_name}?label={encoded_label}"
    auth_token = base64.b64encode(f"{pk}:{sk}".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Basic {auth_token}", "Accept": "application/json"},
        method="GET",
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            status_code = int(getattr(resp, "status", 200))
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        code = int(exc.code)
        return {
            "status": "FAIL",
            "credentials_present": True,
            "credential_source": cred_source,
            "prompt_name": prompt_name,
            "label": label,
            "http_status": code,
            "version": None,
            "message": f"Langfuse prompt '{prompt_name}' (label={label}) probe failed with HTTP {code}.",
        }
    except Exception as exc:
        return {
            "status": "FAIL",
            "credentials_present": True,
            "credential_source": cred_source,
            "prompt_name": prompt_name,
            "label": label,
            "http_status": None,
            "version": None,
            "message": f"Langfuse prompt probe error: {type(exc).__name__}.",
        }

    version: Any = None
    if raw.strip():
        try:
            payload = json.loads(raw)
            if isinstance(payload, dict):
                version = payload.get("version")
        except ValueError:
            pass

    ok = status_code == 200
    msg = (
        f"Langfuse prompt '{prompt_name}' (label={label}) reachable (HTTP {status_code})."
        if ok
        else f"Langfuse prompt '{prompt_name}' (label={label}) returned unexpected HTTP {status_code}."
    )
    return {
        "status": "PASS" if ok else "FAIL",
        "credentials_present": True,
        "credential_source": cred_source,
        "prompt_name": prompt_name,
        "label": label,
        "http_status": status_code,
        "version": version,
        "message": msg,
    }


def check_providers(
    *,
    allow_secret_manager: bool = True,
    timeout_s: int = 10,
    langfuse_prompt: str = DEFAULT_LANGFUSE_PROMPT,
    langfuse_label: str = DEFAULT_LANGFUSE_LABEL,
) -> dict[str, Any]:
    """Hydrate missing credentials in-memory and run zero-token DeepSeek/Langfuse/Anthropic checks."""
    deepseek_key, deepseek_src = _resolve_secret(
        ("DEEPSEEK_API_KEY",),
        "DEEPSEEK_API_KEY",
        allow_secret_manager=allow_secret_manager,
        timeout_s=timeout_s,
    )
    anthropic_key, anthropic_src = _resolve_secret(
        ("ANTHROPIC_API_KEY",),
        "ANTHROPIC_API_KEY",
        allow_secret_manager=allow_secret_manager,
        timeout_s=timeout_s,
    )
    lf_host, lf_host_src = _resolve_secret(
        ("SEO_LANGFUSE_HOST", "LANGFUSE_HOST"),
        "SEO_LANGFUSE_HOST",
        allow_secret_manager=allow_secret_manager,
        timeout_s=timeout_s,
        strip_trailing_slash=True,
    )
    lf_pk, lf_pk_src = _resolve_secret(
        ("SEO_LANGFUSE_PUBLIC_KEY", "LANGFUSE_PUBLIC_KEY"),
        "SEO_LANGFUSE_PUBLIC_KEY",
        allow_secret_manager=allow_secret_manager,
        timeout_s=timeout_s,
    )
    lf_sk, lf_sk_src = _resolve_secret(
        ("SEO_LANGFUSE_SECRET_KEY", "LANGFUSE_SECRET_KEY"),
        "SEO_LANGFUSE_SECRET_KEY",
        allow_secret_manager=allow_secret_manager,
        timeout_s=timeout_s,
    )

    lf_sources = {lf_host_src, lf_pk_src, lf_sk_src}
    if lf_sources == {"env"}:
        lf_cred_source = "env"
    elif "missing" in lf_sources:
        lf_cred_source = "missing" if lf_sources == {"missing"} else "partial"
    elif "secret_manager" in lf_sources:
        lf_cred_source = "secret_manager"
    else:
        lf_cred_source = "unknown"

    deepseek_res = _probe_deepseek(deepseek_key, deepseek_src, timeout_s=timeout_s)
    langfuse_res = _probe_langfuse(
        lf_host,
        lf_pk,
        lf_sk,
        lf_cred_source,
        prompt_name=langfuse_prompt,
        label=langfuse_label,
        timeout_s=timeout_s,
    )

    if anthropic_key:
        anthropic_res = {
            "status": "PASS",
            "key_present": True,
            "key_source": anthropic_src,
            "message": "ANTHROPIC_API_KEY is present (zero-token key presence check).",
        }
    else:
        anthropic_res = {
            "status": "WARN",
            "key_present": False,
            "key_source": anthropic_src,
            "message": "ANTHROPIC_API_KEY is missing; Claude fallback routes may be unavailable.",
        }

    errors: list[str] = []
    warnings: list[str] = []
    if deepseek_res["status"] != "PASS":
        errors.append(deepseek_res["message"])
    if langfuse_res["status"] != "PASS":
        errors.append(langfuse_res["message"])
    if anthropic_res["status"] == "WARN":
        warnings.append(anthropic_res["message"])

    passed = len(errors) == 0
    return {
        "passed": passed,
        "status": "PASS" if passed else "FAIL",
        "allow_secret_manager": allow_secret_manager,
        "errors": errors,
        "warnings": warnings,
        "deepseek": deepseek_res,
        "langfuse": langfuse_res,
        "anthropic": anthropic_res,
    }


def run_preflight(
    *,
    brief_cfg: dict[str, Any] | None = None,
    check_providers: bool = False,
    allow_secret_manager: bool = True,
    base_url: str | None = None,
    timeout_s: int = 10,
) -> dict[str, Any]:
    """Run brief validation and/or zero-token provider probes and return a structured preflight report."""
    errors: list[str] = []
    warnings: list[str] = []

    resolved_base_url: str | None = None
    if base_url is not None and str(base_url).strip():
        resolved_base_url = str(base_url).strip().rstrip("/")
        ok, _, reason = _validate_http_url(resolved_base_url)
        if not ok:
            errors.append(f"Invalid --base-url: {reason}.")

    brief_res: dict[str, Any] | None = None
    if brief_cfg is not None:
        brief_res = validate_brief(brief_cfg)
        errors.extend(brief_res["errors"])
        warnings.extend(brief_res["warnings"])

    providers_res: dict[str, Any] | None = None
    if check_providers:
        probe_fn = sys.modules[__name__].check_providers
        providers_res = probe_fn(allow_secret_manager=allow_secret_manager, timeout_s=timeout_s)
        errors.extend(providers_res["errors"])
        warnings.extend(providers_res["warnings"])

    if brief_res is None and providers_res is None and resolved_base_url is None:
        errors.append("No preflight checks requested; supply --brief-json, --check-providers, or --base-url.")

    passed = len(errors) == 0
    return {
        "passed": passed,
        "status": "PASS" if passed else "FAIL",
        "base_url": resolved_base_url,
        "errors": errors,
        "warnings": warnings,
        "brief": brief_res,
        "providers": providers_res,
    }


def format_markdown(report: dict[str, Any]) -> str:
    """Render a deterministic, secret-free Markdown preflight report."""
    lines: list[str] = [
        "# Langflow SEO Preflight Check",
        "",
        f"- **Status:** `{report.get('status')}` (passed: `{report.get('passed')}`)",
    ]
    if report.get("base_url"):
        lines.append(f"- **Target Base URL:** `{report['base_url']}`")

    errors = report.get("errors") or []
    warnings = report.get("warnings") or []

    if errors:
        lines.extend(["", "## Errors", ""])
        for err in errors:
            lines.append(f"- FAIL: {err}")

    if warnings:
        lines.extend(["", "## Warnings", ""])
        for warn in warnings:
            lines.append(f"- WARN: {warn}")

    brief = report.get("brief")
    if isinstance(brief, dict):
        lines.extend(
            [
                "",
                "## Brief Validation",
                "",
                f"- **Status:** `{brief.get('status')}` | Errors: `{len(brief.get('errors') or [])}` | Warnings: `{len(brief.get('warnings') or [])}`",
            ]
        )

    providers = report.get("providers")
    if isinstance(providers, dict):
        ds = providers.get("deepseek") or {}
        lf = providers.get("langfuse") or {}
        an = providers.get("anthropic") or {}
        ds_bal = ds.get("total_balance")
        ds_cur = ds.get("currency") or ""
        ds_bal_str = f"{ds_bal} {ds_cur}".strip() if ds_bal is not None else "-"
        lines.extend(
            [
                "",
                "## Provider Readiness",
                "",
                "| Provider | Status | Detail |",
                "| --- | --- | --- |",
                f"| DeepSeek (`/user/balance`) | `{ds.get('status', '-')}` | available=`{ds.get('is_available')}`, balance=`{ds_bal_str}`, source=`{ds.get('key_source', '-')}` |",
                f"| Langfuse (`{lf.get('prompt_name', DEFAULT_LANGFUSE_PROMPT)}`) | `{lf.get('status', '-')}` | http=`{lf.get('http_status')}`, version=`{lf.get('version')}`, source=`{lf.get('credential_source', '-')}` |",
                f"| Anthropic (key check) | `{an.get('status', '-')}` | key_present=`{an.get('key_present')}`, source=`{an.get('key_source', '-')}` |",
            ]
        )

    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Zero-token preflight guard for SEO briefs and live providers.")
    parser.add_argument("--brief-json", default="", help="Path to JSON brief file to validate.")
    parser.add_argument("--check-providers", action="store_true", help="Probe DeepSeek balance, Langfuse prompt, and Anthropic key.")
    parser.add_argument(
        "--no-secret-manager",
        action="store_true",
        help="Skip GCP Secret Manager fallback when provider env vars are missing.",
    )
    parser.add_argument("--base-url", default="", help="Optional Langflow base URL to validate.")
    parser.add_argument("--timeout", type=int, default=10, help="HTTP/gcloud timeout in seconds (default: 10).")
    parser.add_argument("--json", action="store_true", help="Output deterministic JSON instead of Markdown.")
    args = parser.parse_args(argv)

    brief_cfg: dict[str, Any] | None = None
    load_error: str | None = None
    if args.brief_json:
        brief_path = Path(args.brief_json)
        try:
            raw_brief = brief_path.read_text(encoding="utf-8")
            loaded = json.loads(raw_brief)
            if not isinstance(loaded, dict):
                load_error = f"--brief-json must contain a JSON object: {brief_path}"
            else:
                brief_cfg = loaded
        except OSError as exc:
            load_error = f"Unable to read --brief-json '{brief_path}': {exc.strerror or type(exc).__name__}"
        except ValueError as exc:
            load_error = f"Invalid JSON in --brief-json '{brief_path}': {exc.msg}"

    if load_error is not None:
        report: dict[str, Any] = {
            "passed": False,
            "status": "FAIL",
            "base_url": args.base_url.strip().rstrip("/") or None,
            "errors": [load_error],
            "warnings": [],
            "brief": None,
            "providers": None,
        }
    else:
        report = run_preflight(
            brief_cfg=brief_cfg,
            check_providers=bool(args.check_providers),
            allow_secret_manager=not args.no_secret_manager,
            base_url=args.base_url or None,
            timeout_s=int(args.timeout),
        )

    if args.json:
        sys.stdout.write(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(format_markdown(report))
    return 0 if report.get("passed") is True else 1


if __name__ == "__main__":
    raise SystemExit(main())
