#!/usr/bin/env python3
"""
local_search_silo_bridge.py
===========================
Zero-dependency HTTP bridge connecting the local Waterfall v2 server (:8088)
to the local Search Silo API (:8081) so articles can pull live SERP, competitor,
GSC, and GEO/AI-citation research briefs on-demand with zero GCP spend.
"""

from __future__ import annotations

import copy
import gzip
import hashlib
import io
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

DEFAULT_SEARCH_SILO_URL = "http://127.0.0.1:8081"
SCRIPT_DIR = Path(__file__).resolve().parent
APP_ROOT = SCRIPT_DIR.parent
DEFAULT_STATE_DIR = APP_ROOT / "data" / "local_state"


def _silo_base_url() -> str:
    raw = str(os.getenv("SEARCH_SILO_URL") or "").strip()
    if not raw or not raw.startswith(("http://127.0.0.1", "http://localhost", "https://")):
        return DEFAULT_SEARCH_SILO_URL
    return raw.rstrip("/")


def _silo_headers(silo_token: str | None = None) -> dict[str, str]:
    headers = {"Accept": "application/json", "Accept-Encoding": "gzip"}
    token = str(silo_token or os.getenv("SEARCH_SILO_API_TOKEN") or "").strip()
    if not token:
        try:
            import local_env_loader as _lel
            _lel.load_local_env_files()
            token = str(os.getenv("SEARCH_SILO_API_TOKEN") or "").strip()
        except Exception:
            pass
    if token:
        headers["X-Silo-Token"] = token
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _extract_domain(raw: str) -> str:
    val = str(raw or "").strip()
    if not val:
        return ""
    if "://" in val:
        try:
            parsed = urllib.parse.urlsplit(val)
            host = (parsed.hostname or "").strip().lower()
        except ValueError:
            return ""
        return host
    return val.split("/")[0].strip().lower()


def _slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")
    return s[:90] or "brief"


def _redact_secrets(text: str, extra_secrets: tuple[str, ...] = ()) -> str:
    out = str(text or "")
    candidates = [os.getenv("SEARCH_SILO_API_TOKEN") or "", *extra_secrets]
    for secret in candidates:
        s = str(secret or "").strip()
        if s and len(s) >= 4:
            out = out.replace(s, "[REDACTED]")
    out = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._\-]+", r"\1[REDACTED]", out)
    return out


def _sanitize_error_obj(obj: Any, extra_secrets: tuple[str, ...] = ()) -> Any:
    if isinstance(obj, str):
        return _redact_secrets(obj, extra_secrets)
    if isinstance(obj, dict):
        return {k: _sanitize_error_obj(v, extra_secrets) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_error_obj(v, extra_secrets) for v in obj]
    return obj


def _parse_int_param(
    raw: Any,
    *,
    name: str,
    default: int,
    min_value: int,
    max_value: int,
) -> tuple[int | None, str | None]:
    if raw is None or raw == "":
        return default, None
    if isinstance(raw, bool):
        return None, f"{name} must be an integer between {min_value} and {max_value}."
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return None, f"{name} must be an integer between {min_value} and {max_value}."
    return max(min_value, min(val, max_value)), None


def _decode_http_body(raw_bytes: bytes, content_encoding: str | None) -> str:
    encoding = str(content_encoding or "").lower()
    data = gzip.decompress(raw_bytes) if "gzip" in encoding else raw_bytes
    return data.decode("utf-8", errors="replace")


