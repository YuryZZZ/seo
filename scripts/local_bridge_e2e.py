#!/usr/bin/env python3
"""3-App Local End-to-End Bridge Verifier (zero GCP / zero paid APIs).

Executes and verifies the complete local SEO/GEO dataflow across all 3 apps:
  Step 1: Search Silo Studio -> Export schema-valid Research Brief JSON + SHA-256
          (isolated SQLite Store, deterministic synthetic demo Costs & Contracts
          rows seeded ONLY when empty and explicitly labeled synthetic_demo=True).
  Step 2: Research Brief -> Waterfall Content OS v2 Local Generation
          (`run_local_waterfall_server.dispatch_local_request("POST", "/v2/generate-masterpiece", ...)`
          with `dry_run=True`, isolated `LocalStateStore`, `research_brief_path`,
          and `research_brief_sha256`, followed by live loopback HTTP verification of
          `GET /v2/studio`, `GET /v2/local-traces` redaction,
          `GET /v2/published-artifacts/file` valid serving + traversal rejection,
          `POST /v2/site-discovery` deterministic 200 + malformed 400, and
          `GET /v2/local-graphs` 200 JSON).
  Step 3: Generated SSR HTML -> Root SEO/GEO Framework Validation
          (`src.api.main:app` via FastAPI `TestClient` against `/api/v1/validation/audit`,
          `/api/v1/geo-optimizer/audit`, and `/api/v1/audit/content`).

Zero new dependencies (stdlib + existing repo modules only), zero GCP, zero paid APIs.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import gzip
import hashlib
import http.client
from http.server import ThreadingHTTPServer
from html.parser import HTMLParser
import importlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import time
from typing import Any, Iterator, Mapping
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
SEARCH_SILO_DIR = REPO_ROOT / "search-silo"
BRIEF_SCHEMA_PATH = SEARCH_SILO_DIR / "docs" / "brief.schema.json"
WATERFALL_APP_DIR = REPO_ROOT / "waterfall-content-os" / "waterfall-content-os"
WATERFALL_SCRIPTS_DIR = WATERFALL_APP_DIR / "scripts"
WATERFALL_LOCAL_SERVER_SCRIPT = WATERFALL_SCRIPTS_DIR / "run_local_waterfall_server.py"

COSTS_CONTRACTS_DOMAIN = "costs-and-contracts-30591337479.europe-west2.run.app"
DEFAULT_DEMO_KEYWORD = "construction contract adjudication uk"
DEFAULT_DEMO_COUNTRY = "gb"
DEFAULT_CONTENT_TYPE = "main_service_page"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import run_local_stack as _local_stack  # noqa: E402

BRIDGE_BLOCKED_ENV_VARS: tuple[str, ...] = tuple(
    dict.fromkeys(
        (
            *_local_stack.BLOCKED_CLOUD_AND_PAID_ENV_VARS,
            "GCS_BRIEF_BUCKET",
            "GCS_BRIEF_UPLOAD",
            "GCS_ASSETS_BUCKET",
            "SEO_WATERFALL_STATE_GCS_BUCKET",
            "GCS_ACCESS_TOKEN",
            "GOOGLE_OAUTH_ACCESS_TOKEN",
            "SEARCH_SILO_ENV_FILE",
        )
    )
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _ensure_sys_path(path: Path) -> None:
    resolved = str(path.resolve())
    if resolved not in sys.path:
        sys.path.insert(0, resolved)


def _load_module_from_path(module_name: str, file_path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(module_name, str(file_path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load module spec from {file_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@contextmanager
def _scoped_environ(target_env: Mapping[str, str], blocked_keys: tuple[str, ...]) -> Iterator[None]:
    """Temporarily apply env overrides and strip blocked keys, restoring os.environ cleanly."""
    keys_to_track = set(target_env.keys()) | set(blocked_keys)
    saved: dict[str, str | None] = {k: os.environ.get(k) for k in keys_to_track}
    try:
        for key in blocked_keys:
            os.environ.pop(key, None)
        for key, value in target_env.items():
            os.environ[key] = value
        yield
    finally:
        for key, original in saved.items():
            if original is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = original


def _synthetic_audit_record(
    url: str,
    domain: str,
    *,
    word_count: int,
    h2_count: int,
    schema_types: list[str],
    has_author: bool,
    date_modified: str | None,
    date_published: str | None = "2026-02-10",
) -> dict[str, Any]:
    return {
        "url": url,
        "domain": domain,
        "status": "ok",
        "status_code": 200,
        "word_count": word_count,
        "title_length": 58,
        "meta_description_length": 148,
        "h2_count": h2_count,
        "h3_count": 4,
        "images": 3,
        "images_missing_alt": 0,
        "internal_links": 12,
        "external_links": 4,
        "tables": 2,
        "lists": 3,
        "videos": 0,
        "has_author": has_author,
        "has_open_graph": True,
        "schema_types": schema_types,
        "date_published": date_published,
        "date_modified": date_modified,
        "synthetic_demo": True,
        "demo_note": "Deterministic local E2E bridge fixture (not live crawl data).",
    }


def seed_synthetic_demo_store(
    store: Any,
    *,
    own_domain: str = COSTS_CONTRACTS_DOMAIN,
    keyword: str = DEFAULT_DEMO_KEYWORD,
    country: str = DEFAULT_DEMO_COUNTRY,
) -> dict[str, Any]:
    """Seed deterministic synthetic demo Costs & Contracts SERP/keyword rows ONLY when empty."""
    from search_silo.models import MetricRow, SerpItem, SerpResponse

    kw_norm = keyword.strip().lower()
    ctry = country.strip().lower()
    existing = store.query(
        "SELECT COUNT(*) AS cnt FROM serp_snapshots WHERE site_domain=?",
        (own_domain,),
    )
    existing_count = int(existing[0]["cnt"]) if existing else 0
    if existing_count > 0:
        return {
            "synthetic_demo": True,
            "seeded": False,
            "already_populated": True,
            "existing_snapshots": existing_count,
            "own_domain": own_domain,
            "keyword": kw_norm,
            "country": ctry,
        }

    own_url = f"https://{own_domain}/services/construction-contract-adjudication"
    rival1_url = "https://uk-construction-law.demo.invalid/guides/statutory-adjudication-uk"
    rival2_url = "https://jct-nec-advisory.demo.invalid/construction-adjudication-process"

    store.add_keywords([kw_norm], ctry, "synthetic_demo", site_domain=own_domain)

    store.save_serp(
        SerpResponse(
            engine="google",
            provider="synthetic_demo",
            query=kw_norm,
            status="ok",
            detail="synthetic_demo=True; deterministic local E2E bridge fixture",
            items=[
                SerpItem(
                    1,
                    "UK Statutory Construction Adjudication Guide (HGCRA 1996)",
                    rival1_url,
                    "Step-by-step 28-day adjudication timeline, payment notices, and enforcement.",
                ),
                SerpItem(
                    2,
                    "JCT & NEC Construction Adjudication Process Explained",
                    rival2_url,
                    "How to prepare a referral notice, responding party defence, and fee allocation.",
                ),
                SerpItem(
                    5,
                    "Construction Contract Adjudication UK | Costs & Contracts",
                    own_url,
                    "Specialist UK quantity surveying and statutory adjudication support.",
                ),
            ],
            extras={
                "synthetic_demo": True,
                "people_also_ask": [
                    "How long does a UK construction adjudication take under HGCRA 1996?",
                    "What is a smash and grab adjudication in UK construction?",
                    "How much does construction contract adjudication cost in the UK?",
                ],
                "related_searches": [
                    "construction adjudication 28 day timetable uk",
                    "pay less notice adjudication jct nec",
                ],
            },
        ),
        ctry,
        site_domain=own_domain,
    )

    store.save_serp(
        SerpResponse(
            engine="bing",
            provider="synthetic_demo",
            query=kw_norm,
            status="ok",
            detail="synthetic_demo=True; deterministic local E2E bridge fixture",
            items=[
                SerpItem(
                    1,
                    "UK Statutory Construction Adjudication Guide (HGCRA 1996)",
                    rival1_url,
                    "Statutory adjudication rules under the Construction Act 1996.",
                ),
                SerpItem(
                    3,
                    "Construction Contract Adjudication UK | Costs & Contracts",
                    own_url,
                    "Costs & Contracts advisory for JCT and NEC contract disputes.",
                ),
            ],
            extras={
                "synthetic_demo": True,
                "people_also_ask": [
                    "How long does a UK construction adjudication take under HGCRA 1996?",
                    "Can an adjudicator decision be enforced in the TCC?",
                ],
                "related_searches": [
                    "construction adjudication 28 day timetable uk",
                    "tcc adjudication enforcement uk",
                ],
            },
        ),
        ctry,
        site_domain=own_domain,
    )

    store.save_audit(
        _synthetic_audit_record(
            rival1_url,
            "uk-construction-law.demo.invalid",
            word_count=1850,
            h2_count=8,
            schema_types=["Article", "Organization"],
            has_author=True,
            date_modified="2026-11-15",
        )
    )
    store.save_audit(
        _synthetic_audit_record(
            rival2_url,
            "jct-nec-advisory.demo.invalid",
            word_count=1450,
            h2_count=6,
            schema_types=["Article"],
            has_author=True,
            date_modified="2026-10-20",
        )
    )
    store.save_audit(
        _synthetic_audit_record(
            own_url,
            own_domain,
            word_count=920,
            h2_count=4,
            schema_types=["WebPage"],
            has_author=False,
            date_modified="2026-09-01",
        )
    )

    store.save_owned(
        f"sc-domain:{own_domain}",
        "gsc",
        [
            MetricRow(
                keys={"query": kw_norm, "page": own_url},
                clicks=42.0,
                impressions=1280.0,
                ctr=0.0328,
                position=5.4,
            )
        ],
        start="2026-11-01",
        end="2026-11-28",
        site_domain=own_domain,
    )
    store.save_owned(
        f"https://{own_domain}/",
        "gsc_ai",
        [
            MetricRow(
                keys={"query": kw_norm, "page": own_url},
                clicks=6.0,
                impressions=190.0,
                ctr=0.0316,
                position=3.8,
            )
        ],
        start="2026-11-01",
        end="2026-11-28",
        site_domain=own_domain,
    )

    store.save_ai_answer(
        kw_norm,
        "perplexity",
        "synthetic_demo",
        "ok",
        "Synthetic demo AI answer: statutory adjudication under HGCRA 1996 completes within 28 days.",
        [rival1_url, own_url],
        own_domain,
        site_domain=own_domain,
    )
    store.save_ai_answer(
        kw_norm,
        "gemini_ai_overview",
        "synthetic_demo",
        "ok",
        "Synthetic demo AI overview: UK construction disputes under JCT/NEC contracts use statutory adjudication.",
        [rival1_url, rival2_url],
        own_domain,
        site_domain=own_domain,
    )

    return {
        "synthetic_demo": True,
        "seeded": True,
        "already_populated": False,
        "own_domain": own_domain,
        "keyword": kw_norm,
        "country": ctry,
        "engines_seeded": ["bing", "google"],
        "competitor_pages_seeded": 2,
    }


def validate_brief_against_schema(
    brief: Mapping[str, Any],
    schema_path: Path = BRIEF_SCHEMA_PATH,
) -> dict[str, Any]:
    """Validate an exported research brief against search-silo/docs/brief.schema.json (stdlib only)."""
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    errors: list[str] = []

    top_required = list(schema.get("required") or [])
    top_allowed = set((schema.get("properties") or {}).keys())
    missing_keys = [k for k in top_required if k not in brief]
    extra_keys = sorted(k for k in brief.keys() if k not in top_allowed) if schema.get("additionalProperties") is False else []

    if missing_keys:
        errors.append(f"Missing required top-level keys: {missing_keys}")
    if extra_keys:
        errors.append(f"Unexpected extra top-level keys: {extra_keys}")

    # data_completeness
    dc_schema = (schema.get("properties") or {}).get("data_completeness") or {}
    dc_req = list(dc_schema.get("required") or [])
    dc_val = brief.get("data_completeness")
    if not isinstance(dc_val, dict):
        errors.append("data_completeness must be an object")
    else:
        for req_k in dc_req:
            if req_k not in dc_val:
                errors.append(f"data_completeness missing required key: {req_k}")
            elif not isinstance(dc_val[req_k], bool):
                errors.append(f"data_completeness.{req_k} must be boolean")

    # serp
    serp_schema = (schema.get("properties") or {}).get("serp") or {}
    serp_req = list(serp_schema.get("required") or [])
    serp_item_req = list((((schema.get("$defs") or {}).get("serpItem") or {}).get("required") or []))
    serp_val = brief.get("serp")
    if not isinstance(serp_val, dict):
        errors.append("serp must be an object")
    else:
        for req_k in serp_req:
            if req_k not in serp_val:
                errors.append(f"serp missing required key: {req_k}")
        engines = serp_val.get("engines")
        if isinstance(engines, dict):
            for eng, items in engines.items():
                if not isinstance(items, list):
                    errors.append(f"serp.engines.{eng} must be a list")
                    continue
                for idx, item in enumerate(items):
                    if not isinstance(item, dict):
                        errors.append(f"serp.engines.{eng}[{idx}] must be an object")
                        continue
                    for r_k in serp_item_req:
                        if r_k not in item:
                            errors.append(f"serp.engines.{eng}[{idx}] missing {r_k}")

    # own
    own_schema = (schema.get("properties") or {}).get("own") or {}
    own_req = list(own_schema.get("required") or [])
    sc_req = list((((schema.get("$defs") or {}).get("searchConsole") or {}).get("required") or []))
    own_val = brief.get("own")
    if not isinstance(own_val, dict):
        errors.append("own must be an object")
    else:
        for req_k in own_req:
            if req_k not in own_val:
                errors.append(f"own missing required key: {req_k}")
        sc_val = own_val.get("search_console")
        if isinstance(sc_val, dict):
            for req_k in sc_req:
                if req_k not in sc_val:
                    errors.append(f"own.search_console missing required key: {req_k}")

    # competitors
    comp_req = list((((schema.get("$defs") or {}).get("competitor") or {}).get("required") or []))
    comps = brief.get("competitors")
    if not isinstance(comps, list):
        errors.append("competitors must be an array")
    else:
        for idx, comp in enumerate(comps):
            if not isinstance(comp, dict):
                errors.append(f"competitors[{idx}] must be an object")
                continue
            for req_k in comp_req:
                if req_k not in comp:
                    errors.append(f"competitors[{idx}] missing required key: {req_k}")

    # benchmark
    bench_def = (schema.get("$defs") or {}).get("benchmark") or {}
    bench_any = bench_def.get("anyOf") or []
    bench_req = list(bench_any[1].get("required") or []) if len(bench_any) > 1 else []
    bench = brief.get("benchmark")
    if not isinstance(bench, dict):
        errors.append("benchmark must be an object")
    elif bench:
        for req_k in bench_req:
            if req_k not in bench:
                errors.append(f"benchmark missing required key: {req_k}")

    # ai_citations
    ai_cit_req = list((((schema.get("$defs") or {}).get("aiCitation") or {}).get("required") or []))
    ai_cits = brief.get("ai_citations")
    if not isinstance(ai_cits, dict):
        errors.append("ai_citations must be an object")
    else:
        for eng, cit in ai_cits.items():
            if not isinstance(cit, dict):
                errors.append(f"ai_citations.{eng} must be an object")
                continue
            for req_k in ai_cit_req:
                if req_k not in cit:
                    errors.append(f"ai_citations.{eng} missing required key: {req_k}")

    if not isinstance(brief.get("missing_data"), list):
        errors.append("missing_data must be an array")
    if not isinstance(brief.get("missing_data_map"), dict):
        errors.append("missing_data_map must be an object")

    return {
        "ok": len(errors) == 0,
        "schema_path": str(schema_path.relative_to(REPO_ROOT)).replace("\\", "/"),
        "required_keys_checked": top_required,
        "missing_keys": missing_keys,
        "extra_keys": extra_keys,
        "errors": errors,
    }


def run_step1_search_silo_brief(
    runtime_dir: Path,
    *,
    own_domain: str = COSTS_CONTRACTS_DOMAIN,
    keyword: str = DEFAULT_DEMO_KEYWORD,
    country: str = DEFAULT_DEMO_COUNTRY,
) -> dict[str, Any]:
    """Step 1: Isolated SQLite Search Silo Store -> seed synthetic demo if empty -> export brief + SHA-256."""
    started = time.perf_counter()
    silo_dir = runtime_dir / "search_silo"
    briefs_dir = silo_dir / "briefs"
    db_path = silo_dir / "search_silo.db"
    silo_dir.mkdir(parents=True, exist_ok=True)
    briefs_dir.mkdir(parents=True, exist_ok=True)

    env = _local_stack.build_local_env(
        "search_silo_studio",
        runtime_dir=runtime_dir,
        ephemeral_secrets=True,
    )
    env["SEARCH_SILO_ENV_FILE"] = os.devnull
    _ensure_sys_path(SEARCH_SILO_DIR)

    errors: list[str] = []
    seed_info: dict[str, Any] = {"synthetic_demo": True, "seeded": False}
    export_summary: dict[str, Any] = {}
    schema_validation: dict[str, Any] = {"ok": False, "errors": []}
    brief_path_str = ""
    brief_sha256 = ""
    sha256_verified = False
    data_completeness: dict[str, bool] = {}
    studio_cross_nav: dict[str, Any] = {"ok": False, "endpoint": "/"}

    with _scoped_environ(env, BRIDGE_BLOCKED_ENV_VARS):
        store = None
        try:
            from fastapi.testclient import TestClient

            export_brief_mod = importlib.import_module("search_silo.export_brief")
            store_mod = importlib.import_module("search_silo.store")
            silo_api_mod = importlib.import_module("search_silo.api")
            store = store_mod.Store(str(db_path), site_domain=own_domain)

            seed_info = seed_synthetic_demo_store(
                store,
                own_domain=own_domain,
                keyword=keyword,
                country=country,
            )

            export_summary = export_brief_mod.export_briefs(
                store,
                own_domain,
                str(briefs_dir),
                top_n=10,
                country=country,
                site_domain=own_domain,
            )

            index_path = briefs_dir / "index.json"
            if not index_path.is_file():
                errors.append("export_briefs did not produce index.json")
            else:
                index_entries = json.loads(index_path.read_text(encoding="utf-8"))
                kw_norm = keyword.strip().lower()
                matched = [e for e in index_entries if str(e.get("keyword") or "").lower() == kw_norm]
                if not matched:
                    errors.append(f"Exported index.json missing target keyword {kw_norm!r}")
                else:
                    entry = matched[0]
                    brief_file = Path(str(entry["research_brief_path"])).resolve()
                    if not brief_file.is_file():
                        errors.append(f"Exported brief file not found: {brief_file}")
                    else:
                        raw_bytes = brief_file.read_bytes()
                        brief_obj = json.loads(raw_bytes.decode("utf-8"))
                        canonical_sha = export_brief_mod.canonical_sha256(brief_obj)
                        file_sha = hashlib.sha256(raw_bytes).hexdigest()
                        index_sha = str(entry.get("research_brief_sha256") or "")

                        brief_path_str = str(brief_file)
                        brief_sha256 = canonical_sha
                        sha256_verified = bool(
                            len(canonical_sha) == 64
                            and canonical_sha == file_sha
                            and canonical_sha == index_sha
                        )
                        if not sha256_verified:
                            errors.append(
                                f"SHA-256 mismatch: canonical={canonical_sha}, file={file_sha}, index={index_sha}"
                            )

                        schema_validation = validate_brief_against_schema(brief_obj)
                        if not schema_validation["ok"]:
                            errors.extend(schema_validation["errors"])

                        data_completeness = dict(brief_obj.get("data_completeness") or {})
                        if not all(bool(v) for v in data_completeness.values()):
                            errors.append(f"Incomplete brief data_completeness: {data_completeness}")

            # 1b. Search Silo Studio cross-app navigation & zero-innerHTML verification (GET /)
            with TestClient(silo_api_mod.app) as silo_client:
                r_silo_ui = silo_client.get("/")
                silo_ct = r_silo_ui.headers.get("content-type", "")
                silo_html = r_silo_ui.text
                silo_zero_innerhtml = "innerHTML" not in silo_html
                has_waterfall_studio_link = 'id="waterfall-studio-link"' in silo_html
                has_btn_open_waterfall = 'id="btn-open-waterfall"' in silo_html
                has_waterfall_studio_url = "127.0.0.1:8082/v2/studio" in silo_html
                has_btn_export_brief = 'id="btn-export-brief"' in silo_html
                silo_ui_ok = (
                    r_silo_ui.status_code == 200
                    and "text/html" in silo_ct.lower()
                    and len(silo_html) > 200
                    and silo_zero_innerhtml
                    and has_waterfall_studio_link
                    and has_btn_open_waterfall
                    and has_waterfall_studio_url
                    and has_btn_export_brief
                )
                studio_cross_nav = {
                    "ok": silo_ui_ok,
                    "endpoint": "/",
                    "http_status": r_silo_ui.status_code,
                    "content_type": silo_ct,
                    "html_bytes": len(r_silo_ui.content),
                    "zero_innerhtml": silo_zero_innerhtml,
                    "has_waterfall_studio_link": has_waterfall_studio_link,
                    "has_btn_open_waterfall": has_btn_open_waterfall,
                    "has_waterfall_studio_url": has_waterfall_studio_url,
                    "has_btn_export_brief": has_btn_export_brief,
                }
                if not silo_ui_ok:
                    errors.append(
                        f"Search Silo GET / cross-app navigation check failed (HTTP {r_silo_ui.status_code}, content_type={silo_ct!r})"
                    )
        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {exc}")
        finally:
            if store is not None:
                try:
                    store.close()
                except Exception:
                    pass

    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    ok = (
        not errors
        and sha256_verified
        and bool(schema_validation.get("ok"))
        and bool(studio_cross_nav.get("ok"))
    )
    return {
        "stage": "step1_search_silo_brief",
        "ok": ok,
        "elapsed_ms": elapsed_ms,
        "synthetic_demo": True,
        "seed": seed_info,
        "own_domain": own_domain,
        "keyword": keyword.strip().lower(),
        "country": country.strip().lower(),
        "db_path": str(db_path),
        "briefs_dir": str(briefs_dir),
        "research_brief_path": brief_path_str,
        "research_brief_sha256": brief_sha256,
        "sha256_verified": sha256_verified,
        "data_completeness": data_completeness,
        "export_summary": export_summary,
        "schema_validation": schema_validation,
        "studio_cross_nav": studio_cross_nav,
        "errors": errors,
    }


def _loopback_http_request(
    port: int,
    method: str,
    raw_path: str,
    *,
    body: bytes | None = None,
    headers: Mapping[str, str] | None = None,
    timeout: float = 15.0,
) -> tuple[int, dict[str, str], bytes]:
    """Perform a direct loopback-only HTTP request to 127.0.0.1:<port> preserving exact raw_path."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    req_headers: dict[str, str] = {"Host": f"127.0.0.1:{port}"}
    if headers:
        req_headers.update({str(k): str(v) for k, v in headers.items()})
    if body is not None:
        req_headers.setdefault("Content-Type", "application/json")
        req_headers.setdefault("Content-Length", str(len(body)))
    try:
        conn.request(method, raw_path, body=body, headers=req_headers)
        resp = conn.getresponse()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        resp_body = resp.read()
        return int(resp.status), resp_headers, resp_body
    finally:
        conn.close()


