#!/usr/bin/env python3
"""Read Search Silo planned pages from GCS (`gs://redbuilt-websites-search-silo/briefs/<project>/`).

Strictly read-only on the GCS bucket: uses the active Google Cloud identity
(GCE/Cloud Run metadata server first, falling back locally to `gcloud auth print-access-token`).
Zero `silo-app/` imports, zero external pip dependencies (Python stdlib only).

CLI:
    python search_silo_pages.py run <project> [--page ID] [--priority high|medium|low]
                                [--dry-run | --go] [--bucket BUCKET]
                                [--state-file PATH] [--output-dir DIR]
    python search_silo_pages.py export-zip <project> --out <PATH.zip>
                                [--priority high|medium|low] [--bucket BUCKET]
"""

from __future__ import annotations

import argparse
import copy
import importlib.util
import inspect
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Callable

DEFAULT_BUCKET = "redbuilt-websites-search-silo"
METADATA_TOKEN_URL = (
    "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
)
METADATA_EMAIL_URL = (
    "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/email"
)
GCS_API_BASE = "https://storage.googleapis.com/storage/v1/b"

SCRIPT_DIR = Path(__file__).resolve().parent
WATERFALL_ROOT = SCRIPT_DIR.parent
DEFAULT_STATE_PATH = WATERFALL_ROOT / "data" / "local_state" / "search_silo_pages_state.json"
DEFAULT_OUTPUT_ROOT = WATERFALL_ROOT / "data" / "local_articles"

PRIORITIES: tuple[str, ...] = ("high", "medium", "low")
PRIORITY_RANK: dict[str, int] = {"high": 0, "medium": 1, "low": 2}
OWNER_SOURCE = "entered by the site owner in Search Silo"
PLACEHOLDER_RE = re.compile(r"\b(todo|tbd|lorem)\b", re.IGNORECASE)
TOPICS_RE = re.compile(r"Topics: (.+?)\.(?=\s+[A-Z]|\s*$)")
MAIN_KEYWORD_RE = re.compile(r"Main keyword:(.*?)\.(?=\s|$)")
TYPE_NAMES: dict[type, str] = {
    str: "text",
    bool: "true or false",
    list: "a list",
    dict: "an object",
}
HANDOFF_SHAPE: dict[str, Any] = {
    "_meta": {
        "label": str,
        "created_at": str,
        "map_page": str,
        "priority": str,
        "synthetic": bool,
    },
    "user_input": {
        "raw_brief": str,
        "first_party_evidence": list,
    },
    "research_brief": {
        "keyword": str,
        "own_domain": str,
        "country": str,
        "generated_at": str,
        "data_completeness": dict,
        "serp": dict,
        "own": dict,
        "competitors": list,
        "benchmark": dict,
        "gaps": list,
        "ai_citations": dict,
        "missing_data": list,
    },
}


class SearchSiloError(RuntimeError):
    """Error reading or validating Search Silo handoff data."""