def _http_get_json(url: str, *, timeout: float = 30.0, silo_token: str | None = None) -> tuple[int, dict[str, Any]]:
    req = urllib.request.Request(url, headers=_silo_headers(silo_token), method="GET")
    secrets_to_redact = (silo_token or "",)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            headers = getattr(resp, "headers", None)
            encoding = headers.get("Content-Encoding") if headers is not None else None
            raw = _decode_http_body(resp.read(), encoding)
            data = json.loads(raw) if raw.strip() else {}
            return resp.status, (data if isinstance(data, dict) else {"data": data})
    except urllib.error.HTTPError as exc:
        raw_err_bytes = exc.read()
        headers = getattr(exc, "headers", None)
        encoding = headers.get("Content-Encoding") if headers is not None else None
        try:
            body = _decode_http_body(raw_err_bytes, encoding)
        except Exception:
            body = raw_err_bytes.decode("utf-8", errors="replace")
        try:
            parsed = _sanitize_error_obj(json.loads(body), secrets_to_redact)
        except Exception:
            parsed = {"error": _redact_secrets(body, secrets_to_redact)[:300] or f"HTTP {exc.code}"}
        if exc.code == 401:
            detail = parsed if isinstance(parsed, dict) else _redact_secrets(str(parsed), secrets_to_redact)[:200]
            return 401, {
                "error": "Search Silo returned 401 Unauthorized — set SEARCH_SILO_API_TOKEN in .env.local so the local bridge can authenticate to :8081.",
                "upstream_detail": detail,
            }
        return exc.code, (parsed if isinstance(parsed, dict) else {"error": _redact_secrets(str(parsed), secrets_to_redact)[:300]})
    except Exception as exc:
        msg = _redact_secrets(f"Search Silo unreachable: {type(exc).__name__}: {exc}", secrets_to_redact)
        return 503, {"error": msg}


def fetch_silo_status(
    *,
    base_url: str | None = None,
    silo_token: str | None = None,
) -> tuple[int, dict[str, Any]]:
    base = (base_url or _silo_base_url()).rstrip("/")
    st_h, health = _http_get_json(f"{base}/health", timeout=5.0, silo_token=silo_token)
    if st_h != 200:
        return 503, {
            "status": "offline",
            "reachable": False,
            "silo_url": base,
            "error": health.get("error") or f"HTTP {st_h}",
        }
    st_p, providers = _http_get_json(f"{base}/providers", timeout=8.0, silo_token=silo_token)
    res: dict[str, Any] = {
        "status": "ok",
        "reachable": True,
        "silo_url": base,
        "health": health,
        "providers_status": st_p,
        "providers": providers if st_p == 200 else {},
    }
    if st_p != 200 and isinstance(providers, dict) and providers.get("error"):
        res["providers_error"] = providers["error"]
    return 200, res