def _loopback_http_get(
    port: int,
    raw_path: str,
    *,
    timeout: float = 15.0,
) -> tuple[int, dict[str, str], bytes]:
    """Perform a direct loopback-only HTTP GET to 127.0.0.1:<port> preserving exact raw_path."""
    return _loopback_http_request(port, "GET", raw_path, timeout=timeout)


def verify_waterfall_local_http_endpoints(
    wf_local: Any,
    server_mod: Any,
    state_store: Any,
    *,
    job_id: str,
    own_domain: str = COSTS_CONTRACTS_DOMAIN,
    expected_html_bytes: bytes | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Spin up an ephemeral loopback Waterfall HTTP server and verify Studio, traces, artifacts, site-discovery, and local-graphs."""
    errors: list[str] = []
    handler_cls = wf_local.build_local_handler(server_mod, state_store, quiet=True)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    port = int(httpd.server_address[1])
    server_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    server_thread.start()

    studio_info: dict[str, Any] = {"ok": False, "endpoint": "/v2/studio"}
    traces_info: dict[str, Any] = {"ok": False, "endpoint": "/v2/local-traces"}
    artifact_file_info: dict[str, Any] = {"ok": False, "endpoint": "/v2/published-artifacts/file"}
    site_discovery_info: dict[str, Any] = {"ok": False, "endpoint": "/v2/site-discovery"}
    local_graphs_info: dict[str, Any] = {"ok": False, "endpoint": "/v2/local-graphs"}

    traversal_sentinel_path = Path(state_store.root_dir) / "bridge_traversal_sentinel.txt"
    traversal_sentinel_secret = "BRIDGE_TRAVERSAL_SENTINEL_DO_NOT_LEAK"

    try:
        # 1. GET /v2/studio -> HTTP 200 HTML with Studio UI links, zero innerHTML, and cross-app loopback nav
        s_status, s_hdrs, s_raw = _loopback_http_get(port, "/v2/studio")
        s_ct = s_hdrs.get("content-type", "")
        s_text = s_raw.decode("utf-8", errors="replace")
        s_low = s_text.lower()
        has_doctype_html = "<!doctype html>" in s_low and "<html" in s_low
        has_studio_links = "/v2/published-artifacts" in s_text and "/v2/local-traces" in s_text
        zero_innerhtml = "innerHTML" not in s_text
        has_nav_root_dashboard = (
            'id="nav_root_dashboard"' in s_text
            and "http://127.0.0.1:8080/dashboard" in s_text
        )
        has_nav_search_silo_studio = (
            'id="nav_search_silo_studio"' in s_text
            and "http://127.0.0.1:8081/" in s_text
        )
        has_cross_nav_links = has_nav_root_dashboard and has_nav_search_silo_studio
        studio_ok = (
            s_status == 200
            and "text/html" in s_ct.lower()
            and len(s_raw) > 200
            and has_doctype_html
            and has_studio_links
            and zero_innerhtml
            and has_cross_nav_links
        )
        studio_info = {
            "ok": studio_ok,
            "endpoint": "/v2/studio",
            "http_status": s_status,
            "content_type": s_ct,
            "html_bytes": len(s_raw),
            "has_doctype_html": has_doctype_html,
            "has_studio_links": has_studio_links,
            "zero_innerhtml": zero_innerhtml,
            "has_nav_root_dashboard": has_nav_root_dashboard,
            "has_nav_search_silo_studio": has_nav_search_silo_studio,
            "has_cross_nav_links": has_cross_nav_links,
        }
        if not studio_ok:
            errors.append(
                f"GET /v2/studio check failed (HTTP {s_status}, content_type={s_ct!r}, bytes={len(s_raw)})"
            )

        # 2. GET /v2/local-traces -> HTTP 200 redacted JSON + active secret-redaction proof
        t_status, t_hdrs, t_raw = _loopback_http_get(port, "/v2/local-traces?limit=50")
        t_ct = t_hdrs.get("content-type", "")
        t_text = t_raw.decode("utf-8", errors="replace")
        try:
            t_body = json.loads(t_text) if t_text.strip() else {}
        except json.JSONDecodeError:
            t_body = {}
        live_traces_ok = (
            t_status == 200
            and "application/json" in t_ct.lower()
            and isinstance(t_body, dict)
            and t_body.get("status") == "ok"
            and t_body.get("source") == "local_jsonl"
            and isinstance(t_body.get("traces"), list)
            and isinstance(t_body.get("count"), int)
            and t_body.get("count") == len(t_body.get("traces") or [])
        )
        if not live_traces_ok:
            errors.append(f"GET /v2/local-traces check failed (HTTP {t_status})")

        redaction_verified = False
        non_secret_preserved = False
        redacted_fields = ["api_key", "secret_key", "authorization", "access_token"]
        sentinel_secrets = {
            "api_key": "sk-bridge-sentinel-redact-111111",
            "secret_key": "lf-bridge-sentinel-redact-222222",
            "authorization": "Bearer bridge-sentinel-token-333333",
            "access_token": "tok-bridge-sentinel-redact-444444",
        }
        prev_traces_env = os.environ.get("WATERFALL_LOCAL_TRACES_FILE")
        with tempfile.TemporaryDirectory(prefix="wf_bridge_trace_redact_") as probe_dir:
            probe_file = Path(probe_dir) / "probe_traces.jsonl"
            probe_event = {
                "path": "/api/public/ingestion",
                "payload": {
                    "batch": [
                        {
                            "id": "bridge-redaction-probe",
                            "type": "trace-create",
                            "body": {
                                "id": "bridge-redaction-probe",
                                "name": "bridge-redaction-check",
                                "metadata": {
                                    **sentinel_secrets,
                                    "total_tokens": 128,
                                },
                            },
                        }
                    ]
                },
            }
            probe_file.write_text(json.dumps(probe_event, allow_nan=False) + "\n", encoding="utf-8")
            os.environ["WATERFALL_LOCAL_TRACES_FILE"] = str(probe_file)
            try:
                r_status, r_hdrs, r_raw = _loopback_http_get(port, "/v2/local-traces?limit=10")
            finally:
                if prev_traces_env is None:
                    os.environ.pop("WATERFALL_LOCAL_TRACES_FILE", None)
                else:
                    os.environ["WATERFALL_LOCAL_TRACES_FILE"] = prev_traces_env

        r_text = r_raw.decode("utf-8", errors="replace")
        try:
            r_body = json.loads(r_text) if r_text.strip() else {}
        except json.JSONDecodeError:
            r_body = {}
        leaked_sentinels = [val for val in sentinel_secrets.values() if val in r_text]
        probe_traces = r_body.get("traces") if isinstance(r_body, dict) else None
        probe_meta: dict[str, Any] = {}
        if isinstance(probe_traces, list) and probe_traces:
            first_ev = probe_traces[0]
            if isinstance(first_ev, dict):
                batch = (first_ev.get("payload") or {}).get("batch") or []
                if isinstance(batch, list) and batch and isinstance(batch[0], dict):
                    probe_meta = (batch[0].get("body") or {}).get("metadata") or {}
        non_secret_preserved = probe_meta.get("total_tokens") == 128
        redaction_verified = (
            r_status == 200
            and "application/json" in r_hdrs.get("content-type", "").lower()
            and isinstance(r_body, dict)
            and r_body.get("status") == "ok"
            and r_body.get("exists") is True
            and r_body.get("count") == 1
            and not leaked_sentinels
            and all(probe_meta.get(k) == "[REDACTED]" for k in redacted_fields)
            and non_secret_preserved
        )
        if not redaction_verified:
            errors.append(
                f"GET /v2/local-traces redaction check failed (HTTP {r_status}, leaked={len(leaked_sentinels)})"
            )

        traces_ok = live_traces_ok and redaction_verified
        traces_info = {
            "ok": traces_ok,
            "endpoint": "/v2/local-traces",
            "http_status": t_status,
            "content_type": t_ct,
            "source": t_body.get("source") if isinstance(t_body, dict) else None,
            "exists": bool(t_body.get("exists")) if isinstance(t_body, dict) else False,
            "count": t_body.get("count") if isinstance(t_body, dict) else 0,
            "redaction_verified": redaction_verified,
            "redacted_fields_checked": redacted_fields,
            "non_secret_tokens_preserved": non_secret_preserved,
        }

        # 3. GET /v2/published-artifacts/file -> valid serving + path traversal rejection
        html_artifact_name = f"output/{job_id}/masterpiece_page.html"
        html_query = urllib.parse.urlencode({"name": html_artifact_name})
        h_status, h_hdrs, h_raw = _loopback_http_get(port, f"/v2/published-artifacts/file?{html_query}")
        h_ct = h_hdrs.get("content-type", "")
        h_nosniff = h_hdrs.get("x-content-type-options", "").lower() == "nosniff"
        matches_file = expected_html_bytes is None or h_raw == expected_html_bytes
        valid_html_ok = (
            h_status == 200
            and "text/html" in h_ct.lower()
            and h_nosniff
            and len(h_raw) > 0
            and b"<html" in h_raw.lower()
            and matches_file
        )
        if not valid_html_ok:
            errors.append(
                f"GET /v2/published-artifacts/file valid HTML check failed (HTTP {h_status}, bytes={len(h_raw)})"
            )

        manifest_artifact_name = f"output/{job_id}/deliverable_manifest.json"
        manifest_query = urllib.parse.urlencode({"name": manifest_artifact_name, "download": "1"})
        d_status, d_hdrs, d_raw = _loopback_http_get(port, f"/v2/published-artifacts/file?{manifest_query}")
        d_ct = d_hdrs.get("content-type", "")
        d_nosniff = d_hdrs.get("x-content-type-options", "").lower() == "nosniff"
        d_disp = d_hdrs.get("content-disposition", "")
        try:
            d_json = json.loads(d_raw.decode("utf-8"))
        except Exception:
            d_json = None
        download_ok = (
            d_status == 200
            and "application/json" in d_ct.lower()
            and d_nosniff
            and 'attachment; filename="deliverable_manifest.json"' in d_disp
            and isinstance(d_json, dict)
        )
        if not download_ok:
            errors.append(
                f"GET /v2/published-artifacts/file download check failed (HTTP {d_status}, disp={d_disp!r})"
            )

        traversal_sentinel_path.write_text(traversal_sentinel_secret, encoding="utf-8")
        traversal_payloads = [
            "../bridge_traversal_sentinel.txt",
            "output/../bridge_traversal_sentinel.txt",
            f"output/{job_id}/../../bridge_traversal_sentinel.txt",
            "..%2Fbridge_traversal_sentinel.txt",
        ]
        traversal_results: list[dict[str, Any]] = []
        for raw_target in traversal_payloads:
            tr_status, _tr_hdrs, tr_raw = _loopback_http_get(
                port,
                f"/v2/published-artifacts/file?name={raw_target}",
            )
            tr_text = tr_raw.decode("utf-8", errors="replace")
            leaked = traversal_sentinel_secret in tr_text
            rejected = tr_status == 400 and not leaked
            traversal_results.append(
                {
                    "name": raw_target,
                    "http_status": tr_status,
                    "rejected": rejected,
                    "sentinel_leaked": leaked,
                }
            )
            if not rejected:
                errors.append(
                    f"Path traversal payload {raw_target!r} was not rejected cleanly (HTTP {tr_status}, leaked={leaked})"
                )

        traversal_all_rejected = bool(traversal_results) and all(r["rejected"] for r in traversal_results)
        art_file_ok = valid_html_ok and download_ok and traversal_all_rejected
        artifact_file_info = {
            "ok": art_file_ok,
            "endpoint": "/v2/published-artifacts/file",
            "valid_artifact": {
                "ok": valid_html_ok,
                "name": html_artifact_name,
                "http_status": h_status,
                "content_type": h_ct,
                "nosniff": h_nosniff,
                "bytes": len(h_raw),
                "matches_persisted_file": matches_file,
            },
            "download_artifact": {
                "ok": download_ok,
                "name": manifest_artifact_name,
                "http_status": d_status,
                "content_type": d_ct,
                "nosniff": d_nosniff,
                "content_disposition": d_disp,
                "bytes": len(d_raw),
            },
            "traversal_checks": traversal_results,
            "traversal_all_rejected": traversal_all_rejected,
        }

        # 4. POST /v2/site-discovery -> deterministic 200 JSON + HTTP 400 on malformed/empty payloads
        sd_payload = {
            "domain": own_domain,
            "site_description": (
                f"Costs & Contracts ({own_domain}) delivers UK construction contract "
                "administration, quantity surveying, and statutory adjudication support."
            ),
            "content_type": DEFAULT_CONTENT_TYPE,
            "first_party_evidence": [
                {
                    "type": "credential",
                    "statement": "RICS-regulated UK quantity surveying practice",
                    "source": "synthetic-bridge-fixture",
                }
            ],
        }
        sd_payload_bytes = json.dumps(sd_payload, allow_nan=False).encode("utf-8")
        sd_status, sd_hdrs, sd_raw = _loopback_http_request(
            port,
            "POST",
            "/v2/site-discovery",
            body=sd_payload_bytes,
        )
        sd_status2, _sd_hdrs2, sd_raw2 = _loopback_http_request(
            port,
            "POST",
            "/v2/site-discovery",
            body=sd_payload_bytes,
        )
        sd_ct = sd_hdrs.get("content-type", "")
        try:
            sd_body = json.loads(sd_raw.decode("utf-8"))
        except Exception:
            sd_body = {}
        try:
            sd_body2 = json.loads(sd_raw2.decode("utf-8"))
        except Exception:
            sd_body2 = {}
        sd_plan = sd_body.get("plan") if isinstance(sd_body, dict) else None
        has_non_empty_plan = (
            isinstance(sd_plan, dict)
            and bool(sd_plan)
            and bool(sd_plan.get("discovery_questions"))
        )
        sd_deterministic = sd_status == 200 and sd_status2 == 200 and sd_body == sd_body2
        sd_valid_ok = (
            sd_status == 200
            and "application/json" in sd_ct.lower()
            and isinstance(sd_body, dict)
            and sd_body.get("status") == "ok"
            and sd_body.get("schema_version") == "site_discovery_v1"
            and sd_body.get("zero_gcp") is True
            and sd_body.get("zero_network") is True
            and has_non_empty_plan
            and sd_deterministic
        )
        if not sd_valid_ok:
            errors.append(
                f"POST /v2/site-discovery valid check failed (HTTP {sd_status}, schema={sd_body.get('schema_version')!r})"
            )

        sd_bad_cases: list[tuple[str, bytes]] = [
            ("empty_object", b"{}"),
            ("malformed_json", b"{not-valid-json"),
            ("invalid_url", json.dumps({"url": "http://[::1"}, allow_nan=False).encode("utf-8")),
        ]
        sd_bad_results: list[dict[str, Any]] = []
        for case_name, raw_payload in sd_bad_cases:
            bad_status, _bad_hdrs, bad_raw = _loopback_http_request(
                port,
                "POST",
                "/v2/site-discovery",
                body=raw_payload,
            )
            try:
                bad_body = json.loads(bad_raw.decode("utf-8"))
            except Exception:
                bad_body = {}
            bad_rejected = bad_status == 400 and isinstance(bad_body, dict) and bool(bad_body.get("error"))
            sd_bad_results.append(
                {
                    "case": case_name,
                    "http_status": bad_status,
                    "rejected": bad_rejected,
                }
            )
            if not bad_rejected:
                errors.append(
                    f"POST /v2/site-discovery malformed case {case_name!r} was not rejected with HTTP 400 (got {bad_status})"
                )

        sd_bad_all_rejected = bool(sd_bad_results) and all(r["rejected"] for r in sd_bad_results)
        site_discovery_ok = sd_valid_ok and sd_bad_all_rejected
        site_discovery_info = {
            "ok": site_discovery_ok,
            "endpoint": "/v2/site-discovery",
            "http_status": sd_status,
            "content_type": sd_ct,
            "schema_version": sd_body.get("schema_version") if isinstance(sd_body, dict) else None,
            "zero_gcp": bool(sd_body.get("zero_gcp")) if isinstance(sd_body, dict) else False,
            "zero_network": bool(sd_body.get("zero_network")) if isinstance(sd_body, dict) else False,
            "site_type": sd_body.get("site_type") if isinstance(sd_body, dict) else None,
            "deterministic": sd_deterministic,
            "has_non_empty_plan": has_non_empty_plan,
            "malformed_checks": sd_bad_results,
            "malformed_all_rejected": sd_bad_all_rejected,
        }

        # 5. GET /v2/local-graphs -> HTTP 200 JSON listing registered local Langflow v2 flows
        lg_status, lg_hdrs, lg_raw = _loopback_http_get(port, "/v2/local-graphs")
        lg_ct = lg_hdrs.get("content-type", "")
        try:
            lg_body = json.loads(lg_raw.decode("utf-8"))
        except Exception:
            lg_body = {}
        lg_graphs = lg_body.get("graphs") if isinstance(lg_body, dict) else None
        lg_ids = [
            str(g.get("graph_id"))
            for g in (lg_graphs or [])
            if isinstance(g, dict) and g.get("graph_id")
        ]
        local_graphs_ok = (
            lg_status == 200
            and "application/json" in lg_ct.lower()
            and isinstance(lg_body, dict)
            and lg_body.get("status") == "ok"
            and lg_body.get("read_only") is True
            and int(lg_body.get("graph_count") or 0) >= 2
            and lg_body.get("all_ready") is True
            and {"article_masterpiece", "five_model_council"}.issubset(set(lg_ids))
        )
        if not local_graphs_ok:
            errors.append(
                f"GET /v2/local-graphs check failed (HTTP {lg_status}, status={lg_body.get('status')!r}, graphs={lg_ids})"
            )
        local_graphs_info = {
            "ok": local_graphs_ok,
            "endpoint": "/v2/local-graphs",
            "http_status": lg_status,
            "content_type": lg_ct,
            "status": lg_body.get("status") if isinstance(lg_body, dict) else None,
            "read_only": bool(lg_body.get("read_only")) if isinstance(lg_body, dict) else False,
            "graph_count": lg_body.get("graph_count") if isinstance(lg_body, dict) else 0,
            "all_ready": bool(lg_body.get("all_ready")) if isinstance(lg_body, dict) else False,
            "graph_ids": lg_ids,
        }
    finally:
        try:
            traversal_sentinel_path.unlink(missing_ok=True)
        except Exception:
            pass
        httpd.shutdown()
        httpd.server_close()
        server_thread.join(timeout=5)

    overall_ok = bool(
        studio_info.get("ok")
        and traces_info.get("ok")
        and artifact_file_info.get("ok")
        and site_discovery_info.get("ok")
        and local_graphs_info.get("ok")
    )
    return (
        {
            "ok": overall_ok,
            "loopback_host": "127.0.0.1",
            "studio": studio_info,
            "local_traces": traces_info,
            "published_artifact_file": artifact_file_info,
            "site_discovery": site_discovery_info,
            "local_graphs": local_graphs_info,
        },
        errors,
    )


def run_step2_waterfall_generate(
    runtime_dir: Path,
    *,
    brief_path: Path,
    brief_sha256: str,
    own_domain: str = COSTS_CONTRACTS_DOMAIN,
    keyword: str = DEFAULT_DEMO_KEYWORD,
    country: str = DEFAULT_DEMO_COUNTRY,
    job_id: str = "bridge-e2e-costs-contracts",
) -> tuple[dict[str, Any], dict[str, str]]:
    """Step 2: Feed exported brief into Waterfall v2 local /v2/generate-masterpiece (dry_run=True)."""
    started = time.perf_counter()
    wf_state_dir = runtime_dir / "waterfall_state"
    wf_state_dir.mkdir(parents=True, exist_ok=True)

    env = _local_stack.build_local_env(
        "waterfall_v2_runner",
        runtime_dir=runtime_dir,
        ephemeral_secrets=True,
    )
    env["WATERFALL_BRIEF_BASE_DIR"] = str(brief_path.parent.resolve())
    _ensure_sys_path(WATERFALL_SCRIPTS_DIR)

    errors: list[str] = []
    http_status = 0
    pipeline_status = ""
    deliverable_keys: list[str] = []
    ssr_html = ""
    markdown_text = ""
    local_output_info: dict[str, Any] = {}
    persisted_files_verified: list[str] = []
    persisted_html_bytes: bytes | None = None
    published_artifact_count = 0
    local_http_endpoints: dict[str, Any] = {"ok": False}
    brief_loaded_verified = False
    brief_freshness_summary: dict[str, Any] = {}
    masterpiece_score_summary: dict[str, Any] = {}

    with _scoped_environ(env, BRIDGE_BLOCKED_ENV_VARS):
        try:
            wf_local = _load_module_from_path("local_bridge_wf_runner", WATERFALL_LOCAL_SERVER_SCRIPT)
            state_store = wf_local.LocalStateStore(wf_state_dir)
            server_mod = wf_local.load_local_server_module(state_store, instance_tag="local_bridge_e2e")

            payload = {
                "job_id": job_id,
                "content_type": DEFAULT_CONTENT_TYPE,
                "keyword": keyword.strip().lower(),
                "location": "United Kingdom",
                "topic": f"UK Construction Contract Adjudication & Cost Recovery ({keyword.strip().lower()})",
                "desired_outcome": (
                    "Provide an authoritative UK statutory adjudication guide covering HGCRA 1996, "
                    "JCT/NEC payment notices, 28-day timetables, and TCC enforcement."
                ),
                "site_description": (
                    f"Costs & Contracts ({own_domain}) delivers UK construction contract administration, "
                    "quantity surveying, JCT/NEC commercial advisory, and statutory adjudication representation."
                ),
                "site_base_url": f"https://{own_domain}",
                "dry_run": True,
                "defer_media": True,
                "save_local": True,
                "upload_gcs": False,
                "use_adaptive_routing": False,
                "use_council_deliberation": False,
                "include_pipeline_result": True,
                "initial_inputs": {
                    "research_brief_path": str(brief_path.resolve()),
                    "research_brief_sha256": brief_sha256,
                    "site_url": f"https://{own_domain}",
                    "country": country.strip().lower(),
                    "synthetic_demo": True,
                },
            }

            http_status, resp = wf_local.dispatch_local_request(
                server_mod,
                state_store,
                "POST",
                "/v2/generate-masterpiece",
                body=payload,
            )

            if http_status != 200 or not isinstance(resp, dict):
                errors.append(f"POST /v2/generate-masterpiece failed (HTTP {http_status})")
            else:
                pipeline_status = str(resp.get("pipeline_status") or "")
                deliverables = resp.get("deliverables")
                if not isinstance(deliverables, dict):
                    errors.append("Response missing deliverables object")
                else:
                    deliverable_keys = sorted(deliverables.keys())
                    ssr_html = str(deliverables.get("masterpiece_page_ssr_html") or "")
                    markdown_text = str(deliverables.get("masterpiece_page_md") or "")
                    if not ssr_html.strip() or "<html" not in ssr_html.lower():
                        errors.append("masterpiece_page_ssr_html missing or not an HTML document")
                    if not markdown_text.strip():
                        errors.append("masterpiece_page_md missing or empty")

                ms = resp.get("masterpiece_score")
                if isinstance(ms, dict):
                    masterpiece_score_summary = {
                        "composite_score": ms.get("composite_score"),
                        "tier": ms.get("tier"),
                        "scoring_mode": ms.get("scoring_mode"),
                    }

                pr = resp.get("pipeline_result")
                if isinstance(pr, dict):
                    freshness = pr.get("research_brief_freshness")
                    if isinstance(freshness, dict):
                        brief_freshness_summary = {
                            "status": freshness.get("status"),
                            "generated_at": freshness.get("generated_at"),
                            "age_days": freshness.get("age_days"),
                            "stale": freshness.get("stale"),
                        }
                        if str(freshness.get("status") or "").upper() in ("FRESH", "FUTURE") and bool(
                            freshness.get("generated_at")
                        ):
                            brief_loaded_verified = True
                    if not brief_loaded_verified and pr.get("research_brief_sha256") == brief_sha256:
                        brief_loaded_verified = True
                    if not brief_loaded_verified:
                        st_init = pr.get("initial_inputs") if isinstance(pr.get("initial_inputs"), dict) else {}
                        brief_loaded_verified = (
                            str(st_init.get("research_brief_sha256") or "").lower() == brief_sha256.lower()
                            and str(st_init.get("research_brief_path") or "") != ""
                        )
                if not brief_loaded_verified:
                    errors.append("Waterfall pipeline_result did not confirm research_brief was loaded")

                local_out = resp.get("local_output")
                if not isinstance(local_out, dict):
                    errors.append("Response missing local_output from LocalStateStore")
                else:
                    local_output_info = {
                        "job_id": local_out.get("job_id"),
                        "output_dir": local_out.get("output_dir"),
                        "file_count": len(local_out.get("files") or []),
                    }
                    out_dir_raw = local_out.get("output_dir")
                    if out_dir_raw:
                        out_dir = Path(str(out_dir_raw))
                        for expected_name in ("masterpiece_page.html", "masterpiece_page.md", "deliverable_manifest.json"):
                            candidate = out_dir / expected_name
                            if candidate.is_file() and candidate.stat().st_size > 0:
                                persisted_files_verified.append(expected_name)
                                if expected_name == "masterpiece_page.html":
                                    persisted_html_bytes = candidate.read_bytes()
                            else:
                                errors.append(f"Expected LocalStateStore artifact missing or empty: {expected_name}")
                    else:
                        errors.append("local_output missing output_dir")

                art_code, art_resp = wf_local.dispatch_local_request(
                    server_mod,
                    state_store,
                    "GET",
                    "/v2/published-artifacts",
                )
                if art_code != 200 or not isinstance(art_resp, dict):
                    errors.append(f"GET /v2/published-artifacts failed (HTTP {art_code})")
                else:
                    out_items = art_resp.get("output_files") or art_resp.get("artifacts") or []
                    published_artifact_count = int(
                        art_resp.get("total_count")
                        or art_resp.get("output_file_count")
                        or len(out_items)
                    )
                    if published_artifact_count <= 0:
                        errors.append("LocalStateStore /v2/published-artifacts returned 0 artifacts")

                local_http_endpoints, endpoint_errors = verify_waterfall_local_http_endpoints(
                    wf_local,
                    server_mod,
                    state_store,
                    job_id=job_id,
                    own_domain=own_domain,
                    expected_html_bytes=persisted_html_bytes,
                )
                errors.extend(endpoint_errors)
        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {exc}")

    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    ok = (
        not errors
        and http_status == 200
        and brief_loaded_verified
        and bool(ssr_html.strip())
        and bool(markdown_text.strip())
        and len(persisted_files_verified) == 3
        and bool(local_http_endpoints.get("ok"))
    )
    report = {
        "stage": "step2_waterfall_generate",
        "ok": ok,
        "elapsed_ms": elapsed_ms,
        "http_status": http_status,
        "dry_run": True,
        "defer_media": True,
        "job_id": job_id,
        "content_type": DEFAULT_CONTENT_TYPE,
        "pipeline_status": pipeline_status,
        "research_brief_path": str(brief_path.resolve()),
        "research_brief_sha256": brief_sha256,
        "research_brief_loaded": brief_loaded_verified,
        "research_brief_freshness": brief_freshness_summary,
        "deliverable_keys": deliverable_keys,
        "ssr_html_bytes": len(ssr_html.encode("utf-8")),
        "markdown_bytes": len(markdown_text.encode("utf-8")),
        "masterpiece_score": masterpiece_score_summary,
        "local_state_store": {
            "state_dir": str(wf_state_dir),
            "local_output": local_output_info,
            "persisted_files_verified": persisted_files_verified,
            "published_artifact_count": published_artifact_count,
        },
        "local_http_endpoints": local_http_endpoints,
        "errors": errors,
    }
    artifacts = {
        "masterpiece_page_ssr_html": ssr_html,
        "masterpiece_page_md": markdown_text,
    }
    return report, artifacts


class _SsrHtmlSignalExtractor(HTMLParser):
    """Extract SEO metadata, headings, JSON-LD, images, and visible text from SSR HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._in_title = False
        self._in_h2 = False
        self._in_script = False
        self._in_style = False
        self._in_json_ld = False
        self._title_buf: list[str] = []
        self._h2_buf: list[str] = []
        self._json_ld_buf: list[str] = []
        self._text_buf: list[str] = []
        self.meta_description: str = ""
        self.canonical_url: str = ""
        self.h2_headings: list[str] = []
        self.json_ld_blocks: list[dict[str, Any]] = []
        self.images: list[dict[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        ad = {k.lower(): (v or "").strip() for k, v in attrs}
        if t == "title":
            self._in_title = True
        elif t == "h2":
            self._in_h2 = True
            self._h2_buf = []
        elif t == "style":
            self._in_style = True
        elif t == "script":
            self._in_script = True
            if ad.get("type", "").lower() == "application/ld+json":
                self._in_json_ld = True
                self._json_ld_buf = []
        elif t == "meta":
            if ad.get("name", "").lower() == "description" and ad.get("content"):
                self.meta_description = ad["content"]
        elif t == "link":
            if ad.get("rel", "").lower() == "canonical" and ad.get("href"):
                self.canonical_url = ad["href"]
        elif t == "img":
            self.images.append({"src": ad.get("src", ""), "alt": ad.get("alt", "")})

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self._in_title = False
        elif t == "h2":
            self._in_h2 = False
            heading = " ".join(" ".join(self._h2_buf).split())
            if heading:
                self.h2_headings.append(heading)
        elif t == "style":
            self._in_style = False
        elif t == "script":
            if self._in_json_ld:
                raw = "".join(self._json_ld_buf).strip()
                if raw:
                    try:
                        parsed = json.loads(raw)
                        if isinstance(parsed, dict):
                            self.json_ld_blocks.append(parsed)
                    except json.JSONDecodeError:
                        pass
            self._in_script = False
            self._in_json_ld = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._title_buf.append(data)
        if self._in_h2:
            self._h2_buf.append(data)
        if self._in_json_ld:
            self._json_ld_buf.append(data)
        if not self._in_script and not self._in_style:
            cleaned = data.strip()
            if cleaned:
                self._text_buf.append(cleaned)

    @property
    def title(self) -> str:
        return " ".join(" ".join(self._title_buf).split())

    @property
    def visible_text(self) -> str:
        return "\n\n".join(self._text_buf)


def extract_ssr_html_signals(ssr_html: str) -> dict[str, Any]:
    parser = _SsrHtmlSignalExtractor()
    parser.feed(str(ssr_html or ""))
    parser.close()
    return {
        "title": parser.title,
        "meta_description": parser.meta_description,
        "canonical_url": parser.canonical_url,
        "h2_headings": parser.h2_headings,
        "schema_markup": parser.json_ld_blocks[0] if parser.json_ld_blocks else None,
        "images": parser.images,
        "visible_text": parser.visible_text,
    }


def run_step3_root_seo_validation(
    runtime_dir: Path,
    *,
    ssr_html: str,
    markdown_text: str,
    own_domain: str = COSTS_CONTRACTS_DOMAIN,
    keyword: str = DEFAULT_DEMO_KEYWORD,
) -> dict[str, Any]:
    """Step 3: Validate Waterfall-generated SSR HTML via Root SEO/GEO Framework FastAPI TestClient."""
    started = time.perf_counter()
    root_data = runtime_dir / "root_api"
    root_data.mkdir(parents=True, exist_ok=True)

    env = _local_stack.build_local_env(
        "root_seo_api",
        runtime_dir=runtime_dir,
        ephemeral_secrets=True,
        log_level="WARNING",
    )
    _ensure_sys_path(REPO_ROOT)

    signals = extract_ssr_html_signals(ssr_html)
    target_url = signals["canonical_url"] or f"https://{own_domain}/services/construction-contract-adjudication"
    errors: list[str] = []
    endpoints: dict[str, Any] = {}

    with _scoped_environ(env, BRIDGE_BLOCKED_ENV_VARS):
        job_store_mod = None
        prev_store = None
        try:
            from fastapi.testclient import TestClient
            from src.api import job_store as job_store_mod_imported
            from src.api.main import app as root_app

            job_store_mod = job_store_mod_imported
            prev_store = getattr(job_store_mod, "_current_store", None)
            sqlite_store = job_store_mod.SQLiteJobStore(db_path=env["JOB_DB_PATH"])
            job_store_mod.set_job_store(sqlite_store)

            with TestClient(root_app) as client:
                # 3.0 Health check (/health)
                r_health = client.get("/health")
                health_body = r_health.json() if r_health.status_code == 200 else {}
                health_ok = (
                    r_health.status_code == 200
                    and health_body.get("status") == "healthy"
                    and health_body.get("service") == "seo-geo-framework"
                )
                endpoints["health"] = {
                    "ok": health_ok,
                    "endpoint": "/health",
                    "http_status": r_health.status_code,
                    "status": health_body.get("status"),
                    "service": health_body.get("service"),
                }
                if not health_ok:
                    errors.append(f"GET /health failed (HTTP {r_health.status_code})")

                # 3a. 12-Gate Validation Engine (/api/v1/validation/audit)
                val_payload: dict[str, Any] = {
                    "content": ssr_html,
                    "target_url": target_url,
                    "focus_keyword": keyword.strip().lower(),
                    "title": signals["title"] or None,
                    "meta_description": signals["meta_description"] or None,
                    "canonical_url": target_url,
                    "h2_headings": signals["h2_headings"] or None,
                    "schema_markup": signals["schema_markup"],
                }
                if signals["images"]:
                    val_payload["images"] = signals["images"]

                r_val = client.post("/api/v1/validation/audit", json=val_payload)
                val_body = r_val.json() if r_val.status_code == 200 else {}
                val_ok = (
                    r_val.status_code == 200
                    and isinstance(val_body.get("seo_quality_score"), (int, float))
                    and int(val_body.get("total_gates_evaluated") or 0) > 0
                )
                endpoints["validation_audit"] = {
                    "ok": val_ok,
                    "endpoint": "/api/v1/validation/audit",
                    "http_status": r_val.status_code,
                    "seo_quality_score": val_body.get("seo_quality_score"),
                    "publish_readiness": val_body.get("publish_readiness"),
                    "total_gates_evaluated": val_body.get("total_gates_evaluated"),
                    "gates_passed": val_body.get("gates_passed"),
                    "gates_warning": val_body.get("gates_warning"),
                    "gates_failed": val_body.get("gates_failed"),
                }
                if not val_ok:
                    errors.append(f"POST /api/v1/validation/audit failed (HTTP {r_val.status_code})")

                # 3b. GEO Citation Propensity Optimizer (/api/v1/geo-optimizer/audit)
                geo_content = signals["visible_text"] or markdown_text or ssr_html
                geo_payload = {
                    "content": geo_content,
                    "target_query": keyword.strip().lower(),
                    "url": target_url,
                }
                r_geo = client.post("/api/v1/geo-optimizer/audit", json=geo_payload)
                geo_body = r_geo.json() if r_geo.status_code == 200 else {}
                geo_ok = (
                    r_geo.status_code == 200
                    and isinstance(geo_body.get("composite_geo_score"), (int, float))
                    and int(geo_body.get("total_word_count") or 0) > 0
                )
                endpoints["geo_optimizer_audit"] = {
                    "ok": geo_ok,
                    "endpoint": "/api/v1/geo-optimizer/audit",
                    "http_status": r_geo.status_code,
                    "composite_geo_score": geo_body.get("composite_geo_score"),
                    "bluf_score": geo_body.get("bluf_score"),
                    "structural_extractability_score": geo_body.get("structural_extractability_score"),
                    "information_gain_grade": geo_body.get("information_gain_grade"),
                    "total_word_count": geo_body.get("total_word_count"),
                }
                if not geo_ok:
                    errors.append(f"POST /api/v1/geo-optimizer/audit failed (HTTP {r_geo.status_code})")

                # 3c. Multi-dimensional Content Audit (/api/v1/audit/content)
                audit_payload: dict[str, Any] = {
                    "topic": keyword.strip().lower(),
                    "content": ssr_html,
                    "seo_title": signals["title"] or None,
                    "meta_description": signals["meta_description"] or None,
                    "focus_keyword": keyword.strip().lower(),
                    "canonical_url": target_url,
                    "schema_markup": signals["schema_markup"],
                }
                r_audit = client.post("/api/v1/audit/content", json=audit_payload)
                audit_body = r_audit.json() if r_audit.status_code == 200 else {}
                scores_obj = audit_body.get("scores") if isinstance(audit_body.get("scores"), dict) else {}
                audit_ok = (
                    r_audit.status_code == 200
                    and isinstance(scores_obj.get("overall_score"), (int, float))
                    and int(audit_body.get("word_count") or 0) > 0
                )
                endpoints["content_audit"] = {
                    "ok": audit_ok,
                    "endpoint": "/api/v1/audit/content",
                    "http_status": r_audit.status_code,
                    "word_count": audit_body.get("word_count"),
                    "flesch_reading_ease": audit_body.get("flesch_reading_ease"),
                    "overall_score": scores_obj.get("overall_score"),
                    "grade": scores_obj.get("letter_grade") or scores_obj.get("grade"),
                    "on_page_seo": scores_obj.get("on_page_seo"),
                    "geo_readiness": scores_obj.get("geo_readiness"),
                    "technical_schema": scores_obj.get("technical_schema"),
                }
                if not audit_ok:
                    errors.append(f"POST /api/v1/audit/content failed (HTTP {r_audit.status_code})")

                # 3d. Root Dashboard cross-app navigation & zero-innerHTML verification (GET /dashboard)
                r_dash = client.get("/dashboard")
                dash_ct = r_dash.headers.get("content-type", "")
                dash_text = r_dash.text
                dash_zero_innerhtml = "innerHTML" not in dash_text
                has_search_silo_link = "127.0.0.1:8081" in dash_text
                has_waterfall_studio_link = "127.0.0.1:8082/v2/studio" in dash_text
                has_blueprint_builder_card = 'id="blueprint-builder-card"' in dash_text
                dash_ok = (
                    r_dash.status_code == 200
                    and "text/html" in dash_ct.lower()
                    and len(dash_text) > 200
                    and dash_zero_innerhtml
                    and has_search_silo_link
                    and has_waterfall_studio_link
                    and has_blueprint_builder_card
                )
                endpoints["dashboard_cross_nav"] = {
                    "ok": dash_ok,
                    "endpoint": "/dashboard",
                    "http_status": r_dash.status_code,
                    "content_type": dash_ct,
                    "html_bytes": len(r_dash.content),
                    "zero_innerhtml": dash_zero_innerhtml,
                    "has_search_silo_link": has_search_silo_link,
                    "has_waterfall_studio_link": has_waterfall_studio_link,
                    "has_blueprint_builder_card": has_blueprint_builder_card,
                }
                if not dash_ok:
                    errors.append(
                        f"GET /dashboard cross-app navigation check failed (HTTP {r_dash.status_code}, content_type={dash_ct!r})"
                    )
        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {exc}")
        finally:
            if job_store_mod is not None:
                cur = getattr(job_store_mod, "_current_store", None)
                if cur is not None and cur is not prev_store:
                    close_fn = getattr(cur, "close", None)
                    if callable(close_fn):
                        try:
                            close_fn()
                        except Exception:
                            pass
                job_store_mod._current_store = prev_store

    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    ok = not errors and bool(endpoints) and all(bool(ep.get("ok")) for ep in endpoints.values())
    return {
        "stage": "step3_root_seo_validation",
        "ok": ok,
        "elapsed_ms": elapsed_ms,
        "extracted_html_signals": {
            "has_title": bool(signals["title"]),
            "has_meta_description": bool(signals["meta_description"]),
            "has_canonical_url": bool(signals["canonical_url"]),
            "h2_count": len(signals["h2_headings"]),
            "has_json_ld": signals["schema_markup"] is not None,
            "image_count": len(signals["images"]),
        },
        "endpoints": endpoints,
        "errors": errors,
    }


DEFAULT_SEARCH_SILO_URL = "http://127.0.0.1:8081"
DEFAULT_WATERFALL_URL = "http://127.0.0.1:8082"


def _redact_handoff_secrets(text: str, extra_secrets: tuple[str, ...] = ()) -> str:
    """Redact API tokens and auth headers from handoff diagnostics."""
    out = str(text or "")
    candidates = [os.getenv("SEARCH_SILO_API_TOKEN") or "", *extra_secrets]
    for secret in candidates:
        s = str(secret or "").strip()
        if s and len(s) >= 4:
            out = out.replace(s, "[REDACTED]")
    out = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._\-]+", r"\1[REDACTED]", out)
    out = re.sub(r"(?i)(x-silo-token\s*[:=]\s*)[A-Za-z0-9._\-]+", r"\1[REDACTED]", out)
    return out


def _normalize_handoff_domain(raw: str) -> str:
    val = str(raw or "").strip()
    if not val:
        return ""
    if "://" in val:
        try:
            parsed = urllib.parse.urlsplit(val)
            return (parsed.hostname or "").strip().lower()
        except ValueError:
            return ""
    return val.split("/")[0].strip().lower()


def _validate_http_base_url(raw_url: str, label: str) -> tuple[str, str | None]:
    val = str(raw_url or "").strip().rstrip("/")
    if not val:
        return "", f"{label} is required."
    try:
        parsed = urllib.parse.urlsplit(val)
    except ValueError as exc:
        return "", f"Invalid {label}: {exc}"
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return "", f"Invalid {label}: must be an http(s) URL."
    return val, None


def _decode_handoff_http_body(raw_bytes: bytes, content_encoding: str | None) -> tuple[str, bool]:
    encoding = str(content_encoding or "").lower()
    is_gzip = "gzip" in encoding or raw_bytes[:2] == b"\x1f\x8b"
    data = gzip.decompress(raw_bytes) if is_gzip else raw_bytes
    return data.decode("utf-8", errors="replace"), is_gzip


def _handoff_http_get_json(
    url: str,
    *,
    silo_token: str | None = None,
    timeout: float = 30.0,
    secrets_to_redact: tuple[str, ...] = (),
) -> tuple[int, dict[str, Any] | None, bool, str | None]:
    """Perform a GET JSON request accepting and transparently decoding gzip responses."""
    headers: dict[str, str] = {
        "Accept": "application/json",
        "Accept-Encoding": "gzip",
    }
    tok = str(silo_token or "").strip()
    if tok:
        headers["X-Silo-Token"] = tok
        headers["Authorization"] = f"Bearer {tok}"

    all_secrets = tuple(s for s in (*secrets_to_redact, tok) if s)
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            resp_headers = getattr(resp, "headers", None)
            encoding = resp_headers.get("Content-Encoding") if resp_headers is not None else None
            raw_bytes = resp.read()
            text, was_gzip = _decode_handoff_http_body(raw_bytes, encoding)
            parsed = json.loads(text) if text.strip() else {}
            if not isinstance(parsed, dict):
                return int(resp.status), None, was_gzip, "Expected JSON object response."
            return int(resp.status), parsed, was_gzip, None
    except urllib.error.HTTPError as exc:
        raw_err = exc.read()
        err_headers = getattr(exc, "headers", None)
        encoding = err_headers.get("Content-Encoding") if err_headers is not None else None
        was_gzip = False
        try:
            err_text, was_gzip = _decode_handoff_http_body(raw_err, encoding)
        except Exception:
            err_text = raw_err.decode("utf-8", errors="replace")
        err_snippet = _redact_handoff_secrets(err_text.strip(), all_secrets)[:300]
        detail = f": {err_snippet}" if err_snippet else ""
        return int(exc.code), None, was_gzip, f"HTTP {exc.code}{detail}"
    except Exception as exc:
        msg = _redact_handoff_secrets(f"{type(exc).__name__}: {exc}", all_secrets)
        return 0, None, False, msg


def _extract_first_handoff_page_id(pages: Any) -> str:
    if not isinstance(pages, list) or not pages:
        return ""
    first = pages[0]
    if isinstance(first, dict):
        return str(first.get("page_id") or first.get("id") or first.get("map_page") or "").strip()
    if isinstance(first, str):
        return first.strip()
    return ""


def _count_handoff_problems(payload: Mapping[str, Any] | None) -> int:
    if not isinstance(payload, Mapping):
        return 0
    problems = payload.get("handoff_problems")
    count = len(problems) if isinstance(problems, (dict, list)) else 0
    counts = payload.get("counts")
    if isinstance(counts, Mapping):
        raw_cnt = counts.get("handoff_problems_count")
        if isinstance(raw_cnt, int) and not isinstance(raw_cnt, bool):
            count = max(count, raw_cnt)
    return count


def _load_silo_bridge_module() -> Any:
    """Load Waterfall's local_search_silo_bridge module from WATERFALL_SCRIPTS_DIR."""
    _ensure_sys_path(WATERFALL_SCRIPTS_DIR)
    return importlib.import_module("local_search_silo_bridge")


def _verify_handoff_bundle_zip(
    clean_domain: str,
    *,
    silo_url: str,
    first_page_id: str,
    silo_page: Mapping[str, Any] | None,
    silo_token: str | None,
    timeout: float,
    secrets_to_redact: tuple[str, ...],
) -> tuple[bool, int, int, list[str]]:
    """Fetch and verify Search Silo handoff-bundle.zip contents against fetch_handoff_page."""
    errors: list[str] = []
    zip_bytes_len = 0
    zip_files_count = 0

    try:
        bridge_mod = _load_silo_bridge_module()
        zip_bytes, _zip_meta = bridge_mod.fetch_handoff_bundle_zip(
            clean_domain,
            silo_url=silo_url,
            silo_token=silo_token,
            timeout=max(1, int(round(timeout))),
        )
    except Exception as exc:
        err_msg = _redact_handoff_secrets(str(exc), secrets_to_redact)
        errors.append(
            f"Search Silo GET /silo/site/{clean_domain}/handoff-bundle.zip failed ({err_msg})"
        )
        return False, zip_bytes_len, zip_files_count, errors

    zip_bytes_len = len(zip_bytes)
    expected_page_file = f"page-{first_page_id}.json"

    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            bad_member = zf.testzip()
            if bad_member is not None:
                errors.append(f"handoff-bundle.zip corrupted member: {bad_member}")
            namelist = zf.namelist()
            zip_files_count = len(namelist)
            has_content_map = "content_map.json" in namelist
            has_page_file = expected_page_file in namelist
            if not has_content_map:
                errors.append("handoff-bundle.zip missing 'content_map.json'.")
            if not has_page_file:
                errors.append(f"handoff-bundle.zip missing {expected_page_file!r}.")
            if bad_member is not None or not has_content_map or not has_page_file:
                return False, zip_bytes_len, zip_files_count, errors

            raw_map = zf.read("content_map.json").decode("utf-8")
            parsed_map = json.loads(raw_map)
            if not isinstance(parsed_map, dict):
                errors.append("handoff-bundle.zip content_map.json must be a JSON object.")

            raw_page = zf.read(expected_page_file).decode("utf-8")
            zip_page = json.loads(raw_page)
            if not isinstance(zip_page, dict):
                errors.append(
                    f"handoff-bundle.zip {expected_page_file} must be a JSON object."
                )
                return False, zip_bytes_len, zip_files_count, errors
    except (zipfile.BadZipFile, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        errors.append(f"handoff-bundle.zip invalid archive ({type(exc).__name__}: {exc})")
        return False, zip_bytes_len, zip_files_count, errors

    zip_ui = zip_page.get("user_input")
    zip_rb = zip_page.get("research_brief")
    if not isinstance(zip_ui, dict):
        errors.append(f"handoff-bundle.zip {expected_page_file} missing 'user_input' object.")
    else:
        zip_fpe = zip_ui.get("first_party_evidence")
        if not (
            "first_party_evidence" in zip_ui
            and isinstance(zip_fpe, list)
            and len(zip_fpe) == 0
        ):
            errors.append(
                f"handoff-bundle.zip {expected_page_file} first_party_evidence must remain "
                f"untouched as [] (got {zip_fpe!r})."
            )

    if not isinstance(zip_rb, dict):
        errors.append(f"handoff-bundle.zip {expected_page_file} missing 'research_brief' object.")

    if silo_page is not None:
        if isinstance(zip_ui, dict) and zip_ui != silo_page.get("user_input"):
            errors.append(
                f"handoff-bundle.zip {expected_page_file} user_input does not match fetch_handoff_page."
            )
        if isinstance(zip_rb, dict) and zip_rb != silo_page.get("research_brief"):
            errors.append(
                f"handoff-bundle.zip {expected_page_file} research_brief does not match fetch_handoff_page."
            )
    else:
        errors.append(
            f"Cannot verify handoff-bundle.zip {expected_page_file} against fetch_handoff_page (page fetch failed)."
        )

    return len(errors) == 0, zip_bytes_len, zip_files_count, errors


def run_handoff_roundtrip_check(
    silo_url: str,
    waterfall_url: str,
    domain: str,
    *,
    silo_token: str | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    """Verify Search Silo -> Waterfall v2 read-only HANDOFF roundtrip parity and evidence invariants."""
    started = time.perf_counter()
    clean_domain = _normalize_handoff_domain(domain)
    effective_token = (
        str(silo_token).strip()
        if silo_token is not None
        else str(os.getenv("SEARCH_SILO_API_TOKEN") or "").strip()
    )
    secrets_to_redact = tuple(s for s in (effective_token, str(silo_token or "").strip()) if s)

    errors: list[str] = []
    clean_silo_url, silo_url_err = _validate_http_base_url(silo_url, "silo_url")
    clean_waterfall_url, wf_url_err = _validate_http_base_url(waterfall_url, "waterfall_url")
    if not clean_domain:
        errors.append("domain is required for handoff roundtrip check.")
    if silo_url_err:
        errors.append(silo_url_err)
    if wf_url_err:
        errors.append(wf_url_err)

    silo_map_status = 0
    silo_page_status = 0
    wf_map_status = 0
    wf_page_status = 0
    silo_map_gzip = False
    silo_page_gzip = False
    wf_map_gzip = False
    wf_page_gzip = False

    silo_pages_count = 0
    wf_pages_count = 0
    silo_problems_count = 0
    wf_problems_count = 0
    first_page_id = ""
    wf_first_page_id = ""

    pages_count_matched = False
    handoff_problems_zero = False
    user_input_matched = False
    research_brief_matched = False
    first_party_evidence_untouched = False
    raw_brief_non_empty = False
    keyword = ""
    zip_bytes_len = 0
    zip_files_count = 0
    zip_bundle_ok = False

    if not errors:
        encoded_domain = urllib.parse.quote(clean_domain, safe="")
        silo_map_url = f"{clean_silo_url}/silo/site/{encoded_domain}/handoff-map"
        wf_map_qs = urllib.parse.urlencode({"domain": clean_domain})
        wf_map_url = f"{clean_waterfall_url}/v2/handoff/map?{wf_map_qs}"

        silo_map_status, silo_map, silo_map_gzip, silo_map_err = _handoff_http_get_json(
            silo_map_url,
            silo_token=effective_token or None,
            timeout=timeout,
            secrets_to_redact=secrets_to_redact,
        )
        if silo_map_status != 200 or silo_map is None:
            errors.append(
                f"Search Silo GET /silo/site/{clean_domain}/handoff-map failed ({silo_map_err or f'HTTP {silo_map_status}'})"
            )

        wf_map_status, wf_map, wf_map_gzip, wf_map_err = _handoff_http_get_json(
            wf_map_url,
            timeout=timeout,
            secrets_to_redact=secrets_to_redact,
        )
        if wf_map_status != 200 or wf_map is None:
            errors.append(
                f"Waterfall GET /v2/handoff/map?domain={clean_domain} failed ({wf_map_err or f'HTTP {wf_map_status}'})"
            )

        if silo_map is not None:
            silo_pages = silo_map.get("pages")
            if not isinstance(silo_pages, list):
                errors.append("Search Silo handoff-map missing 'pages' list.")
            else:
                silo_pages_count = len(silo_pages)
                first_page_id = _extract_first_handoff_page_id(silo_pages)
            silo_problems_count = _count_handoff_problems(silo_map)
            if silo_problems_count != 0:
                errors.append(
                    f"Search Silo handoff-map reported non-zero handoff_problems ({silo_problems_count})."
                )

        if wf_map is not None:
            wf_pages = wf_map.get("pages")
            if not isinstance(wf_pages, list):
                errors.append("Waterfall handoff/map missing 'pages' list.")
            else:
                wf_pages_count = len(wf_pages)
                wf_first_page_id = _extract_first_handoff_page_id(wf_pages)
            wf_problems_count = _count_handoff_problems(wf_map)
            if wf_problems_count != 0:
                errors.append(
                    f"Waterfall handoff/map reported non-zero handoff_problems ({wf_problems_count})."
                )

        if silo_map is not None and wf_map is not None:
            if silo_pages_count <= 0:
                errors.append("Search Silo handoff-map returned 0 pages.")
            if silo_pages_count != wf_pages_count:
                errors.append(
                    f"handoff-map pages_count mismatch: silo={silo_pages_count}, waterfall={wf_pages_count}."
                )
            else:
                pages_count_matched = silo_pages_count > 0
            if wf_first_page_id and first_page_id and wf_first_page_id != first_page_id:
                errors.append(
                    f"handoff-map first_page_id mismatch: silo={first_page_id!r}, waterfall={wf_first_page_id!r}."
                )
            handoff_problems_zero = silo_problems_count == 0 and wf_problems_count == 0

        if not first_page_id and silo_map is not None:
            errors.append("Search Silo handoff-map did not provide a valid first_page_id.")

        if first_page_id:
            encoded_page_id = urllib.parse.quote(first_page_id, safe="")
            silo_page_url = f"{clean_silo_url}/silo/site/{encoded_domain}/handoff-pages/{encoded_page_id}"
            wf_page_qs = urllib.parse.urlencode({"domain": clean_domain, "page_id": first_page_id})
            wf_page_url = f"{clean_waterfall_url}/v2/handoff/page?{wf_page_qs}"
            silo_page: dict[str, Any] | None = None
            wf_page: dict[str, Any] | None = None

            silo_page_status, silo_page, silo_page_gzip, silo_page_err = _handoff_http_get_json(
                silo_page_url,
                silo_token=effective_token or None,
                timeout=timeout,
                secrets_to_redact=secrets_to_redact,
            )
            if silo_page_status != 200 or silo_page is None:
                errors.append(
                    f"Search Silo GET /silo/site/{clean_domain}/handoff-pages/{first_page_id} failed "
                    f"({silo_page_err or f'HTTP {silo_page_status}'})"
                )

            wf_page_status, wf_page, wf_page_gzip, wf_page_err = _handoff_http_get_json(
                wf_page_url,
                timeout=timeout,
                secrets_to_redact=secrets_to_redact,
            )
            if wf_page_status != 200 or wf_page is None:
                errors.append(
                    f"Waterfall GET /v2/handoff/page?domain={clean_domain}&page_id={first_page_id} failed "
                    f"({wf_page_err or f'HTTP {wf_page_status}'})"
                )

            if silo_page is not None and wf_page is not None:
                silo_ui = silo_page.get("user_input")
                wf_ui = wf_page.get("user_input")
                silo_rb = silo_page.get("research_brief")
                wf_rb = wf_page.get("research_brief")

                if not isinstance(silo_ui, dict):
                    errors.append("Search Silo handoff page missing 'user_input' object.")
                if not isinstance(wf_ui, dict):
                    errors.append("Waterfall handoff page missing 'user_input' object.")
                if isinstance(silo_ui, dict) and isinstance(wf_ui, dict):
                    if silo_ui != wf_ui:
                        errors.append(
                            "user_input mismatch between Search Silo and Waterfall (first_party_evidence or brief altered)."
                        )
                    else:
                        user_input_matched = True

                    silo_fpe = silo_ui.get("first_party_evidence")
                    wf_fpe = wf_ui.get("first_party_evidence")
                    silo_fpe_empty = "first_party_evidence" in silo_ui and isinstance(silo_fpe, list) and len(silo_fpe) == 0
                    wf_fpe_empty = "first_party_evidence" in wf_ui and isinstance(wf_fpe, list) and len(wf_fpe) == 0
                    if not silo_fpe_empty or not wf_fpe_empty:
                        errors.append(
                            "first_party_evidence must remain untouched as [] in both Search Silo and Waterfall "
                            f"(silo={silo_fpe!r}, waterfall={wf_fpe!r})."
                        )
                    else:
                        first_party_evidence_untouched = True

                    silo_raw_brief = silo_ui.get("raw_brief")
                    wf_raw_brief = wf_ui.get("raw_brief")
                    raw_brief_non_empty = (
                        isinstance(silo_raw_brief, str)
                        and bool(silo_raw_brief.strip())
                        and isinstance(wf_raw_brief, str)
                        and bool(wf_raw_brief.strip())
                    )
                    if not raw_brief_non_empty:
                        errors.append("user_input.raw_brief must be non-empty in both Search Silo and Waterfall.")

                if not isinstance(silo_rb, dict):
                    errors.append("Search Silo handoff page missing 'research_brief' object.")
                if not isinstance(wf_rb, dict):
                    errors.append("Waterfall handoff page missing 'research_brief' object.")
                if isinstance(silo_rb, dict) and isinstance(wf_rb, dict):
                    if silo_rb != wf_rb:
                        errors.append("research_brief mismatch between Search Silo and Waterfall.")
                    else:
                        research_brief_matched = True

                    silo_kw = str(silo_rb.get("keyword") or "").strip()
                    wf_kw = str(wf_rb.get("keyword") or "").strip()
                    if not silo_kw or not wf_kw:
                        errors.append("research_brief.keyword must be non-empty in both Search Silo and Waterfall.")
                    else:
                        keyword = silo_kw

            zip_bundle_ok, zip_bytes_len, zip_files_count, zip_errors = _verify_handoff_bundle_zip(
                clean_domain,
                silo_url=clean_silo_url,
                first_page_id=first_page_id,
                silo_page=silo_page,
                silo_token=effective_token or None,
                timeout=timeout,
                secrets_to_redact=secrets_to_redact,
            )
            errors.extend(zip_errors)

    redacted_errors = [_redact_handoff_secrets(e, secrets_to_redact) for e in errors]
    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    ok = (
        not redacted_errors
        and pages_count_matched
        and handoff_problems_zero
        and user_input_matched
        and research_brief_matched
        and first_party_evidence_untouched
        and raw_brief_non_empty
        and bool(keyword)
        and zip_bundle_ok
    )
    return {
        "stage": "handoff_roundtrip",
        "ok": ok,
        "elapsed_ms": elapsed_ms,
        "domain": clean_domain,
        "silo_url": clean_silo_url or silo_url,
        "waterfall_url": clean_waterfall_url or waterfall_url,
        "first_page_id": first_page_id or None,
        "pages_count": silo_pages_count,
        "waterfall_pages_count": wf_pages_count,
        "pages_count_matched": pages_count_matched,
        "silo_handoff_problems_count": silo_problems_count,
        "waterfall_handoff_problems_count": wf_problems_count,
        "handoff_problems_zero": handoff_problems_zero,
        "user_input_matched": user_input_matched,
        "research_brief_matched": research_brief_matched,
        "first_party_evidence_untouched": first_party_evidence_untouched,
        "raw_brief_non_empty": raw_brief_non_empty,
        "keyword": keyword,
        "keyword_non_empty": bool(keyword),
        "zip_bytes": zip_bytes_len,
        "zip_files_count": zip_files_count,
        "zip_bundle_ok": zip_bundle_ok,
        "gzip_decoded": {
            "silo_map": silo_map_gzip,
            "silo_page": silo_page_gzip,
            "waterfall_map": wf_map_gzip,
            "waterfall_page": wf_page_gzip,
        },
        "http_statuses": {
            "silo_map": silo_map_status,
            "silo_page": silo_page_status,
            "waterfall_map": wf_map_status,
            "waterfall_page": wf_page_status,
        },
        "errors": redacted_errors,
    }


def run_local_bridge_e2e(
    *,
    runtime_dir: str | os.PathLike[str] | None = None,
    work_dir: str | os.PathLike[str] | None = None,
    own_domain: str = COSTS_CONTRACTS_DOMAIN,
    keyword: str = DEFAULT_DEMO_KEYWORD,
    country: str = DEFAULT_DEMO_COUNTRY,
    check_handoff: bool = False,
    silo_url: str | None = None,
    waterfall_url: str | None = None,
    silo_token: str | None = None,
) -> dict[str, Any]:
    """Execute the full 3-app local E2E bridge: Search Silo -> Waterfall v2 -> Root SEO/GEO Framework."""
    started = time.perf_counter()
    if runtime_dir is None and work_dir is not None:
        runtime_dir = work_dir

    def _execute(base_dir: Path, *, temp_cleaned: bool) -> dict[str, Any]:
        step1 = run_step1_search_silo_brief(
            base_dir,
            own_domain=own_domain,
            keyword=keyword,
            country=country,
        )

        if step1["ok"]:
            step2, artifacts = run_step2_waterfall_generate(
                base_dir,
                brief_path=Path(step1["research_brief_path"]),
                brief_sha256=step1["research_brief_sha256"],
                own_domain=own_domain,
                keyword=keyword,
                country=country,
            )
        else:
            step2 = {
                "stage": "step2_waterfall_generate",
                "ok": False,
                "elapsed_ms": 0.0,
                "skipped": True,
                "errors": ["Skipped because Step 1 (Search Silo brief export) failed."],
            }
            artifacts = {"masterpiece_page_ssr_html": "", "masterpiece_page_md": ""}

        if step2["ok"]:
            step3 = run_step3_root_seo_validation(
                base_dir,
                ssr_html=artifacts["masterpiece_page_ssr_html"],
                markdown_text=artifacts["masterpiece_page_md"],
                own_domain=own_domain,
                keyword=keyword,
            )
        else:
            step3 = {
                "stage": "step3_root_seo_validation",
                "ok": False,
                "elapsed_ms": 0.0,
                "skipped": True,
                "errors": ["Skipped because Step 2 (Waterfall v2 generation) failed."],
            }

        handoff_roundtrip: dict[str, Any] | None = None
        if check_handoff:
            effective_silo_url = (
                str(silo_url or "").strip()
                or str(os.getenv("SEARCH_SILO_URL") or "").strip()
                or str(os.getenv("SEARCH_SILO_LOCAL_URL") or "").strip()
                or DEFAULT_SEARCH_SILO_URL
            )
            effective_wf_url = (
                str(waterfall_url or "").strip()
                or str(os.getenv("WATERFALL_LOCAL_URL") or "").strip()
                or DEFAULT_WATERFALL_URL
            )
            handoff_roundtrip = run_handoff_roundtrip_check(
                effective_silo_url,
                effective_wf_url,
                own_domain,
                silo_token=silo_token,
            )

        silo_nav = step1.get("studio_cross_nav") or {"ok": False, "endpoint": "/"}
        wf_nav = (step2.get("local_http_endpoints") or {}).get("studio") or {
            "ok": False,
            "endpoint": "/v2/studio",
        }
        root_nav = (step3.get("endpoints") or {}).get("dashboard_cross_nav") or {
            "ok": False,
            "endpoint": "/dashboard",
        }
        cross_nav_ok = bool(
            silo_nav.get("ok") and wf_nav.get("ok") and root_nav.get("ok")
        )
        all_ok = bool(
            step1["ok"]
            and step2["ok"]
            and step3["ok"]
            and cross_nav_ok
            and (handoff_roundtrip["ok"] if handoff_roundtrip is not None else True)
        )
        report: dict[str, Any] = {
            "bridge": "local_3app_e2e",
            "status": "ok" if all_ok else "error",
            "ok": all_ok,
            "all_ok": all_ok,
            "zero_gcp": True,
            "zero_paid_apis": True,
            "synthetic_demo": True,
            "runtime_dir": None if temp_cleaned else str(base_dir),
            "temp_runtime_cleaned": temp_cleaned,
            "timestamp_utc": _utc_now_iso(),
            "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 2),
            "cross_app_navigation": {
                "ok": cross_nav_ok,
                "root_dashboard": root_nav,
                "search_silo_studio": silo_nav,
                "waterfall_studio": wf_nav,
            },
            "stages": {
                "step1_search_silo_brief": step1,
                "step2_waterfall_generate": step2,
                "step3_root_seo_validation": step3,
            },
        }
        if handoff_roundtrip is not None:
            report["handoff_roundtrip"] = handoff_roundtrip
        return report

    if runtime_dir is not None and str(runtime_dir).strip():
        target = Path(runtime_dir).expanduser().resolve()
        target.mkdir(parents=True, exist_ok=True)
        return _execute(target, temp_cleaned=False)

    with tempfile.TemporaryDirectory(prefix="seo_local_bridge_e2e_") as tmp_dir:
        return _execute(Path(tmp_dir).resolve(), temp_cleaned=True)


# Canonical alias matching TASK-146 contract (`local_bridge_e2e.run_bridge_e2e()`).
run_bridge_e2e = run_local_bridge_e2e


def format_bridge_table(report: Mapping[str, Any]) -> str:
    """Format the 3-app local E2E bridge report as a compact ASCII summary."""
    stages = report.get("stages") or {}
    lines = [
        "3-APP LOCAL E2E BRIDGE (Zero GCP / Zero Paid APIs / Synthetic Demo)",
        "-" * 92,
    ]
    labels = (
        ("step1_search_silo_brief", "Step 1: Search Silo -> Brief + SHA256"),
        ("step2_waterfall_generate", "Step 2: Brief -> Waterfall v2 Local"),
        ("step3_root_seo_validation", "Step 3: SSR HTML -> Root SEO/GEO API"),
    )
    for key, label in labels:
        st = stages.get(key) or {}
        status = "PASS" if st.get("ok") else "FAIL"
        elapsed = f"{float(st.get('elapsed_ms') or 0.0):.1f}ms"
        if st.get("ok"):
            if key == "step1_search_silo_brief":
                sha_short = str(st.get("research_brief_sha256") or "")[:12]
                detail = f"sha256={sha_short}..., schema_ok=True, synthetic_demo={st.get('synthetic_demo')}"
            elif key == "step2_waterfall_generate":
                ep = st.get("local_http_endpoints") or {}
                studio_st = (ep.get("studio") or {}).get("http_status")
                traces_st = (ep.get("local_traces") or {}).get("http_status")
                art_ok = (ep.get("published_artifact_file") or {}).get("ok")
                disc_st = (ep.get("site_discovery") or {}).get("http_status")
                graphs_st = (ep.get("local_graphs") or {}).get("http_status")
                detail = (
                    f"HTTP {st.get('http_status')}, html={st.get('ssr_html_bytes')}B, "
                    f"md={st.get('markdown_bytes')}B, artifacts={len((st.get('local_state_store') or {}).get('persisted_files_verified') or [])}, "
                    f"studio={studio_st}, traces={traces_st}, artifact_file_ok={art_ok}, discovery={disc_st}, graphs={graphs_st}"
                )
            else:
                eps = st.get("endpoints") or {}
                v_score = (eps.get("validation_audit") or {}).get("seo_quality_score")
                g_score = (eps.get("geo_optimizer_audit") or {}).get("composite_geo_score")
                a_score = (eps.get("content_audit") or {}).get("overall_score")
                detail = f"validation={v_score}, geo={g_score}, content_audit={a_score}"
        else:
            detail = "; ".join(str(e) for e in (st.get("errors") or ["failed"]))
        lines.append(f"{label:<38} | {status:<4} | {elapsed:<8} | {detail}")
    handoff_rt = report.get("handoff_roundtrip")
    if isinstance(handoff_rt, Mapping):
        hr_status = "PASS" if handoff_rt.get("ok") else "FAIL"
        hr_elapsed = f"{float(handoff_rt.get('elapsed_ms') or 0.0):.1f}ms"
        if handoff_rt.get("ok"):
            hr_detail = (
                f"domain={handoff_rt.get('domain')}, pages={handoff_rt.get('pages_count')}, "
                f"first_page={handoff_rt.get('first_page_id')}, first_party_evidence=[]"
            )
        else:
            hr_detail = "; ".join(str(e) for e in (handoff_rt.get("errors") or ["failed"]))
        lines.append(f"{'Handoff: Silo <-> Waterfall Roundtrip':<38} | {hr_status:<4} | {hr_elapsed:<8} | {hr_detail}")
    lines.append("-" * 92)
    cross_nav_ok = bool((report.get("cross_app_navigation") or {}).get("ok"))
    lines.append(
        f"OVERALL: {'ALL 3 BRIDGE STAGES PASSED' if report.get('ok') else 'BRIDGE FAILED'} "
        f"(cross_nav_ok={cross_nav_ok}, total={float(report.get('elapsed_ms') or 0.0):.1f}ms)"
    )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="local_bridge_e2e.py",
        description="Run the 3-app local E2E bridge (Search Silo -> Waterfall v2 -> Root SEO/GEO API) with zero GCP / zero paid APIs.",
    )
    parser.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    parser.add_argument(
        "--runtime-dir",
        "--work-dir",
        dest="runtime_dir",
        default=None,
        help="Optional runtime/work directory to keep SQLite/brief/Waterfall artifacts (defaults to an auto-cleaned temp dir).",
    )
    parser.add_argument(
        "--check-handoff",
        action="store_true",
        default=False,
        help="Also verify Search Silo <-> Waterfall v2 read-only HANDOFF roundtrip parity and evidence invariants.",
    )
    parser.add_argument(
        "--silo-url",
        default=None,
        help="Search Silo base URL for --check-handoff (defaults to SEARCH_SILO_URL or http://127.0.0.1:8081).",
    )
    parser.add_argument(
        "--waterfall-url",
        default=None,
        help="Waterfall v2 base URL for --check-handoff (defaults to WATERFALL_LOCAL_URL or http://127.0.0.1:8082).",
    )
    parser.add_argument(
        "--domain",
        default=COSTS_CONTRACTS_DOMAIN,
        help=f"Target site domain for --check-handoff (default: {COSTS_CONTRACTS_DOMAIN}).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.check_handoff:
        report = run_local_bridge_e2e(
            runtime_dir=args.runtime_dir,
            own_domain=args.domain,
            check_handoff=True,
            silo_url=args.silo_url,
            waterfall_url=args.waterfall_url,
        )
    else:
        report = run_local_bridge_e2e(runtime_dir=args.runtime_dir)
    if args.json_output:
        print(json.dumps(report, indent=2, allow_nan=False))
    else:
        print(format_bridge_table(report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