class BucketAccessDeniedError(SearchSiloError):
    """Raised when GCS returns HTTP 401/403 or no Google Cloud identity is available."""

    def __init__(
        self,
        *,
        bucket: str,
        status_code: int,
        account: str,
        object_name: str = "",
        detail: str = "",
    ) -> None:
        self.bucket = bucket
        self.status_code = status_code
        self.account = account or "unknown"
        self.object_name = object_name
        target = f"gs://{bucket}/{object_name}" if object_name else f"gs://{bucket}"
        extra = f" ({detail})" if detail else ""
        msg = (
            f"Bucket access denied (HTTP {status_code}) for {target} "
            f"using Google Cloud account '{self.account}'{extra}. "
            f"SERVICE ACCOUNT NEEDED: {self.account}"
        )
        super().__init__(msg)


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse HTTP redirects so Bearer tokens never leak to another host."""

    def redirect_request(
        self,
        req: Any,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> None:
        return None


_GCS_NO_REDIRECT_OPENER = urllib.request.build_opener(_NoRedirectHandler)


def get_default_bucket() -> str:
    """Return the configured GCS bucket name from SEARCH_SILO_BUCKET or the default."""
    return (os.environ.get("SEARCH_SILO_BUCKET") or DEFAULT_BUCKET).strip() or DEFAULT_BUCKET


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {token!r}")


def _parse_json_bytes(data: bytes, what: str) -> Any:
    try:
        return json.loads(data.decode("utf-8"), parse_constant=_reject_non_finite_constant)
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise SearchSiloError(f"{what} is not valid UTF-8 JSON: {exc}") from exc


def _validate_identifier(raw: str, label: str) -> str:
    val = str(raw or "").strip().strip("/")
    if not val or "\x00" in val or "/" in val or "\\" in val or ".." in val:
        raise ValueError(f"Invalid {label}: {raw!r}")
    return val


# ---------------------------------------------------------------------------
# Google Cloud identity auth (metadata server -> gcloud CLI fallback)
# ---------------------------------------------------------------------------


def _find_gcloud_binary() -> str | None:
    """Locate the gcloud CLI executable cleanly across platforms."""
    found = shutil.which("gcloud") or shutil.which("gcloud.cmd")
    if found:
        return found
    if os.name == "nt":
        return shutil.which("gcloud.cmd")
    return None


_TOKEN_CACHE: dict[str, Any] = {"token": "", "expires_at": 0.0}
_ACCOUNT_CACHE: dict[str, str] = {"account": ""}
_AUTH_LOCK = threading.Lock()


def _run_gcloud_command(args: list[str], *, timeout_s: float = 120.0) -> tuple[int, str]:
    gcloud_bin = _find_gcloud_binary()
    if not gcloud_bin:
        return 127, ""
    env = dict(os.environ)
    env["CLOUDSDK_CORE_DISABLE_PROMPTS"] = "1"
    try:
        proc = subprocess.run(
            [gcloud_bin, *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            env=env,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return proc.returncode, (proc.stdout or "").strip()


def _fetch_metadata_token(timeout_s: float = 2.0) -> tuple[str | None, float]:
    req = urllib.request.Request(
        METADATA_TOKEN_URL,
        headers={"Metadata-Flavor": "Google"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            tok = str(payload.get("access_token") or "").strip()
            ttl = max(60.0, float(payload.get("expires_in") or 1800.0) - 120.0)
            return (tok or None), min(ttl, 1200.0)
    except Exception:  # noqa: BLE001 - metadata server unavailable locally
        return None, 0.0


def _fetch_metadata_email(timeout_s: float = 2.0) -> str | None:
    req = urllib.request.Request(
        METADATA_EMAIL_URL,
        headers={"Metadata-Flavor": "Google"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            email = resp.read().decode("utf-8").strip()
            return email or None
    except Exception:  # noqa: BLE001
        return None


def get_active_gcp_account() -> str:
    """Return the active service account or gcloud account email (never raises)."""
    with _AUTH_LOCK:
        if _ACCOUNT_CACHE["account"]:
            return _ACCOUNT_CACHE["account"]
    email = _fetch_metadata_email()
    if email:
        with _AUTH_LOCK:
            _ACCOUNT_CACHE["account"] = email
        return email
    rc, out = _run_gcloud_command(["config", "get-value", "account"], timeout_s=120.0)
    if rc == 0 and out and out != "(unset)":
        acct = out.splitlines()[0].strip()
        with _AUTH_LOCK:
            _ACCOUNT_CACHE["account"] = acct
        return acct
    return "unknown"


def get_gcp_access_token() -> str:
    """Obtain an OAuth2 access token from GCE/Cloud Run metadata or local gcloud."""
    now = time.monotonic()
    with _AUTH_LOCK:
        if _TOKEN_CACHE["token"] and now < float(_TOKEN_CACHE["expires_at"]):
            return str(_TOKEN_CACHE["token"])

    token, ttl = _fetch_metadata_token()
    if token:
        with _AUTH_LOCK:
            _TOKEN_CACHE["token"] = token
            _TOKEN_CACHE["expires_at"] = time.monotonic() + ttl
        return token

    rc, out = _run_gcloud_command(["auth", "print-access-token"], timeout_s=120.0)
    if rc == 0 and out:
        tok = out.splitlines()[0].strip()
        if tok:
            with _AUTH_LOCK:
                _TOKEN_CACHE["token"] = tok
                _TOKEN_CACHE["expires_at"] = time.monotonic() + 600.0
            return tok
    raise BucketAccessDeniedError(
        bucket=get_default_bucket(),
        status_code=401,
        account=get_active_gcp_account(),
        detail="no GCE metadata server token or local gcloud access token available",
    )


def _gcs_http_get(
    url: str,
    *,
    timeout_s: float = 20.0,
    token_provider: Callable[[], str] | None = None,
) -> tuple[int, bytes]:
    if not url.startswith(GCS_API_BASE):
        raise ValueError(f"Refused non-GCS API URL: {url!r}")
    token = token_provider() if token_provider is not None else get_gcp_access_token()
    if not token:
        raise BucketAccessDeniedError(
            bucket=get_default_bucket(),
            status_code=401,
            account=get_active_gcp_account(),
            detail="empty access token from token_provider",
        )
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        method="GET",
    )
    try:
        with _GCS_NO_REDIRECT_OPENER.open(req, timeout=timeout_s) as resp:
            return int(resp.status), resp.read()
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read()
        except Exception:  # noqa: BLE001
            body = b""
        return int(exc.code), body
    except urllib.error.URLError as exc:
        raise SearchSiloError(f"GCS request failed: {exc.reason}") from exc


def _call_fetcher(
    url: str,
    *,
    bucket: str,
    object_name: str = "",
    fetcher: Callable[..., Any] | None = None,
    account_resolver: Callable[[], str] | None = None,
) -> tuple[int, bytes]:
    try:
        if fetcher is None:
            status, raw = _gcs_http_get(url)
        else:
            res = fetcher(url)
            if isinstance(res, tuple) and len(res) == 2:
                status, raw = int(res[0]), res[1]
            else:
                raise TypeError("fetcher(url) must return a (status_code, body) 2-tuple")
    except urllib.error.HTTPError as exc:
        status = int(exc.code)
        try:
            raw = exc.read()
        except Exception:  # noqa: BLE001
            raw = b""
    except BucketAccessDeniedError as exc:
        if exc.bucket == bucket and (not object_name or exc.object_name == object_name):
            raise
        account = exc.account or (account_resolver() if account_resolver else get_active_gcp_account())
        raise BucketAccessDeniedError(
            bucket=bucket,
            status_code=exc.status_code,
            account=account,
            object_name=object_name,
        ) from exc

    if isinstance(raw, str):
        raw_bytes = raw.encode("utf-8")
    elif isinstance(raw, (bytes, bytearray)):
        raw_bytes = bytes(raw)
    elif isinstance(raw, (dict, list)):
        raw_bytes = json.dumps(raw, ensure_ascii=False, allow_nan=False).encode("utf-8")
    else:
        raw_bytes = b"" if raw is None else str(raw).encode("utf-8")

    if status in (401, 403):
        account = account_resolver() if account_resolver else get_active_gcp_account()
        raise BucketAccessDeniedError(
            bucket=bucket,
            status_code=status,
            account=account,
            object_name=object_name,
        )
    return status, raw_bytes


def _list_url(bucket: str, prefix: str, page_token: str = "") -> str:
    params: dict[str, str] = {"prefix": prefix}
    if page_token:
        params["pageToken"] = page_token
    qs = urllib.parse.urlencode(params)
    return f"{GCS_API_BASE}/{urllib.parse.quote(bucket, safe='')}/o?{qs}"


def _object_url(bucket: str, object_name: str, *, alt_media: bool = False) -> str:
    base = (
        f"{GCS_API_BASE}/{urllib.parse.quote(bucket, safe='')}"
        f"/o/{urllib.parse.quote(object_name, safe='')}"
    )
    return f"{base}?alt=media" if alt_media else base


# ---------------------------------------------------------------------------
# Pure handoff contract validation (copied cleanly from Search Silo contract)
# ---------------------------------------------------------------------------


def _domain_of(url: str) -> str:
    try:
        host = urllib.parse.urlparse(url if "//" in url else "//" + url).netloc.lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def _dict(obj: Any, key: str) -> dict[str, Any]:
    val = obj.get(key) if isinstance(obj, dict) else None
    return val if isinstance(val, dict) else {}


def _list(obj: Any, key: str) -> list[Any]:
    val = obj.get(key) if isinstance(obj, dict) else None
    return val if isinstance(val, list) else []


def _value(obj: Any, key: str) -> Any:
    return obj.get(key) if isinstance(obj, dict) else None


def _shape_problems(obj: Any, spec: dict[str, Any], where: str) -> list[str]:
    if not isinstance(obj, dict):
        return [f"{where or 'The case'} should be an object."]
    out: list[str] = []
    for key, want in spec.items():
        name = f"{where}.{key}" if where else key
        if key not in obj:
            out.append(f"{name} is missing.")
        elif isinstance(want, dict):
            out += _shape_problems(obj[key], want, name)
        elif isinstance(want, type):
            if want is not bool and isinstance(obj[key], bool):
                out.append(f"{name} should be {TYPE_NAMES[want]}, found bool.")
            elif not isinstance(obj[key], want):
                out.append(
                    f"{name} should be {TYPE_NAMES[want]}, found {type(obj[key]).__name__}."
                )
    return out


def _keyword_problems(ui: dict[str, Any], rb: dict[str, Any]) -> list[str]:
    out: list[str] = []
    kw = rb.get("keyword")
    if isinstance(kw, str) and not kw.strip():
        out.append("The primary keyword (research_brief.keyword) is empty.")
    raw = ui.get("raw_brief")
    if isinstance(raw, str):
        main = MAIN_KEYWORD_RE.search(raw)
        if main is None:
            out.append("The brief has no 'Main keyword' sentence.")
        elif not main.group(1).strip():
            out.append("The 'Main keyword' in the brief is empty.")
    return out


def _sections(raw: str) -> list[str]:
    found = TOPICS_RE.search(raw)
    return [s.strip() for s in found.group(1).split(";") if s.strip()] if found else []


def _section_problems(ui: dict[str, Any]) -> list[str]:
    raw = ui.get("raw_brief")
    if not isinstance(raw, str):
        return []
    names = _sections(raw)
    if not names:
        return ["The brief has no Topics list, so there are no section names to check."]
    counts = Counter(n.lower() for n in names)
    return [
        f'Section name "{d}" appears more than once in Topics (case does not matter).'
        for d in sorted(k for k, n in counts.items() if n > 1)
    ]


def _urls(ui: dict[str, Any], rb: dict[str, Any]) -> list[tuple[str, Any]]:
    found: list[tuple[str, Any]] = []
    engines = _dict(rb, "serp").get("engines")
    for engine, rows in (engines if isinstance(engines, dict) else {}).items():
        for i, row in enumerate(rows if isinstance(rows, list) else []):
            found.append((f"research_brief.serp.engines.{engine}[{i}].url", _value(row, "url")))
    for i, comp in enumerate(_list(rb, "competitors")):
        found.append((f"research_brief.competitors[{i}].url", _value(comp, "url")))
    ranking = _dict(rb, "own").get("ranking_url")
    if ranking is not None:
        found.append(("research_brief.own.ranking_url", ranking))
    if "site_url" in ui:
        found.append(("user_input.site_url", ui["site_url"]))
    return found


def _url_problems(ui: dict[str, Any], rb: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for where, url in _urls(ui, rb):
        if not (isinstance(url, str) and url.startswith(("http://", "https://"))):
            out.append(
                f"{where} is not a web address starting with http:// or https://: {url!r}."
            )
    return out


def _evidence_problems(ui: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for i, item in enumerate(_list(ui, "first_party_evidence")):
        where = f"user_input.first_party_evidence[{i}]"
        if not isinstance(item, dict) or item.get("type") != "owner_statement":
            out.append(f"{where} is not an owner statement.")
        elif not isinstance(item.get("statement"), str) or not item["statement"].strip():
            out.append(f"{where} has no statement text.")
        elif item.get("source") != OWNER_SOURCE:
            out.append(f"{where} does not say it was entered by the site owner.")
    return out


def _placeholder_problems(value: Any, where: str) -> list[str]:
    if isinstance(value, dict):
        return [
            p
            for k, v in value.items()
            for p in _placeholder_problems(v, f"{where}.{k}" if where else str(k))
        ]
    if isinstance(value, list):
        return [
            p
            for i, v in enumerate(value)
            for p in _placeholder_problems(v, f"{where}[{i}]")
        ]
    if isinstance(value, str):
        found = PLACEHOLDER_RE.search(value)
        if found:
            return [f"{where or 'The case'} contains placeholder text '{found.group(0)}'."]
    return []


def _same(a: Any, b: Any) -> bool:
    numbers = (int, float)
    if (
        isinstance(a, bool)
        or isinstance(b, bool)
        or not isinstance(a, numbers)
        or not isinstance(b, numbers)
    ):
        return a == b
    return abs(a - b) < 1e-6


def _gap_problems(rb: dict[str, Any], bench: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for i, gap in enumerate(_list(rb, "gaps")):
        if not isinstance(gap, dict):
            continue
        where = f"research_brief.gaps[{i}]"
        issue = gap.get("issue")
        if "competitor_median" in gap and isinstance(issue, str) and issue in bench:
            if not _same(gap["competitor_median"], bench[issue]):
                out.append(
                    f"{where} gives a competitor median of {gap['competitor_median']}, "
                    f"but the benchmark for {issue} is {bench[issue]}."
                )
    return out


def _own_problems(rb: dict[str, Any]) -> list[str]:
    out: list[str] = []
    own = _dict(rb, "own")
    own_domain = _domain_of(rb.get("own_domain") or "")
    engines = _dict(rb, "serp").get("engines")
    engines = engines if isinstance(engines, dict) else {}
    for engine, pos in _dict(own, "positions").items():
        rows = engines.get(engine) if isinstance(engines.get(engine), list) else []
        if not any(
            isinstance(r, dict)
            and r.get("position") == pos
            and _domain_of(r.get("domain") or "") == own_domain
            for r in rows
        ):
            out.append(
                f"own.positions.{engine} is {pos}, but the SERP list in the file has no own-domain result there."
            )
    for engine, entry in _dict(rb, "ai_citations").items():
        if isinstance(entry, dict):
            domains = entry.get("cited_domains") or []
            expected = any(
                _domain_of(d) == _domain_of(own_domain)
                for d in domains
                if isinstance(d, str)
            )
            if entry.get("own_cited") != expected:
                out.append(f"ai_citations.{engine}.own_cited does not match its cited_domains.")
    return out


def _completeness_problems(rb: dict[str, Any], measured: list[dict[str, Any]]) -> list[str]:
    own = _dict(rb, "own")
    engines = _dict(rb, "serp").get("engines")
    has_serp = isinstance(engines, dict) and any(
        isinstance(rows, list) and rows for rows in engines.values()
    )
    expected = {
        "serp": has_serp,
        "competitor_pages": bool(measured),
        "owned_metrics": own.get("search_console") is not None,
        "ai_citations": bool(_dict(rb, "ai_citations")),
    }
    out: list[str] = []
    for flag, want in expected.items():
        have = _dict(rb, "data_completeness").get(flag)
        if isinstance(have, bool) and have != want:
            out.append(
                f"data_completeness.{flag} is {have}, but the rest of the file says {want}."
            )
    return out


def _statistic_problems(rb: dict[str, Any]) -> list[str]:
    comps = [c for c in _list(rb, "competitors") if isinstance(c, dict)]
    measured = [c for c in comps if c.get("word_count") is not None]
    bench = _dict(rb, "benchmark")
    return (
        _gap_problems(rb, bench)
        + _own_problems(rb)
        + _completeness_problems(rb, measured)
    )


def check_handoff_page(page: dict[str, Any]) -> list[str]:
    """Return plain-language contract problems for one handoff case; [] means valid."""
    problems = _shape_problems(page, HANDOFF_SHAPE, "")
    if not isinstance(page, dict):
        return problems
    meta = _dict(page, "_meta")
    ui = _dict(page, "user_input")
    rb = _dict(page, "research_brief")
    if isinstance(meta.get("priority"), str) and meta["priority"] not in PRIORITIES:
        problems.append(
            f"_meta.priority is '{meta['priority']}', but it must be high, medium or low."
        )
    problems += _keyword_problems(ui, rb)
    problems += _section_problems(ui)
    problems += _url_problems(ui, rb)
    problems += _evidence_problems(ui)
    problems += _placeholder_problems(page, "")
    problems += _statistic_problems(rb)
    return problems


# ---------------------------------------------------------------------------
# Local state ledger (atomic read/write)
# ---------------------------------------------------------------------------


def _load_state(state_path: Path) -> dict[str, Any]:
    if not state_path.exists():
        return {"version": 1, "projects": {}}
    raw = state_path.read_bytes()
    if not raw.strip():
        return {"version": 1, "projects": {}}
    data = _parse_json_bytes(raw, f"state file {state_path}")
    if not isinstance(data, dict):
        raise SearchSiloError(f"State file {state_path} must be a JSON object")
    projects = data.get("projects")
    if not isinstance(projects, dict):
        data["projects"] = {}
    return data


def _save_state_atomic(state: dict[str, Any], state_path: Path) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(state, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{state_path.stem}.",
        suffix=".tmp",
        dir=str(state_path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(serialized)
        os.replace(tmp_path, state_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Bucket listing & page loading
# ---------------------------------------------------------------------------


def _list_bucket_objects(
    bucket: str,
    prefix: str,
    *,
    fetcher: Callable[..., Any] | None = None,
    account_resolver: Callable[[], str] | None = None,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    page_token = ""
    seen_tokens: set[str] = set()
    while True:
        url = _list_url(bucket, prefix, page_token=page_token)
        status, raw = _call_fetcher(
            url,
            bucket=bucket,
            object_name=prefix,
            fetcher=fetcher,
            account_resolver=account_resolver,
        )
        if status == 404:
            raise SearchSiloError(f"Bucket or prefix not found (HTTP 404): gs://{bucket}/{prefix}")
        if status >= 400:
            raise SearchSiloError(f"GCS listing failed with HTTP {status} for gs://{bucket}/{prefix}")
        payload = _parse_json_bytes(raw, f"GCS listing for gs://{bucket}/{prefix}")
        if not isinstance(payload, dict):
            raise SearchSiloError(f"Unexpected GCS listing response for gs://{bucket}/{prefix}")
        batch = payload.get("items") or []
        if isinstance(batch, list):
            for it in batch:
                if isinstance(it, dict) and isinstance(it.get("name"), str):
                    items.append(it)
        next_tok = str(payload.get("nextPageToken") or "").strip()
        if not next_tok or next_tok in seen_tokens:
            break
        seen_tokens.add(next_tok)
        page_token = next_tok
    return items


def _normalize_problem_entries(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    if isinstance(raw, str):
        return [raw.strip()] if raw.strip() else []
    if isinstance(raw, dict):
        return [json.dumps(raw, ensure_ascii=False, allow_nan=False)]
    return [str(raw).strip()] if str(raw).strip() else []


def _extract_handoff_problems(handoff_problems: Any, page_id: str) -> list[str]:
    """Match handoff_problems entries keyed by either `page-<id>.json` or `<id>`."""
    filename = f"page-{page_id}.json"
    found: list[str] = []
    if isinstance(handoff_problems, dict):
        for key in (filename, page_id):
            if key in handoff_problems:
                for item in _normalize_problem_entries(handoff_problems[key]):
                    if item not in found:
                        found.append(item)
    elif isinstance(handoff_problems, list):
        for entry in handoff_problems:
            if isinstance(entry, str) and entry in (filename, page_id):
                reason = f"listed under content_map.json handoff_problems ({entry})"
                if reason not in found:
                    found.append(reason)
            elif isinstance(entry, dict) and entry.get("id") in (filename, page_id):
                for item in _normalize_problem_entries(entry.get("problems") or entry.get("reason") or entry):
                    if item not in found:
                        found.append(item)
    return found


def _normalize_priority(raw: Any) -> str:
    val = str(raw or "").strip().lower()
    return val if val in PRIORITY_RANK else "low"


def _numeric_points(raw: Any) -> float:
    if isinstance(raw, bool) or raw is None:
        return 0.0
    try:
        return float(raw)
    except (TypeError, ValueError):
        return 0.0


def list_pages(
    project: str,
    *,
    bucket: str | None = None,
    fetcher: Callable[..., Any] | None = None,
    state_path: str | Path | None = None,
    account_resolver: Callable[[], str] | None = None,
) -> list[dict[str, Any]]:
    """List planned Search Silo pages for `project` ordered high -> medium -> low, points desc, id asc."""
    clean_project = _validate_identifier(project, "project")
    eff_bucket = (bucket or get_default_bucket()).strip()
    eff_state_path = Path(state_path) if state_path is not None else DEFAULT_STATE_PATH
    prefix = f"briefs/{clean_project}/"

    items = _list_bucket_objects(
        eff_bucket,
        prefix,
        fetcher=fetcher,
        account_resolver=account_resolver,
    )
    if not items:
        return []

    generations_by_file: dict[str, str] = {}
    for item in items:
        name = str(item.get("name") or "")
        basename = name[len(prefix):] if name.startswith(prefix) else name.rsplit("/", 1)[-1]
        if basename:
            generations_by_file[basename] = str(item.get("generation") or "")

    content_map: dict[str, Any] = {}
    cm_object = f"{prefix}content_map.json"
    cm_url = _object_url(eff_bucket, cm_object, alt_media=True)
    cm_status, cm_raw = _call_fetcher(
        cm_url,
        bucket=eff_bucket,
        object_name=cm_object,
        fetcher=fetcher,
        account_resolver=account_resolver,
    )
    if cm_status == 200:
        parsed_cm = _parse_json_bytes(cm_raw, f"gs://{eff_bucket}/{cm_object}")
        if not isinstance(parsed_cm, dict):
            raise SearchSiloError(f"gs://{eff_bucket}/{cm_object} must be a JSON object")
        content_map = parsed_cm
    elif cm_status != 404:
        raise SearchSiloError(
            f"Failed to read gs://{eff_bucket}/{cm_object} (HTTP {cm_status})"
        )

    state = _load_state(eff_state_path)
    project_state = state.get("projects", {}).get(clean_project, {})
    if not isinstance(project_state, dict):
        project_state = {}

    handoff_problems_map = content_map.get("handoff_problems")
    raw_pages = content_map.get("pages")
    entries: list[dict[str, Any]] = []
    if isinstance(raw_pages, list):
        entries = [p for p in raw_pages if isinstance(p, dict)]
    elif cm_status == 404:
        for fname in sorted(generations_by_file):
            if fname.startswith("page-") and fname.endswith(".json"):
                pid = fname[len("page-"):-len(".json")]
                if pid:
                    entries.append({"id": pid, "topic": pid, "priority": "low", "points": 0})

    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for entry in entries:
        page_id = str(entry.get("id") or entry.get("page_id") or "").strip()
        if not page_id or page_id in seen_ids:
            continue
        seen_ids.add(page_id)
        filename = f"page-{page_id}.json"
        generation = generations_by_file.get(filename, "")
        exists_in_bucket = filename in generations_by_file
        recorded = project_state.get(page_id)
        recorded_gen = (
            str(recorded.get("generation") or "")
            if isinstance(recorded, dict)
            else ""
        )
        processed = bool(generation and recorded_gen and recorded_gen == generation)
        problems = _extract_handoff_problems(handoff_problems_map, page_id)
        priority = _normalize_priority(entry.get("priority"))
        points = _numeric_points(entry.get("points"))

        results.append(
            {
                "id": page_id,
                "object_name": f"{prefix}{filename}",
                "topic": str(entry.get("topic") or page_id),
                "primary_keyword": str(entry.get("primary_keyword") or ""),
                "priority": priority,
                "points": entry.get("points", 0),
                "pillar": entry.get("pillar"),
                "links_to": list(entry.get("links_to") or [])
                if isinstance(entry.get("links_to"), list)
                else [],
                "generation": generation,
                "exists_in_bucket": exists_in_bucket,
                "processed": processed,
                "processed_generation": recorded_gen or None,
                "handoff_problems": problems,
                "has_problems": bool(problems),
                "_sort_points": points,
            }
        )

    results.sort(
        key=lambda row: (
            PRIORITY_RANK.get(row["priority"], 3),
            -row["_sort_points"],
            row["id"],
        )
    )
    for row in results:
        row.pop("_sort_points", None)
    return results


def load_page(
    project: str,
    page_id: str,
    *,
    bucket: str | None = None,
    fetcher: Callable[..., Any] | None = None,
    account_resolver: Callable[[], str] | None = None,
) -> dict[str, Any]:
    """Load `briefs/{project}/page-{page_id}.json` strictly, returning user_input & research_brief verbatim."""
    clean_project = _validate_identifier(project, "project")
    clean_page_id = _validate_identifier(page_id, "page_id")
    eff_bucket = (bucket or get_default_bucket()).strip()
    object_name = f"briefs/{clean_project}/page-{clean_page_id}.json"

    media_url = _object_url(eff_bucket, object_name, alt_media=True)
    status, raw = _call_fetcher(
        media_url,
        bucket=eff_bucket,
        object_name=object_name,
        fetcher=fetcher,
        account_resolver=account_resolver,
    )
    if status == 404:
        raise SearchSiloError(f"Page not found in bucket (HTTP 404): gs://{eff_bucket}/{object_name}")
    if status >= 400:
        raise SearchSiloError(
            f"Failed to download gs://{eff_bucket}/{object_name} (HTTP {status})"
        )

    payload = _parse_json_bytes(raw, f"gs://{eff_bucket}/{object_name}")
    if not isinstance(payload, dict):
        raise SearchSiloError(f"gs://{eff_bucket}/{object_name} must be a JSON object")

    generation = ""
    meta_url = _object_url(eff_bucket, object_name, alt_media=False)
    meta_status, meta_raw = _call_fetcher(
        meta_url,
        bucket=eff_bucket,
        object_name=object_name,
        fetcher=fetcher,
        account_resolver=account_resolver,
    )
    if meta_status == 200:
        try:
            meta_obj = _parse_json_bytes(meta_raw, f"metadata for gs://{eff_bucket}/{object_name}")
            if isinstance(meta_obj, dict) and "generation" in meta_obj:
                generation = str(meta_obj.get("generation") or "")
        except SearchSiloError:
            generation = ""

    return {
        "_meta": copy.deepcopy(payload.get("_meta")),
        "user_input": copy.deepcopy(payload.get("user_input")),
        "research_brief": copy.deepcopy(payload.get("research_brief")),
        "generation": generation,
    }


# ---------------------------------------------------------------------------
# Brief field extraction for local_generate_article invocation (read-only)
# ---------------------------------------------------------------------------


def _extract_raw_brief_metadata(raw_brief: str) -> dict[str, str]:
    """Read labeled sentences from Search Silo's `raw_brief` without mutating it."""
    text = str(raw_brief or "")

    def _capture(label: str) -> str:
        m = re.search(
            rf"(?:^|\s){re.escape(label)}\s*(.+?)\.(?=\s+[A-Z][a-zA-Z ]*:|\s*$)",
            text,
        )
        return m.group(1).strip() if m else ""

    topics = _capture("Topics")
    outcome = _capture("Target outcome")
    topics_outcome = topics
    if topics and outcome:
        topics_outcome = f"{topics} | Outcome: {outcome}"
    elif outcome:
        topics_outcome = f"Outcome: {outcome}"

    market = _capture("Market")
    areas = _capture("Areas")
    location = areas or (market.split(",")[0].strip() if market else "") or "Global"

    return {
        "site_description": _capture("Site"),
        "archetype": _capture("Page type") or "informational_blog",
        "keyword": _capture("Main keyword"),
        "topics_outcome": topics_outcome,
        "location": location,
    }