def fetch_silo_brief(
    own_domain: str,
    keyword: str,
    *,
    top_n: int = 10,
    state_dir: Path | None = None,
    base_url: str | None = None,
    silo_token: str | None = None,
) -> tuple[int, dict[str, Any]]:
    domain = _extract_domain(own_domain)
    kw = str(keyword or "").strip()
    if not domain:
        return 400, {"error": "own_domain (or site_base_url) is required."}
    if not kw:
        return 400, {"error": "keyword is required."}

    base = (base_url or _silo_base_url()).rstrip("/")
    qs = urllib.parse.urlencode({"own_domain": domain, "keyword": kw, "top_n": max(1, min(int(top_n), 50))})
    st, brief = _http_get_json(f"{base}/brief?{qs}", timeout=45.0, silo_token=silo_token)
    if st != 200:
        return st, {
            "status": "error",
            "silo_url": base,
            "own_domain": domain,
            "keyword": kw,
            "error": brief.get("error") or f"HTTP {st}",
            "detail": brief,
        }

    out_root = (state_dir or Path(os.getenv("WATERFALL_LOCAL_STATE_DIR") or DEFAULT_STATE_DIR)) / "silo_briefs"
    out_root.mkdir(parents=True, exist_ok=True)
    fname = f"{_slugify(domain)}__{_slugify(kw)}.json"
    brief_path = (out_root / fname).resolve()
    raw_bytes = json.dumps(brief, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    brief_path.write_bytes(raw_bytes)
    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()

    return 200, {
        "status": "ok",
        "silo_url": base,
        "own_domain": domain,
        "keyword": kw,
        "research_brief_path": str(brief_path),
        "research_brief_sha256": sha256_hex,
        "data_completeness": brief.get("data_completeness") or {},
        "missing_data": brief.get("missing_data") or [],
        "competitor_count": len(brief.get("competitors") or []),
        "brief": brief,
    }


def fetch_silo_serp(
    query: str,
    *,
    country: str = "gb",
    engines: str | list[str] | None = None,
    own_domain: str = "",
    save: bool = False,
    base_url: str | None = None,
    silo_token: str | None = None,
) -> tuple[int, dict[str, Any]]:
    q = str(query or "").strip()
    if not q:
        return 400, {"error": "q (or keyword) is required."}

    if isinstance(engines, list):
        engine_list = [str(e).strip().lower() for e in engines if str(e).strip()]
    else:
        engine_list = [e.strip().lower() for e in str(engines or "").split(",") if e.strip()]
    if len(engine_list) > 8:
        return 400, {"error": "at most 8 engines may be requested."}

    dom = _extract_domain(own_domain)
    if save and not dom:
        return 400, {"error": "own_domain is required when save=true."}

    base = (base_url or _silo_base_url()).rstrip("/")
    params: dict[str, Any] = {"q": q, "country": (str(country or "gb").strip() or "gb")[:8]}
    if engine_list:
        params["engines"] = ",".join(engine_list)
    if dom:
        params["own_domain"] = dom
    if save:
        params["save"] = "true"
    qs = urllib.parse.urlencode(params)
    st, data = _http_get_json(f"{base}/serp?{qs}", timeout=45.0, silo_token=silo_token)
    if st != 200:
        return st, {
            "status": "error",
            "silo_url": base,
            "query": q,
            "error": data.get("error") or f"HTTP {st}",
            "detail": data,
        }
    return 200, {"status": "ok", "silo_url": base, "query": q, "serp": data}


def fetch_silo_site_audit(
    site: str,
    *,
    limit: int = 200,
    own_domain: str = "",
    save: bool = False,
    base_url: str | None = None,
    silo_token: str | None = None,
) -> tuple[int, dict[str, Any]]:
    target_site = str(site or "").strip()
    if not target_site:
        return 400, {"error": "site is required."}
    dom = _extract_domain(own_domain)
    if save and not dom:
        return 400, {"error": "own_domain is required when save=true."}

    base = (base_url or _silo_base_url()).rstrip("/")
    clamped_limit = max(1, min(int(limit), 1000))
    params: dict[str, Any] = {"site": target_site[:300], "limit": clamped_limit}
    if dom:
        params["own_domain"] = dom
    if save:
        params["save"] = "true"
    qs = urllib.parse.urlencode(params)
    st, data = _http_get_json(f"{base}/site-audit?{qs}", timeout=60.0, silo_token=silo_token)
    if st != 200:
        return st, {
            "status": "error",
            "silo_url": base,
            "site": target_site,
            "error": data.get("error") or f"HTTP {st}",
            "detail": data,
        }
    return 200, {
        "status": "ok",
        "silo_url": base,
        "site": target_site,
        "limit": clamped_limit,
        "own_domain": dom or None,
        "site_audit": data,
    }


def fetch_silo_geo2027(
    own_domain: str,
    keyword: str,
    *,
    country: str = "gb",
    top_n: int = 10,
    base_url: str | None = None,
    silo_token: str | None = None,
) -> tuple[int, dict[str, Any]]:
    domain = _extract_domain(own_domain)
    kw = str(keyword or "").strip()
    if not domain:
        return 400, {"error": "own_domain (or site_base_url) is required."}
    if not kw:
        return 400, {"error": "keyword is required."}

    c = (str(country or "gb").strip() or "gb")[:8]
    clamped_top_n = max(1, min(int(top_n), 50))
    base = (base_url or _silo_base_url()).rstrip("/")
    qs = urllib.parse.urlencode({"own_domain": domain, "keyword": kw, "country": c, "top_n": clamped_top_n})
    st, data = _http_get_json(f"{base}/geo/2027?{qs}", timeout=45.0, silo_token=silo_token)
    if st != 200:
        return st, {
            "status": "error",
            "silo_url": base,
            "own_domain": domain,
            "keyword": kw,
            "error": data.get("error") or f"HTTP {st}",
            "detail": data,
        }
    return 200, {
        "status": "ok",
        "silo_url": base,
        "own_domain": domain,
        "keyword": kw,
        "country": c,
        "geo2027": data,
    }


def fetch_silo_content_pack(
    own_domain: str,
    *,
    country: str = "",
    base_url: str | None = None,
    silo_token: str | None = None,
) -> tuple[int, dict[str, Any]]:
    domain = _extract_domain(own_domain)
    if not domain:
        return 400, {"error": "own_domain (or site_base_url) is required."}

    base = (base_url or _silo_base_url()).rstrip("/")
    encoded_domain = urllib.parse.quote(domain, safe="")
    url = f"{base}/silo/site/{encoded_domain}/content-pack"
    c = str(country or "").strip().lower()[:8]
    if c:
        url = f"{url}?{urllib.parse.urlencode({'country': c})}"
    st, data = _http_get_json(url, timeout=45.0, silo_token=silo_token)
    if st != 200:
        return st, {
            "status": "error",
            "silo_url": base,
            "own_domain": domain,
            "error": data.get("error") or f"HTTP {st}",
            "detail": data,
        }
    return 200, {
        "status": "ok",
        "silo_url": base,
        "own_domain": domain,
        "country": c or None,
        "content_pack": data,
    }


def _handoff_get_json(
    url: str,
    *,
    silo_token: str | None = None,
    timeout: int = 60,
) -> dict[str, Any]:
    st, data = _http_get_json(url, timeout=float(timeout), silo_token=silo_token)
    if st != 200:
        secrets = (silo_token or "",)
        err_detail = data.get("error") if isinstance(data, dict) else None
        msg = _redact_secrets(str(err_detail or f"HTTP {st}"), secrets)
        raise RuntimeError(f"Search Silo handoff request failed (HTTP {st}): {msg}")
    return data


def fetch_handoff_map(
    own_domain: str,
    *,
    silo_url: str | None = None,
    silo_token: str | None = None,
    timeout: int = 60,
) -> dict[str, Any]:
    """Fetch the ordered handoff map for `own_domain` from `GET /silo/site/{own_domain}/handoff-map`."""
    domain = _extract_domain(own_domain)
    if not domain:
        raise ValueError("own_domain (or site_base_url) is required.")
    base = (silo_url or _silo_base_url()).rstrip("/")
    encoded_domain = urllib.parse.quote(domain, safe="")
    url = f"{base}/silo/site/{encoded_domain}/handoff-map"
    return _handoff_get_json(url, silo_token=silo_token, timeout=timeout)


def fetch_handoff_page(
    own_domain: str,
    page_id: str,
    *,
    silo_url: str | None = None,
    silo_token: str | None = None,
    timeout: int = 60,
) -> dict[str, Any]:
    """Fetch a single handoff page from `GET /silo/site/{own_domain}/handoff-pages/{page_id}`,
    preserving `user_input` and `research_brief` verbatim (never altering or filling `first_party_evidence`).
    """
    domain = _extract_domain(own_domain)
    if not domain:
        raise ValueError("own_domain (or site_base_url) is required.")
    pid = str(page_id or "").strip()
    if not pid:
        raise ValueError("page_id is required.")
    base = (silo_url or _silo_base_url()).rstrip("/")
    encoded_domain = urllib.parse.quote(domain, safe="")
    encoded_page_id = urllib.parse.quote(pid, safe="")
    url = f"{base}/silo/site/{encoded_domain}/handoff-pages/{encoded_page_id}"
    data = _handoff_get_json(url, silo_token=silo_token, timeout=timeout)
    return copy.deepcopy(data)


def _parse_optional_int_header(headers: Any, header_name: str) -> int | None:
    if headers is None:
        return None
    raw = headers.get(header_name)
    if raw is None:
        return None
    txt = str(raw).strip()
    if not txt:
        return None
    try:
        return int(txt)
    except (TypeError, ValueError):
        return None


def fetch_handoff_bundle_zip(
    own_domain: str,
    *,
    country: str | None = None,
    silo_url: str | None = None,
    silo_token: str | None = None,
    timeout: int = 120,
) -> tuple[bytes, dict[str, Any]]:
    """Fetch the ZIP bundle for `own_domain` from `GET /silo/site/{own_domain}/handoff-bundle.zip`.

    Validates the returned payload as a readable ZIP archive (handling optional `Content-Encoding: gzip`),
    redacts secrets on any error before raising `RuntimeError`, and returns `(zip_bytes, metadata)`.
    """
    domain = _extract_domain(own_domain)
    if not domain:
        raise ValueError("own_domain (or site_base_url) is required.")
    base = (silo_url or _silo_base_url()).rstrip("/")
    encoded_domain = urllib.parse.quote(domain, safe="")
    url = f"{base}/silo/site/{encoded_domain}/handoff-bundle.zip"
    c = str(country or "").strip().lower()[:8]
    if c:
        url = f"{url}?{urllib.parse.urlencode({'country': c})}"

    req = urllib.request.Request(url, headers=_silo_headers(silo_token), method="GET")
    secrets_to_redact = (silo_token or "",)
    headers: Any = None
    try:
        with urllib.request.urlopen(req, timeout=float(timeout)) as resp:  # noqa: S310
            headers = getattr(resp, "headers", None)
            encoding = str(headers.get("Content-Encoding") or "").lower() if headers is not None else ""
            raw_bytes = resp.read()
            if "gzip" in encoding:
                try:
                    raw_bytes = gzip.decompress(raw_bytes)
                except Exception as exc:
                    msg = _redact_secrets(f"gzip decode failed: {type(exc).__name__}: {exc}", secrets_to_redact)
                    raise RuntimeError(f"Search Silo handoff bundle request failed: {msg}") from exc
    except RuntimeError:
        raise
    except urllib.error.HTTPError as exc:
        raw_err_bytes = exc.read()
        err_headers = getattr(exc, "headers", None)
        err_encoding = err_headers.get("Content-Encoding") if err_headers is not None else None
        try:
            body = _decode_http_body(raw_err_bytes, err_encoding)
        except Exception:
            body = raw_err_bytes.decode("utf-8", errors="replace")
        try:
            parsed = _sanitize_error_obj(json.loads(body), secrets_to_redact)
            if isinstance(parsed, dict):
                detail_text = str(
                    parsed.get("error") or parsed.get("detail") or json.dumps(parsed, allow_nan=False)
                )
            else:
                detail_text = str(parsed)
        except Exception:
            detail_text = body
        redacted_detail = _redact_secrets(detail_text, secrets_to_redact)[:300] or f"HTTP {exc.code}"
        if exc.code == 401:
            raise RuntimeError(
                "Search Silo handoff bundle request failed (HTTP 401): "
                f"Unauthorized — set SEARCH_SILO_API_TOKEN in .env.local ({redacted_detail})"
            ) from exc
        raise RuntimeError(
            f"Search Silo handoff bundle request failed (HTTP {exc.code}): {redacted_detail}"
        ) from exc
    except Exception as exc:
        msg = _redact_secrets(f"Search Silo unreachable: {type(exc).__name__}: {exc}", secrets_to_redact)
        raise RuntimeError(f"Search Silo handoff bundle request failed: {msg}") from exc

    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
            bad_member = zf.testzip()
            if bad_member is not None:
                raise RuntimeError(f"Search Silo handoff bundle ZIP corrupted at member: {bad_member}")
            names = zf.namelist()
    except zipfile.BadZipFile as exc:
        raise RuntimeError(f"Search Silo handoff bundle returned invalid ZIP: {exc}") from exc

    meta: dict[str, Any] = {
        "own_domain": domain,
        "zip_bytes": len(raw_bytes),
        "files_count": len(names),
        "has_content_map": "content_map.json" in names,
        "x_handoff_total_pages": _parse_optional_int_header(headers, "X-Handoff-Total-Pages"),
        "x_handoff_problems_count": _parse_optional_int_header(headers, "X-Handoff-Problems-Count"),
    }
    return raw_bytes, meta


_SAFE_CSV_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+\.csv$")
_SAFE_JSON_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+\.json$")


def _count_csv_data_rows(csv_path: Path) -> int:
    try:
        lines = [ln for ln in csv_path.read_text(encoding="utf-8-sig", errors="replace").splitlines() if ln.strip()]
        return max(0, len(lines) - 1)
    except Exception:
        return 0


def list_or_load_preloaded_packs(
    *,
    state_dir: Path | None = None,
    batch_name: str = "",
    brief_name: str = "",
) -> tuple[int, dict[str, Any]]:
    root = (state_dir or Path(os.getenv("WATERFALL_LOCAL_STATE_DIR") or DEFAULT_STATE_DIR)).resolve()
    batches_dir = (root / "preloaded_batches").resolve()
    briefs_dir = (root / "silo_briefs").resolve()

    if batch_name:
        clean_name = batch_name.strip()
        if ".." in clean_name or "/" in clean_name or "\\" in clean_name or not _SAFE_CSV_NAME_RE.match(clean_name):
            return 400, {"error": "Invalid preloaded batch filename."}
        if not batches_dir.exists():
            return 404, {"error": "No preloaded batches directory available."}
        target = (batches_dir / clean_name).resolve()
        if target.parent != batches_dir or not target.is_file():
            return 404, {"error": f"Preloaded batch not found: {clean_name}"}
        csv_text = target.read_text(encoding="utf-8-sig", errors="replace")
        return 200, {
            "status": "ok",
            "filename": clean_name,
            "row_count": _count_csv_data_rows(target),
            "size_bytes": target.stat().st_size,
            "csv_text": csv_text,
        }

    if brief_name:
        clean_brief = brief_name.strip()
        if ".." in clean_brief or "/" in clean_brief or "\\" in clean_brief or not _SAFE_JSON_NAME_RE.match(clean_brief):
            return 400, {"error": "Invalid preloaded brief filename."}
        if not briefs_dir.exists():
            return 404, {"error": "No preloaded briefs directory available."}
        target = (briefs_dir / clean_brief).resolve()
        if target.parent != briefs_dir or not target.is_file():
            return 404, {"error": f"Preloaded brief not found: {clean_brief}"}
        raw_bytes = target.read_bytes()
        data = json.loads(raw_bytes.decode("utf-8"))
        sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
        comps = data.get("competitors") or []
        return 200, {
            "status": "ok",
            "filename": clean_brief,
            "own_domain": data.get("site_domain") or data.get("own_domain") or "",
            "keyword": data.get("keyword") or "",
            "research_brief_path": str(target),
            "research_brief_sha256": sha256_hex,
            "competitor_count": len(comps) if isinstance(comps, list) else 0,
            "brief": data,
        }

    batches: list[dict[str, Any]] = []
    if batches_dir.exists():
        for p in sorted(batches_dir.glob("*.csv")):
            if p.is_file() and _SAFE_CSV_NAME_RE.match(p.name):
                batches.append(
                    {
                        "filename": p.name,
                        "row_count": _count_csv_data_rows(p),
                        "size_bytes": p.stat().st_size,
                    }
                )

    briefs: list[dict[str, Any]] = []
    if briefs_dir.exists():
        for p in sorted(briefs_dir.glob("*.json")):
            if p.is_file() and _SAFE_JSON_NAME_RE.match(p.name):
                label = p.stem.replace("__", " — ").replace("-", " ")
                briefs.append({"filename": p.name, "label": label[:120], "size_bytes": p.stat().st_size})

    return 200, {
        "status": "ok",
        "batch_count": len(batches),
        "brief_count": len(briefs),
        "batches": batches,
        "briefs": briefs,
    }


def dispatch_silo_request(
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    *,
    state_dir: Path | None = None,
    base_url: str | None = None,
) -> tuple[int, dict[str, Any]]:
    try:
        split_url = urllib.parse.urlsplit(str(path or ""))
    except ValueError:
        return 400, {"error": "Malformed request path"}
    clean = split_url.path.rstrip("/")
    qs = urllib.parse.parse_qs(split_url.query)
    m = str(method or "GET").upper()
    body = payload if isinstance(payload, dict) else {}
    silo_token = str(body.get("silo_token") or "").strip() or None

    if clean == "/v2/silo/preloaded-packs":
        if m != "GET":
            return 405, {"error": "GET required for /v2/silo/preloaded-packs"}
        batch_name = str((qs.get("batch") or [""])[0] or "").strip()
        brief_name = str((qs.get("brief") or [""])[0] or "").strip()
        return list_or_load_preloaded_packs(
            state_dir=state_dir,
            batch_name=batch_name,
            brief_name=brief_name,
        )

    if clean == "/v2/silo/status":
        if m != "GET":
            return 405, {"error": "GET required for /v2/silo/status"}
        return fetch_silo_status(base_url=base_url, silo_token=silo_token)

    if clean == "/v2/silo/brief":
        if m != "POST":
            return 405, {"error": "POST required for /v2/silo/brief"}
        top_n, err = _parse_int_param(body.get("top_n"), name="top_n", default=10, min_value=1, max_value=50)
        if err:
            return 400, {"error": err}
        return fetch_silo_brief(
            own_domain=str(body.get("own_domain") or body.get("site_base_url") or ""),
            keyword=str(body.get("keyword") or ""),
            top_n=top_n if top_n is not None else 10,
            state_dir=state_dir,
            base_url=base_url,
            silo_token=silo_token,
        )

    if clean == "/v2/silo/serp":
        if m != "POST":
            return 405, {"error": "POST required for /v2/silo/serp"}
        return fetch_silo_serp(
            query=str(body.get("q") or body.get("keyword") or ""),
            country=str(body.get("country") or "gb"),
            engines=body.get("engines"),
            own_domain=str(body.get("own_domain") or body.get("site_base_url") or ""),
            save=bool(body.get("save")),
            base_url=base_url,
            silo_token=silo_token,
        )

    if clean == "/v2/silo/site-audit":
        if m != "POST":
            return 405, {"error": "POST required for /v2/silo/site-audit"}
        limit, err = _parse_int_param(body.get("limit"), name="limit", default=200, min_value=1, max_value=1000)
        if err:
            return 400, {"error": err}
        return fetch_silo_site_audit(
            site=str(body.get("site") or body.get("site_base_url") or body.get("url") or ""),
            limit=limit if limit is not None else 200,
            own_domain=str(body.get("own_domain") or body.get("site_base_url") or ""),
            save=bool(body.get("save")),
            base_url=base_url,
            silo_token=silo_token,
        )

    if clean == "/v2/silo/geo2027":
        if m != "POST":
            return 405, {"error": "POST required for /v2/silo/geo2027"}
        top_n, err = _parse_int_param(body.get("top_n"), name="top_n", default=10, min_value=1, max_value=50)
        if err:
            return 400, {"error": err}
        return fetch_silo_geo2027(
            own_domain=str(body.get("own_domain") or body.get("site_base_url") or ""),
            keyword=str(body.get("keyword") or body.get("q") or ""),
            country=str(body.get("country") or "gb"),
            top_n=top_n if top_n is not None else 10,
            base_url=base_url,
            silo_token=silo_token,
        )

    if clean == "/v2/silo/content-pack":
        if m != "POST":
            return 405, {"error": "POST required for /v2/silo/content-pack"}
        return fetch_silo_content_pack(
            own_domain=str(body.get("own_domain") or body.get("site_base_url") or ""),
            country=str(body.get("country") or ""),
            base_url=base_url,
            silo_token=silo_token,
        )

    return 404, {"error": f"Unknown Search Silo bridge route: {clean}"}
