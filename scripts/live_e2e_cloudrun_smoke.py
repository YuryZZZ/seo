#!/usr/bin/env python3
"""Non-destructive E2E Cloud Run, Job, and Scheduler smoke check for leadenrich-a2b9d.

Probes live HTTP health, auth fail-closed posture, readiness, active revisions,
traffic splits, Cloud Run Job executions, Cloud Scheduler cadence state, and recent
Cloud Logging warnings/errors across all SEO services in `leadenrich-a2b9d`.

Implementation notes:
- Mints one OAuth access token and one IAM identity token in memory via `gcloud`
  (or reads `CLOUDSDK_AUTH_ACCESS_TOKEN` if provided), then queries GCP REST APIs
  (`run.googleapis.com/v2`, `cloudscheduler.googleapis.com/v1`,
  `logging.googleapis.com/v2`) directly over HTTPS so the full suite completes
  without spawning a dozen heavy `gcloud` CLI processes.
- Read-only / non-destructive probes only (HTTP GET + GCP read/list endpoints).
- Refuses to target forbidden projects (`legalai-480809`, `legalai-sft-prod`,
  `studio-790024798-53451`).
- Never prints, logs, or serializes identity tokens, access tokens, API keys, or
  bearer tokens.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import dataclasses
import datetime as dt
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

DEFAULT_PROJECT = "leadenrich-a2b9d"
FORBIDDEN_PROJECTS = frozenset({
    "legalai-480809",
    "legalai-sft-prod",
    "studio-790024798-53451",
})

SCHEDULER_LOCATIONS = ("europe-west2", "us-central1")
SCHEDULER_NAME_KEYWORDS = ("search-silo", "waterfall", "seo-")

TOKEN_REDACTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s\"']+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*"), r"\1[REDACTED]"),
    (re.compile(r"\bya29\.[0-9A-Za-z\-_]+\b"), "[REDACTED_OAUTH_TOKEN]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"), "[REDACTED_JWT]"),
    (re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bsk-[A-Za-z0-9\-_]{16,}\b"), "[REDACTED_SECRET]"),
    (re.compile(r"(?i)((?:api_key|apikey|x-api-key|x-silo-token|token|secret|password)\s*[:=]\s*)[^\s&\"']+"), r"\1[REDACTED]"),
)


def mask_secrets(text: str) -> str:
    """Redact any accidental tokens, JWTs, or API keys from text."""
    masked = text
    for pattern, repl in TOKEN_REDACTION_PATTERNS:
        masked = pattern.sub(repl, masked)
    return masked


@dataclasses.dataclass(frozen=True)
class ServiceSpec:
    name: str
    region: str
    iam_protected: bool = False
    critical: bool = True
    health_path: str = "/health"
    expected_health_statuses: tuple[str, ...] = ("ok", "healthy")
    readiness_path: str | None = None
    extra_get_path: str | None = None
    unauth_check_path: str | None = None
    expected_unauth_codes: tuple[int, ...] = (401, 403)


@dataclasses.dataclass(frozen=True)
class JobSpec:
    name: str
    region: str
    critical: bool = True


SEO_SERVICES: tuple[ServiceSpec, ...] = (
    ServiceSpec(
        name="search-silo-api",
        region="europe-west2",
        iam_protected=False,
        health_path="/health",
        expected_health_statuses=("ok",),
        extra_get_path="/ui/config",
        unauth_check_path="/silo/models",
        expected_unauth_codes=(401,),
    ),
    ServiceSpec(
        name="seo-waterfall-v2-runner",
        region="europe-west2",
        iam_protected=True,
        health_path="/health",
        expected_health_statuses=("ok",),
        readiness_path="/v2/system-readiness",
        unauth_check_path="/health",
        expected_unauth_codes=(403,),
    ),
    ServiceSpec(
        name="seo-geo-framework",
        region="us-central1",
        iam_protected=False,
        health_path="/health",
        expected_health_statuses=("healthy", "ok"),
    ),
    ServiceSpec(
        name="seo-geo",
        region="europe-west2",
        iam_protected=False,
        health_path="/health",
        expected_health_statuses=("healthy", "ok"),
    ),
    ServiceSpec(
        name="seo-langfuse",
        region="europe-west2",
        iam_protected=False,
        health_path="/api/public/health",
        expected_health_statuses=("ok",),
    ),
    ServiceSpec(
        name="langflow-v2",
        region="us-central1",
        iam_protected=False,
        health_path="/health",
        expected_health_statuses=("ok",),
        readiness_path="/health_check",
        unauth_check_path="/api/v1/flows/?size=1",
        expected_unauth_codes=(401, 403),
    ),
    ServiceSpec(
        name="stateless-llm-proxy",
        region="us-central1",
        iam_protected=False,
        health_path="/health",
        expected_health_statuses=("healthy", "ok"),
        unauth_check_path="/v1/models",
        expected_unauth_codes=(401, 403),
    ),
)

SEO_JOBS: tuple[JobSpec, ...] = (
    JobSpec(name="search-silo-jobs", region="europe-west2", critical=True),
    JobSpec(name="seo-waterfall-db-migrate", region="europe-west2", critical=True),
)


def _find_gcloud_command() -> list[str]:
    """Return a cross-platform argv prefix to execute gcloud reliably."""
    sdk_root_env = os.environ.get("CLOUDSDK_ROOT_DIR", "").strip()
    candidate_roots: list[pathlib.Path] = []
    if sdk_root_env:
        candidate_roots.append(pathlib.Path(sdk_root_env))

    gcloud_bin = shutil.which("gcloud") or shutil.which("gcloud.cmd") or shutil.which("gcloud.ps1")
    if gcloud_bin:
        bin_path = pathlib.Path(gcloud_bin).resolve()
        if bin_path.parent.name.lower() == "bin":
            candidate_roots.append(bin_path.parent.parent)

    for root in candidate_roots:
        bundled_py = root / "platform" / "bundledpython" / ("python.exe" if os.name == "nt" else "python3")
        gcloud_py = root / "lib" / "gcloud.py"
        if bundled_py.is_file() and gcloud_py.is_file():
            return [str(bundled_py), "-S", str(gcloud_py)]

    if os.name == "nt":
        ps_exe = shutil.which("pwsh") or shutil.which("powershell")
        ps1 = shutil.which("gcloud.ps1")
        if ps_exe and ps1:
            return [ps_exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps1]

    if gcloud_bin:
        return [gcloud_bin]

    raise RuntimeError("Could not locate gcloud CLI or Google Cloud SDK installation.")


def mint_access_token(prefix: list[str], timeout: float) -> str:
    """Acquire an OAuth access token in memory without logging or printing it."""
    env_tok = os.environ.get("CLOUDSDK_AUTH_ACCESS_TOKEN", "").strip()
    if env_tok:
        return env_tok
    env_file = os.environ.get("CLOUDSDK_AUTH_ACCESS_TOKEN_FILE", "").strip()
    if env_file and pathlib.Path(env_file).is_file():
        file_tok = pathlib.Path(env_file).read_text(encoding="utf-8").strip()
        if file_tok:
            return file_tok

    proc = subprocess.run(
        [*prefix, "auth", "print-access-token", "--quiet"],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=timeout,
        check=False,
    )
    tok = (proc.stdout or "").strip()
    if proc.returncode != 0 or not tok:
        err = mask_secrets((proc.stderr or proc.stdout or "").strip())
        raise RuntimeError(f"Failed to obtain gcloud access token (rc={proc.returncode}): {err[:300]}")
    return tok


def mint_identity_token(prefix: list[str], audience: str, timeout: float) -> tuple[str | None, str]:
    """Mint an IAM identity token in memory without logging or printing it.

    Tries `--audiences=<url>` first (service accounts / CI) and falls back to
    bare `print-identity-token` for user credentials.
    """
    attempts = (
        ["auth", "print-identity-token", f"--audiences={audience}", "--quiet"],
        ["auth", "print-identity-token", "--quiet"],
    )
    last_err = ""
    for args in attempts:
        proc = subprocess.run(
            [*prefix, *args],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
        )
        token = (proc.stdout or "").strip()
        if proc.returncode == 0 and token:
            mode = "audience_scoped" if any(a.startswith("--audiences=") for a in args) else "default_user_id_token"
            return token, mode
        last_err = mask_secrets((proc.stderr or "").strip())
        if "Invalid account type for `--audiences`" in last_err:
            continue
        break
    return None, f"error: {last_err[:200]}"


def gcp_api_request(
    method: str,
    url: str,
    access_token: str,
    body: dict[str, Any] | None = None,
    timeout: float = 25.0,
) -> dict[str, Any]:
    """Call a GCP REST API endpoint with an in-memory Bearer access token."""
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json",
        "User-Agent": "leadenrich-seo-e2e-smoke/1.0",
    }
    data_bytes: bytes | None = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data_bytes = json.dumps(body).encode("utf-8")

    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        raw = mask_secrets(exc.read().decode("utf-8", errors="replace")[:400])
        raise RuntimeError(f"GCP API {method} {url} HTTP {exc.code}: {raw}") from exc


def http_get_json(
    url: str,
    headers: dict[str, str] | None = None,
    timeout: float = 20.0,
) -> tuple[int, dict[str, Any] | list[Any] | None, str, float]:
    """Perform a non-destructive HTTP GET and parse JSON if present."""
    t0 = time.perf_counter()
    req_headers = {"Accept": "application/json", "User-Agent": "leadenrich-seo-e2e-smoke/1.0"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            return int(resp.status), _try_parse_json(raw), mask_secrets(raw[:400]), latency_ms
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return int(exc.code), _try_parse_json(raw), mask_secrets(raw[:300]), latency_ms
    except Exception as exc:
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return -1, None, mask_secrets(f"{type(exc).__name__}: {exc}"), latency_ms


def _try_parse_json(raw: str) -> dict[str, Any] | list[Any] | None:
    try:
        val = json.loads(raw)
        if isinstance(val, (dict, list)):
            return val
    except Exception:
        pass
    return None


def _summarize_safe_dict(data: dict[str, Any]) -> dict[str, Any]:
    """Keep non-secret telemetry keys from JSON responses."""
    blocked_key_parts = ("token", "secret", "password", "key", "credential", "cookie")
    out: dict[str, Any] = {}
    for k, v in data.items():
        if any(bad in k.lower() for bad in blocked_key_parts):
            out[k] = "[REDACTED]"
        elif isinstance(v, dict):
            out[k] = _summarize_safe_dict(v)
        elif isinstance(v, str):
            out[k] = mask_secrets(v)
        else:
            out[k] = v
    return out


def _condition_state(svc_or_job: dict[str, Any], cond_type: str) -> str:
    term = svc_or_job.get("terminalCondition") or {}
    if term.get("type") == cond_type:
        return str(term.get("state") or "UNKNOWN")
    for cond in svc_or_job.get("conditions") or []:
        if cond.get("type") == cond_type:
            return str(cond.get("state") or "UNKNOWN")
    return "MISSING"


def _format_v2_traffic(svc: dict[str, Any]) -> str:
    items = svc.get("trafficStatuses") or svc.get("traffic") or []
    parts: list[str] = []
    for item in items:
        pct = item.get("percent", 0)
        rev = str(item.get("revision") or "").rsplit("/", 1)[-1]
        if not rev:
            rev = "latest" if "LATEST" in str(item.get("type", "")) else "unknown"
        parts.append(f"{pct}%->{rev}")
    return ", ".join(parts) if parts else "none"


def check_service(
    project: str,
    spec: ServiceSpec,
    access_token: str,
    id_token: str | None,
    id_token_mode: str,
    http_timeout: float,
) -> dict[str, Any]:
    """Verify Cloud Run service metadata, active revision, auth posture, health, and readiness."""
    result: dict[str, Any] = {
        "name": spec.name,
        "region": spec.region,
        "critical": spec.critical,
        "iam_protected": spec.iam_protected,
        "passed": False,
        "errors": [],
        "warnings": [],
    }

    svc_url = f"https://run.googleapis.com/v2/projects/{project}/locations/{spec.region}/services/{spec.name}"
    try:
        svc = gcp_api_request("GET", svc_url, access_token, timeout=http_timeout)
    except Exception as exc:
        result["errors"].append(str(exc))
        return result

    url = str(svc.get("uri") or "").rstrip("/")
    ready_state = _condition_state(svc, "Ready")
    cfg_state = _condition_state(svc, "ConfigurationsReady")
    route_state = _condition_state(svc, "RoutesReady")
    latest_ready = str(svc.get("latestReadyRevision") or "").rsplit("/", 1)[-1]
    latest_created = str(svc.get("latestCreatedRevision") or "").rsplit("/", 1)[-1]
    traffic_split = _format_v2_traffic(svc)
    ingress = str(svc.get("ingress") or "UNKNOWN")

    result.update({
        "url": url,
        "ingress": ingress,
        "ready": ready_state,
        "configurations_ready": cfg_state,
        "routes_ready": route_state,
        "latest_ready_revision": latest_ready,
        "latest_created_revision": latest_created,
        "traffic_split": traffic_split,
    })

    if ready_state != "CONDITION_SUCCEEDED":
        result["errors"].append(f"Cloud Run Ready={ready_state}")
    if latest_created and latest_ready and latest_created != latest_ready:
        result["warnings"].append(f"Latest created ({latest_created}) != latest ready ({latest_ready})")
    if not url:
        result["errors"].append("Missing service uri")
        return result

    # 1. Fail-closed auth posture check (unauthenticated probe)
    if spec.unauth_check_path:
        u_code, _, u_snippet, u_ms = http_get_json(url + spec.unauth_check_path, timeout=http_timeout)
        result["unauth_probe"] = {
            "path": spec.unauth_check_path,
            "http_status": u_code,
            "latency_ms": u_ms,
        }
        if u_code not in spec.expected_unauth_codes:
            result["errors"].append(
                f"Auth fail-closed check {spec.unauth_check_path} expected {spec.expected_unauth_codes}, got HTTP {u_code} ({u_snippet})"
            )

    # 2. In-memory IAM bearer header (never printed or logged)
    auth_headers: dict[str, str] | None = None
    if spec.iam_protected:
        result["iam_token_mode"] = id_token_mode
        if not id_token:
            result["errors"].append(f"Unable to mint IAM identity token ({id_token_mode})")
            return result
        auth_headers = {"Authorization": f"Bearer {id_token}"}

    # 3. Health probe
    h_code, h_json, h_snippet, h_ms = http_get_json(url + spec.health_path, headers=auth_headers, timeout=http_timeout)
    h_status_val = ""
    if isinstance(h_json, dict) and "status" in h_json:
        h_status_val = str(h_json.get("status", "")).strip().lower()
    result["health_probe"] = {
        "path": spec.health_path,
        "http_status": h_code,
        "latency_ms": h_ms,
        "body_status": h_status_val or None,
        "details": _summarize_safe_dict(h_json) if isinstance(h_json, dict) else None,
    }
    if h_code != 200:
        result["errors"].append(f"Health {spec.health_path} returned HTTP {h_code}: {h_snippet}")
    elif spec.expected_health_statuses and h_status_val not in spec.expected_health_statuses:
        result["errors"].append(
            f"Health {spec.health_path} body status={h_status_val!r} not in {spec.expected_health_statuses}"
        )

    # 4. Readiness probe
    if spec.readiness_path:
        r_code, r_json, r_snippet, r_ms = http_get_json(
            url + spec.readiness_path, headers=auth_headers, timeout=http_timeout
        )
        result["readiness_probe"] = {
            "path": spec.readiness_path,
            "http_status": r_code,
            "latency_ms": r_ms,
            "details": _summarize_safe_dict(r_json) if isinstance(r_json, dict) else None,
        }
        if r_code != 200:
            result["errors"].append(f"Readiness {spec.readiness_path} returned HTTP {r_code}: {r_snippet}")
        elif isinstance(r_json, dict):
            if spec.name == "seo-waterfall-v2-runner":
                band = str(r_json.get("readiness_band", ""))
                wiring_ok = r_json.get("wiring_audit_passed")
                if band and band != "PRODUCTION_READY":
                    result["errors"].append(f"Waterfall readiness_band={band!r}")
                if wiring_ok is False:
                    result["errors"].append("Waterfall wiring_audit_passed=False")
                depleted = ((r_json.get("circuit_breaker") or {}).get("active_depleted_count")) or 0
                if depleted:
                    result["warnings"].append(f"{depleted} model(s) currently in circuit-breaker cooldown")
            elif spec.name == "langflow-v2":
                db_ok = str(r_json.get("db", "")).lower()
                if db_ok and db_ok != "ok":
                    result["errors"].append(f"langflow-v2 /health_check db={db_ok!r}")

    # 5. Extra read-only config probe (e.g. search-silo-api /ui/config)
    if spec.extra_get_path:
        e_code, e_json, e_snippet, e_ms = http_get_json(
            url + spec.extra_get_path, headers=auth_headers, timeout=http_timeout
        )
        result["extra_probe"] = {
            "path": spec.extra_get_path,
            "http_status": e_code,
            "latency_ms": e_ms,
            "details": _summarize_safe_dict(e_json) if isinstance(e_json, dict) else None,
        }
        if e_code != 200:
            result["errors"].append(f"Extra GET {spec.extra_get_path} returned HTTP {e_code}: {e_snippet}")
        elif isinstance(e_json, dict) and spec.name == "search-silo-api":
            lf_cfg = e_json.get("langfuse") or {}
            if not lf_cfg.get("enabled"):
                result["warnings"].append("search-silo-api /ui/config reports langfuse.enabled=false")

    result["passed"] = len(result["errors"]) == 0
    return result


def check_job(project: str, spec: JobSpec, access_token: str, http_timeout: float) -> dict[str, Any]:
    """Inspect Cloud Run Job status and its last 5 executions via Cloud Run v2 REST."""
    result: dict[str, Any] = {
        "name": spec.name,
        "region": spec.region,
        "critical": spec.critical,
        "passed": False,
        "errors": [],
        "warnings": [],
    }
    job_url = f"https://run.googleapis.com/v2/projects/{project}/locations/{spec.region}/jobs/{spec.name}"
    try:
        job = gcp_api_request("GET", job_url, access_token, timeout=http_timeout)
    except Exception as exc:
        result["errors"].append(str(exc))
        return result

    ready_state = _condition_state(job, "Ready")
    latest_exec = job.get("latestCreatedExecution") or {}
    completion_status = str(latest_exec.get("completionStatus") or "UNKNOWN")

    execs: list[dict[str, Any]] = []
    try:
        exec_data = gcp_api_request("GET", f"{job_url}/executions?pageSize=5", access_token, timeout=http_timeout)
        for ex in exec_data.get("executions") or []:
            term = ex.get("terminalCondition") or {}
            execs.append({
                "name": str(ex.get("name") or "").rsplit("/", 1)[-1],
                "createTime": ex.get("createTime"),
                "completionTime": ex.get("completionTime"),
                "succeededCount": ex.get("succeededCount", 0),
                "failedCount": ex.get("failedCount", 0),
                "runningCount": ex.get("runningCount", 0),
                "state": term.get("state"),
                "message": term.get("message"),
            })
    except Exception as exc:
        result["warnings"].append(f"Could not list executions: {exc}")

    result.update({
        "ready": ready_state,
        "execution_count": job.get("executionCount", 0),
        "latest_execution": latest_exec,
        "recent_executions": execs,
    })

    if ready_state != "CONDITION_SUCCEEDED":
        result["errors"].append(f"Job Ready={ready_state}")
    if completion_status not in ("EXECUTION_SUCCEEDED", "EXECUTION_RUNNING"):
        result["errors"].append(f"Latest execution completionStatus={completion_status}")

    result["passed"] = len(result["errors"]) == 0
    return result


def check_schedulers(project: str, access_token: str, http_timeout: float) -> list[dict[str, Any]]:
    """List and evaluate SEO-related Cloud Scheduler jobs across target regions."""
    records: list[dict[str, Any]] = []
    for location in SCHEDULER_LOCATIONS:
        url = f"https://cloudscheduler.googleapis.com/v1/projects/{project}/locations/{location}/jobs?pageSize=50"
        data = gcp_api_request("GET", url, access_token, timeout=http_timeout)
        for job in data.get("jobs") or []:
            full_name = str(job.get("name") or "")
            short_name = full_name.rsplit("/", 1)[-1]
            http_uri = str((job.get("httpTarget") or {}).get("uri") or "")
            haystack = f"{short_name} {http_uri}".lower()
            if not any(kw in haystack for kw in SCHEDULER_NAME_KEYWORDS):
                continue

            state = str(job.get("state") or "UNKNOWN")
            status_obj = job.get("status") or {}
            status_code = status_obj.get("code")
            errors: list[str] = []
            if state != "ENABLED":
                errors.append(f"Scheduler state={state}")
            if status_code not in (None, 0):
                errors.append(
                    f"Last attempt status code={status_code} ({mask_secrets(str(status_obj.get('message', '')))})"
                )

            records.append({
                "name": short_name,
                "location": location,
                "schedule": job.get("schedule"),
                "timeZone": job.get("timeZone"),
                "state": state,
                "lastAttemptTime": job.get("lastAttemptTime"),
                "status_code": status_code if status_code is not None else 0,
                "target_uri": http_uri,
                "passed": len(errors) == 0,
                "errors": errors,
            })
    return records


def _freshness_to_iso(freshness: str) -> str:
    """Convert a freshness string like '7d' or '24h' into an RFC3339 UTC timestamp."""
    match = re.fullmatch(r"(\d+)([smhd])", freshness.strip().lower())
    if not match:
        delta = dt.timedelta(days=7)
    else:
        val, unit = int(match.group(1)), match.group(2)
        unit_map = {
            "s": dt.timedelta(seconds=val),
            "m": dt.timedelta(minutes=val),
            "h": dt.timedelta(hours=val),
            "d": dt.timedelta(days=val),
        }
        delta = unit_map[unit]
    cutoff = dt.datetime.now(dt.timezone.utc) - delta
    return cutoff.strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch_recent_logs(
    project: str,
    access_token: str,
    resource_type: str,
    label_key: str,
    resource_name: str,
    freshness: str,
    limit: int,
    http_timeout: float,
) -> dict[str, Any]:
    """Fetch last N WARNING/ERROR Cloud Logging entries via logging.googleapis.com/v2."""
    cutoff_iso = _freshness_to_iso(freshness)
    log_filter = (
        f'resource.type="{resource_type}" AND '
        f'resource.labels.{label_key}="{resource_name}" AND '
        f'severity>=WARNING AND '
        f'timestamp>="{cutoff_iso}"'
    )
    payload = {
        "resourceNames": [f"projects/{project}"],
        "filter": log_filter,
        "orderBy": "timestamp desc",
        "pageSize": limit,
    }
    data = gcp_api_request(
        "POST",
        "https://logging.googleapis.com/v2/entries:list",
        access_token,
        body=payload,
        timeout=http_timeout,
    )
    entries = data.get("entries") or []
    error_count = 0
    warning_count = 0
    samples: list[dict[str, Any]] = []
    for entry in entries:
        sev = str(entry.get("severity") or "DEFAULT")
        if sev in ("ERROR", "CRITICAL", "ALERT", "EMERGENCY"):
            error_count += 1
        elif sev == "WARNING":
            warning_count += 1

        http_req = entry.get("httpRequest") or {}
        proto_status = (entry.get("protoPayload") or {}).get("status") or {}
        raw_msg = (
            entry.get("textPayload")
            or (entry.get("jsonPayload") or {}).get("message")
            or proto_status.get("message")
            or ""
        )
        msg_lines = mask_secrets(str(raw_msg)).strip().splitlines()
        summary = msg_lines[-1][:180] if msg_lines else ""
        samples.append({
            "timestamp": entry.get("timestamp"),
            "severity": sev,
            "revision": (entry.get("resource") or {}).get("labels", {}).get("revision_name"),
            "http_status": http_req.get("status"),
            "request_url": mask_secrets(str(http_req.get("requestUrl") or "")),
            "summary": summary,
        })

    return {
        "total": len(entries),
        "error_count": error_count,
        "warning_count": warning_count,
        "entries": samples,
    }


def print_table(headers: list[str], rows: list[list[str]]) -> None:
    """Print an ASCII fixed-width table."""
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))
    fmt = " | ".join(f"{{:<{w}}}" for w in widths)
    print(fmt.format(*headers))
    print("-+-".join("-" * w for w in widths))
    for row in rows:
        print(fmt.format(*row))


def render_human_report(report: dict[str, Any]) -> None:
    """Render concise tables and findings to stdout."""
    print(f"=== SEO Cloud Run E2E Smoke Report ({report['project']}) @ {report['checked_at']} ===")
    print()

    print("## Cloud Run Services")
    svc_rows: list[list[str]] = []
    for s in report["services"]:
        hp = s.get("health_probe") or {}
        rp = s.get("readiness_probe") or {}
        up = s.get("unauth_probe") or {}
        health_str = f"HTTP {hp.get('http_status', '-')}"
        if rp:
            health_str += f" | ready:{rp.get('http_status', '-')}"
        if up:
            health_str += f" | unauth:{up.get('http_status', '-')}"
        svc_rows.append([
            s["name"],
            s["region"],
            "PASS" if s["passed"] else "FAIL",
            s.get("ready", "-"),
            s.get("latest_ready_revision", "-"),
            s.get("traffic_split", "-"),
            health_str,
        ])
    print_table(
        ["Service", "Region", "Result", "Ready", "Active Revision", "Traffic", "Probes"],
        svc_rows,
    )
    print()

    print("## Cloud Run Jobs")
    job_rows: list[list[str]] = []
    for j in report["jobs"]:
        le = j.get("latest_execution") or {}
        job_rows.append([
            j["name"],
            j["region"],
            "PASS" if j["passed"] else "FAIL",
            str(j.get("execution_count", "-")),
            str(le.get("name", "-")),
            str(le.get("completionStatus", "-")),
            str(le.get("completionTime") or le.get("completionTimestamp") or "-"),
        ])
    print_table(
        ["Job", "Region", "Result", "Executions", "Latest Execution", "Status", "Completed At"],
        job_rows,
    )
    print()

    print("## Cloud Scheduler Jobs (search-silo / waterfall / seo)")
    sched_rows: list[list[str]] = []
    for sc in report["schedulers"]:
        sched_rows.append([
            sc["name"],
            sc["location"],
            "PASS" if sc["passed"] else "FAIL",
            sc["state"],
            str(sc["schedule"]),
            str(sc["status_code"]),
            str(sc.get("lastAttemptTime") or "-"),
        ])
    print_table(
        ["Scheduler", "Location", "Result", "State", "Cron (UTC)", "LastCode", "Last Attempt"],
        sched_rows,
    )
    print()

    if report.get("logs"):
        print(f"## Recent Cloud Logging Warnings/Errors (freshness={report['log_freshness']}, limit={report['log_limit']})")
        log_rows: list[list[str]] = []
        for target, info in report["logs"].items():
            latest = info["entries"][0] if info["entries"] else {}
            latest_desc = "-"
            if latest:
                latest_desc = f"{latest.get('timestamp')} [{latest.get('severity')}] HTTP={latest.get('http_status')} {latest.get('summary', '')}"[:95]
            log_rows.append([
                target,
                str(info["error_count"]),
                str(info["warning_count"]),
                latest_desc,
            ])
        print_table(["Resource", "Errors", "Warnings", "Most Recent Entry"], log_rows)
        print()

    warnings = report["warnings"]
    failures = report["failures"]
    if warnings:
        print("## Warnings")
        for w in warnings:
            print(f"- {w}")
        print()
    if failures:
        print("## Failures")
        for f in failures:
            print(f"- {f}")
        print()

    print(f"OVERALL: {'PASS' if report['overall_passed'] else 'FAIL'} (failures={len(failures)}, warnings={len(warnings)})")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Non-destructive Cloud Run E2E smoke test for leadenrich-a2b9d.")
    parser.add_argument("--project", default=DEFAULT_PROJECT, help=f"GCP project ID (default: {DEFAULT_PROJECT})")
    parser.add_argument("--timeout", type=float, default=20.0, help="HTTP probe timeout in seconds (default: 20)")
    parser.add_argument("--gcloud-timeout", type=float, default=360.0, help="gcloud auth token timeout in seconds (default: 360)")
    parser.add_argument("--no-logs", action="store_true", help="Skip Cloud Logging warning/error scan")
    parser.add_argument("--log-freshness", default="7d", help="Cloud Logging freshness window (default: 7d)")
    parser.add_argument("--log-limit", type=int, default=20, help="Max log entries per resource (default: 20)")
    parser.add_argument("--json", action="store_true", dest="json_stdout", help="Print JSON report to stdout")
    parser.add_argument("--json-out", default="", help="Write JSON report to a file path")
    args = parser.parse_args(argv)

    if args.project in FORBIDDEN_PROJECTS:
        print(f"REFUSED: project {args.project!r} is protected by immutability guard.", file=sys.stderr)
        return 2

    prefix = _find_gcloud_command()
    wf_audience = "https://seo-waterfall-v2-runner-lbrrkcqwvq-nw.a.run.app"

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as auth_pool:
        acc_future = auth_pool.submit(mint_access_token, prefix, args.gcloud_timeout)
        id_future = auth_pool.submit(mint_identity_token, prefix, wf_audience, args.gcloud_timeout)
        access_token = acc_future.result()
        id_token, id_token_mode = id_future.result()

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        svc_futures = [
            pool.submit(
                check_service,
                args.project,
                spec,
                access_token,
                id_token if spec.iam_protected else None,
                id_token_mode if spec.iam_protected else "",
                args.timeout,
            )
            for spec in SEO_SERVICES
        ]
        job_futures = [pool.submit(check_job, args.project, jspec, access_token, args.timeout) for jspec in SEO_JOBS]
        sched_future = pool.submit(check_schedulers, args.project, access_token, args.timeout)

        log_futures: list[tuple[str, concurrent.futures.Future[dict[str, Any]]]] = []
        if not args.no_logs:
            for spec in SEO_SERVICES:
                log_futures.append((
                    spec.name,
                    pool.submit(
                        fetch_recent_logs,
                        args.project, access_token, "cloud_run_revision", "service_name", spec.name,
                        args.log_freshness, args.log_limit, args.timeout,
                    ),
                ))
            for jspec in SEO_JOBS:
                log_futures.append((
                    jspec.name,
                    pool.submit(
                        fetch_recent_logs,
                        args.project, access_token, "cloud_run_job", "job_name", jspec.name,
                        args.log_freshness, args.log_limit, args.timeout,
                    ),
                ))

        services_report = [f.result() for f in svc_futures]
        jobs_report = [f.result() for f in job_futures]
        schedulers_report = sched_future.result()
        logs_report: dict[str, Any] = {name: fut.result() for name, fut in log_futures}

    failures: list[str] = []
    warnings: list[str] = []
    for s in services_report:
        for err in s["errors"]:
            if s["critical"]:
                failures.append(f"service:{s['name']}: {err}")
            else:
                warnings.append(f"service:{s['name']}: {err}")
        for warn in s["warnings"]:
            warnings.append(f"service:{s['name']}: {warn}")

    for j in jobs_report:
        for err in j["errors"]:
            if j["critical"]:
                failures.append(f"job:{j['name']}: {err}")
            else:
                warnings.append(f"job:{j['name']}: {err}")
        for warn in j["warnings"]:
            warnings.append(f"job:{j['name']}: {warn}")

    for sc in schedulers_report:
        for err in sc["errors"]:
            failures.append(f"scheduler:{sc['name']} ({sc['location']}): {err}")

    if not schedulers_report:
        failures.append("No SEO/search-silo/waterfall Cloud Scheduler jobs discovered")

    overall_passed = len(failures) == 0
    report: dict[str, Any] = {
        "project": args.project,
        "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "overall_passed": overall_passed,
        "log_freshness": args.log_freshness,
        "log_limit": args.log_limit,
        "services": services_report,
        "jobs": jobs_report,
        "schedulers": schedulers_report,
        "logs": logs_report,
        "warnings": warnings,
        "failures": failures,
    }

    if args.json_out:
        out_path = pathlib.Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    if args.json_stdout:
        print(json.dumps(report, indent=2))
    else:
        render_human_report(report)

    return 0 if overall_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