def _load_local_generate_article() -> Any:
    path = SCRIPT_DIR / "local_generate_article.py"
    if not path.is_file():
        raise FileNotFoundError(f"Required generator script not found: {path}")
    spec = importlib.util.spec_from_file_location("wf_search_silo_local_gen", str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load module spec for {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _build_default_generator(llm_endpoint: str | None = None) -> Callable[..., dict[str, Any]]:
    local_gen = _load_local_generate_article()
    runner = local_gen.get_stage_runner()
    endpoint = (llm_endpoint or os.environ.get("LLM_PROXY_URL") or "").strip()
    if not endpoint:
        raise SearchSiloError(
            "--go requires LLM_PROXY_URL (or an injected generator/executor) because real generation spends model credit."
        )
    api_key = (
        os.environ.get("LLM_PROXY_API_KEY")
        or os.environ.get("WATERFALL_LLM_API_KEY")
        or None
    )
    executor = runner.make_http_llm_executor(endpoint, api_key=api_key)

    def _generate(
        *,
        project: str,
        page_id: str,
        user_input: dict[str, Any],
        research_brief: dict[str, Any],
        output_dir: Path,
    ) -> dict[str, Any]:
        brief_meta = _extract_raw_brief_metadata(str(user_input.get("raw_brief") or ""))
        keyword = str(research_brief.get("keyword") or brief_meta["keyword"] or page_id).strip()
        site_url = str(user_input.get("site_url") or "").strip()
        # Preserve first_party_evidence verbatim ([] stays []); keep competitor/other-town names
        # strictly inside research_brief (never promoted to published facts).
        fpe = copy.deepcopy(user_input.get("first_party_evidence") or [])
        extra_inputs: dict[str, Any] = {
            "raw_brief": user_input["raw_brief"],
            "first_party_evidence": copy.deepcopy(fpe),
            "research_brief": copy.deepcopy(research_brief),
            "user_input": copy.deepcopy(user_input),
        }
        return local_gen.generate_single_article(
            keyword=keyword,
            location=brief_meta["location"],
            site_url=site_url,
            site_base_url=site_url,
            site_description=brief_meta["site_description"],
            topics_outcome=brief_meta["topics_outcome"],
            archetype=brief_meta["archetype"],
            output_dir=output_dir,
            dry_run=False,
            executor=executor,
            first_party_evidence=fpe,
            extra_initial_inputs=extra_inputs,
        )

    return _generate


# ---------------------------------------------------------------------------
# Runner & CLI
# ---------------------------------------------------------------------------


def run_project(
    project: str,
    *,
    page_id: str | None = None,
    priority: str | None = None,
    go: bool = False,
    bucket: str | None = None,
    state_path: str | Path | None = None,
    output_dir: str | Path | None = None,
    fetcher: Callable[..., Any] | None = None,
    account_resolver: Callable[[], str] | None = None,
    generator: Callable[..., dict[str, Any]] | None = None,
    llm_endpoint: str | None = None,
) -> dict[str, Any]:
    """Inspect and optionally generate articles for Search Silo pages in priority order."""
    clean_project = _validate_identifier(project, "project")
    clean_page_filter = _validate_identifier(page_id, "page") if page_id else None
    clean_priority = priority.strip().lower() if priority else None
    if clean_priority is not None and clean_priority not in PRIORITIES:
        raise ValueError(f"Invalid priority {priority!r}; expected high, medium, or low.")

    eff_bucket = (bucket or get_default_bucket()).strip()
    eff_state_path = Path(state_path) if state_path is not None else DEFAULT_STATE_PATH
    eff_output_root = Path(output_dir) if output_dir is not None else (DEFAULT_OUTPUT_ROOT / clean_project)

    pages = list_pages(
        clean_project,
        bucket=eff_bucket,
        fetcher=fetcher,
        state_path=eff_state_path,
        account_resolver=account_resolver,
    )

    filtered = [
        p
        for p in pages
        if (clean_page_filter is None or p["id"] == clean_page_filter)
        and (clean_priority is None or p["priority"] == clean_priority)
    ]

    gen_fn: Callable[..., dict[str, Any]] | None = generator
    state = _load_state(eff_state_path)
    results: list[dict[str, Any]] = []
    counts = {"processed": 0, "would_process": 0, "skipped": 0, "failed": 0}

    for entry in filtered:
        pid = entry["id"]
        prio = entry["priority"]
        gen = entry["generation"]

        if entry["handoff_problems"]:
            counts["skipped"] += 1
            results.append(
                {
                    "id": pid,
                    "topic": entry["topic"],
                    "priority": prio,
                    "points": entry["points"],
                    "generation": gen,
                    "action": "SKIP",
                    "reasons": list(entry["handoff_problems"]),
                }
            )
            continue

        if not entry["exists_in_bucket"]:
            counts["skipped"] += 1
            results.append(
                {
                    "id": pid,
                    "topic": entry["topic"],
                    "priority": prio,
                    "points": entry["points"],
                    "generation": gen,
                    "action": "SKIP",
                    "reasons": [f"{entry['object_name']} is missing from bucket gs://{eff_bucket}"],
                }
            )
            continue

        if entry["processed"]:
            counts["skipped"] += 1
            results.append(
                {
                    "id": pid,
                    "topic": entry["topic"],
                    "priority": prio,
                    "points": entry["points"],
                    "generation": gen,
                    "action": "SKIP",
                    "reasons": [f"already processed unchanged generation {gen}"],
                }
            )
            continue

        loaded = load_page(
            clean_project,
            pid,
            bucket=eff_bucket,
            fetcher=fetcher,
            account_resolver=account_resolver,
        )
        effective_gen = gen or loaded.get("generation") or ""
        contract_input = {
            "_meta": loaded.get("_meta"),
            "user_input": loaded.get("user_input"),
            "research_brief": loaded.get("research_brief"),
        }
        problems = check_handoff_page(contract_input)
        if problems:
            counts["skipped"] += 1
            results.append(
                {
                    "id": pid,
                    "topic": entry["topic"],
                    "priority": prio,
                    "points": entry["points"],
                    "generation": effective_gen,
                    "action": "SKIP",
                    "reasons": problems,
                }
            )
            continue

        if not go:
            counts["would_process"] += 1
            results.append(
                {
                    "id": pid,
                    "topic": entry["topic"],
                    "priority": prio,
                    "points": entry["points"],
                    "generation": effective_gen,
                    "action": "WOULD_PROCESS",
                    "reasons": [],
                    "keyword": loaded["research_brief"]["keyword"],
                    "first_party_evidence_count": len(
                        loaded["user_input"].get("first_party_evidence") or []
                    ),
                }
            )
            continue

        if gen_fn is None:
            gen_fn = _build_default_generator(llm_endpoint=llm_endpoint)

        page_out_dir = eff_output_root / pid
        try:
            gen_summary = gen_fn(
                project=clean_project,
                page_id=pid,
                user_input=copy.deepcopy(loaded["user_input"]),
                research_brief=copy.deepcopy(loaded["research_brief"]),
                output_dir=page_out_dir,
            )
        except Exception as exc:  # noqa: BLE001
            counts["failed"] += 1
            results.append(
                {
                    "id": pid,
                    "topic": entry["topic"],
                    "priority": prio,
                    "points": entry["points"],
                    "generation": effective_gen,
                    "action": "FAILED",
                    "reasons": [str(exc)],
                }
            )
            continue

        ok = not isinstance(gen_summary, dict) or gen_summary.get("status", "PASS") == "PASS"
        if not ok:
            counts["failed"] += 1
            results.append(
                {
                    "id": pid,
                    "topic": entry["topic"],
                    "priority": prio,
                    "points": entry["points"],
                    "generation": effective_gen,
                    "action": "FAILED",
                    "reasons": [f"generation status={gen_summary.get('status')}"],
                }
            )
            continue

        proj_bucket = state.setdefault("projects", {}).setdefault(clean_project, {})
        proj_bucket[pid] = {
            "generation": effective_gen,
            "processed_at": datetime.now(timezone.utc).isoformat(),
            "output_dir": str(page_out_dir),
            "keyword": loaded["research_brief"]["keyword"],
        }
        _save_state_atomic(state, eff_state_path)
        counts["processed"] += 1
        results.append(
            {
                "id": pid,
                "topic": entry["topic"],
                "priority": prio,
                "points": entry["points"],
                "generation": effective_gen,
                "action": "PROCESSED",
                "output_dir": str(page_out_dir),
                "reasons": [],
            }
        )

    return {
        "project": clean_project,
        "bucket": eff_bucket,
        "dry_run": not go,
        "total_in_map": len(pages),
        "selected": len(filtered),
        "counts": counts,
        "pages": results,
    }


def _validate_out_zip_path(out_zip_path: str | Path) -> Path:
    if out_zip_path is None:
        raise SearchSiloError("Invalid output ZIP path: path must not be empty.")
    raw = str(out_zip_path)
    if not raw or not raw.strip():
        raise SearchSiloError("Invalid output ZIP path: path must not be empty.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise SearchSiloError(
            f"Invalid output ZIP path (control characters not allowed): {raw!r}"
        )
    if ".." in PurePosixPath(raw).parts or ".." in PureWindowsPath(raw).parts:
        raise SearchSiloError(
            f"Invalid output ZIP path (path traversal '..' not allowed): {raw!r}"
        )
    if raw.endswith(("/", "\\")):
        raise SearchSiloError(
            f"Invalid output ZIP path (must be a file path, not a directory): {raw!r}"
        )
    candidate = Path(raw)
    if candidate.exists() and candidate.is_dir():
        raise SearchSiloError(
            f"Invalid output ZIP path (path is an existing directory): {raw!r}"
        )
    resolved = candidate.resolve()
    if resolved.exists() and resolved.is_dir():
        raise SearchSiloError(
            f"Invalid output ZIP path (path is an existing directory): {raw!r}"
        )
    return resolved


def _resolve_http_fetcher(
    fetcher: Callable[..., Any] | None,
    http_get: Callable[..., Any] | None,
    token_provider: Callable[[], str] | None,
) -> Callable[..., Any] | None:
    if fetcher is not None:
        return fetcher
    if http_get is not None:
        if token_provider is not None:
            try:
                params = inspect.signature(http_get).parameters
            except (TypeError, ValueError):
                params = {}
            headers_param = params.get("headers")
            if headers_param is not None and headers_param.kind in (
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                inspect.Parameter.KEYWORD_ONLY,
            ):
                return lambda url: http_get(
                    url,
                    headers={
                        "Authorization": f"Bearer {token_provider()}",
                        "Accept": "application/json",
                    },
                )
            token_param = params.get("token")
            if token_param is not None and token_param.kind in (
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                inspect.Parameter.KEYWORD_ONLY,
            ):
                return lambda url: http_get(url, token=token_provider())
        return http_get
    if token_provider is not None:
        return lambda url: _gcs_http_get(url, token_provider=token_provider)
    return None


def _write_deterministic_zip_json(
    zf: zipfile.ZipFile,
    arcname: str,
    payload: Any,
) -> None:
    info = zipfile.ZipInfo(filename=arcname, date_time=(2026, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = 0o644 << 16
    serialized = json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False)
    zf.writestr(info, serialized.encode("utf-8"))


def export_project_handoff_zip(
    project: str,
    out_zip_path: str | Path,
    *,
    bucket: str | None = None,
    priority: str | None = None,
    token_provider: Callable[[], str] | None = None,
    http_get: Callable[..., Any] | None = None,
    fetcher: Callable[..., Any] | None = None,
    account_resolver: Callable[[], str] | None = None,
) -> dict[str, Any]:
    """Read `briefs/<project>/` from GCS (strictly read-only) and export a deterministic handoff ZIP."""
    clean_project = _validate_identifier(project, "project")
    resolved_out = _validate_out_zip_path(out_zip_path)

    clean_priority: str | None = None
    if priority is not None:
        clean_priority = str(priority).strip().lower()
        if clean_priority not in PRIORITIES:
            raise ValueError(f"Invalid priority {priority!r}; expected high, medium, or low.")

    eff_bucket = _validate_identifier(
        (bucket if bucket is not None else get_default_bucket()).strip(),
        "bucket",
    )
    eff_fetcher = _resolve_http_fetcher(fetcher, http_get, token_provider)

    prefix = f"briefs/{clean_project}/"
    cm_object = f"{prefix}content_map.json"
    cm_url = _object_url(eff_bucket, cm_object, alt_media=True)
    cm_status, cm_raw = _call_fetcher(
        cm_url,
        bucket=eff_bucket,
        object_name=cm_object,
        fetcher=eff_fetcher,
        account_resolver=account_resolver,
    )
    if cm_status == 404:
        raise SearchSiloError(
            f"content_map.json not found in bucket (HTTP 404): gs://{eff_bucket}/{cm_object}"
        )
    if cm_status >= 400:
        raise SearchSiloError(
            f"Failed to download gs://{eff_bucket}/{cm_object} (HTTP {cm_status})"
        )

    content_map = _parse_json_bytes(cm_raw, f"gs://{eff_bucket}/{cm_object}")
    if not isinstance(content_map, dict):
        raise SearchSiloError(f"gs://{eff_bucket}/{cm_object} must be a JSON object")
    raw_pages = content_map.get("pages")
    if not isinstance(raw_pages, list):
        raise SearchSiloError(f"gs://{eff_bucket}/{cm_object} must contain a 'pages' list")

    selected_entries: list[dict[str, Any]] = []
    selected_ids: list[str] = []
    seen_ids: set[str] = set()
    for idx, entry in enumerate(raw_pages):
        if not isinstance(entry, dict):
            raise SearchSiloError(
                f"gs://{eff_bucket}/{cm_object} pages[{idx}] must be a JSON object"
            )
        raw_pid = entry.get("id") if entry.get("id") is not None else entry.get("page_id")
        try:
            page_id = _validate_identifier(str(raw_pid or ""), f"pages[{idx}].id")
        except ValueError as exc:
            raise SearchSiloError(
                f"Invalid page id in gs://{eff_bucket}/{cm_object}: {exc}"
            ) from exc
        if page_id in seen_ids:
            continue
        seen_ids.add(page_id)
        if clean_priority is not None and _normalize_priority(entry.get("priority")) != clean_priority:
            continue
        selected_entries.append(copy.deepcopy(entry))
        selected_ids.append(page_id)

    exported_pages: list[tuple[str, dict[str, Any]]] = []
    for page_id in selected_ids:
        filename = f"page-{page_id}.json"
        page_object = f"{prefix}{filename}"
        page_url = _object_url(eff_bucket, page_object, alt_media=True)
        p_status, p_raw = _call_fetcher(
            page_url,
            bucket=eff_bucket,
            object_name=page_object,
            fetcher=eff_fetcher,
            account_resolver=account_resolver,
        )
        if p_status == 404:
            raise SearchSiloError(
                f"Page not found in bucket (HTTP 404): gs://{eff_bucket}/{page_object}"
            )
        if p_status >= 400:
            raise SearchSiloError(
                f"Failed to download gs://{eff_bucket}/{page_object} (HTTP {p_status})"
            )
        page_payload = _parse_json_bytes(p_raw, f"gs://{eff_bucket}/{page_object}")
        if not isinstance(page_payload, dict):
            raise SearchSiloError(f"gs://{eff_bucket}/{page_object} must be a JSON object")
        shape_problems = _shape_problems(page_payload, HANDOFF_SHAPE, "")
        if shape_problems:
            raise SearchSiloError(
                f"gs://{eff_bucket}/{page_object} failed HANDOFF_SHAPE validation: "
                + "; ".join(shape_problems)
            )
        exported_pages.append((filename, copy.deepcopy(page_payload)))

    exported_content_map = copy.deepcopy(content_map)
    exported_content_map["pages"] = selected_entries
    if clean_priority is not None:
        exported_content_map["filter_priority"] = clean_priority

    try:
        resolved_out.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{resolved_out.stem}.",
            suffix=".zip.tmp",
            dir=str(resolved_out.parent),
        )
    except OSError as exc:
        raise SearchSiloError(
            f"Unable to prepare output ZIP path {resolved_out}: {exc}"
        ) from exc

    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as raw_fh:
            with zipfile.ZipFile(raw_fh, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
                _write_deterministic_zip_json(zf, "content_map.json", exported_content_map)
                for filename, page_payload in exported_pages:
                    _write_deterministic_zip_json(zf, filename, page_payload)
        os.replace(tmp_path, resolved_out)
    except OSError as exc:
        raise SearchSiloError(
            f"Failed writing output ZIP {resolved_out}: {exc}"
        ) from exc
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass

    zip_bytes = resolved_out.stat().st_size
    return {
        "status": "ok",
        "project": clean_project,
        "bucket": eff_bucket,
        "zip_path": str(resolved_out),
        "zip_bytes": zip_bytes,
        "pages_exported": len(exported_pages),
        "files_count": 1 + len(exported_pages),
        "filter_priority": clean_priority,
    }


def _format_run_report(report: dict[str, Any]) -> str:
    mode = "DRY-RUN" if report["dry_run"] else "GO"
    lines = [
        f"Project: {report['project']} | Bucket: gs://{report['bucket']} | Mode: {mode} | "
        f"Pages: {report['selected']} selected ({report['total_in_map']} in map)"
    ]
    if not report["pages"]:
        lines.append("  (no matching pages)")
    for idx, p in enumerate(report["pages"], start=1):
        gen_label = p["generation"] or "-"
        pts = p.get("points", 0)
        lines.append(
            f"  {idx:2d}. [{p['priority']:6s} pts={pts}] {p['id']} "
            f"({p['topic']}) -> {p['action']} (gen={gen_label})"
        )
        for reason in p.get("reasons") or []:
            lines.append(f"      reason: {reason}")
    c = report["counts"]
    lines.append(
        f"Summary: processed={c['processed']} would_process={c['would_process']} "
        f"skipped={c['skipped']} failed={c['failed']}"
    )
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Read Search Silo planned pages from GCS and run Waterfall generation."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    run_p = sub.add_parser("run", help="Inspect or generate articles for a project.")
    run_p.add_argument("project", help="Project folder name under briefs/<project>/")
    run_p.add_argument("--page", dest="page_id", default=None, help="Only handle one page ID.")
    run_p.add_argument(
        "--priority",
        choices=PRIORITIES,
        default=None,
        help="Filter by priority (high, medium, or low).",
    )
    mode = run_p.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        default=True,
        help="Preview what would run without generating articles (default).",
    )
    mode.add_argument(
        "--go",
        action="store_true",
        default=False,
        help="Actually invoke article generation (spends model credit).",
    )
    run_p.add_argument(
        "--bucket",
        default=None,
        help=f"GCS bucket name (default: env SEARCH_SILO_BUCKET or {DEFAULT_BUCKET}).",
    )
    run_p.add_argument(
        "--state-file",
        default=None,
        help=f"Path to processed-generations state JSON (default: {DEFAULT_STATE_PATH}).",
    )
    run_p.add_argument(
        "--output-dir",
        default=None,
        help="Output root directory for generated articles.",
    )
    run_p.add_argument(
        "--llm-endpoint",
        default=None,
        help="Optional LLM proxy URL when running with --go (defaults to LLM_PROXY_URL).",
    )

    export_p = sub.add_parser(
        "export-zip",
        help="Export a read-only Search Silo project handoff bundle ZIP from GCS.",
    )
    export_p.add_argument("project", help="Project folder name under briefs/<project>/")
    export_p.add_argument(
        "--out",
        required=True,
        help="Output .zip file path to write atomically.",
    )
    export_p.add_argument(
        "--priority",
        choices=PRIORITIES,
        default=None,
        help="Optional priority filter (high, medium, or low).",
    )
    export_p.add_argument(
        "--bucket",
        default=None,
        help=f"GCS bucket name (default: env SEARCH_SILO_BUCKET or {DEFAULT_BUCKET}).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    if args.command == "export-zip":
        try:
            summary = export_project_handoff_zip(
                args.project,
                args.out,
                bucket=args.bucket,
                priority=args.priority,
            )
        except BucketAccessDeniedError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        except (SearchSiloError, ValueError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False))
        return 0

    if args.command != "run":
        parser.error(f"Unsupported command: {args.command}")

    try:
        report = run_project(
            args.project,
            page_id=args.page_id,
            priority=args.priority,
            go=bool(args.go),
            bucket=args.bucket,
            state_path=args.state_file,
            output_dir=args.output_dir,
            llm_endpoint=args.llm_endpoint,
        )
    except BucketAccessDeniedError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except (SearchSiloError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(_format_run_report(report))
    if report["counts"]["failed"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
