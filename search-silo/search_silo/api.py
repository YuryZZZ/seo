"""Optional HTTP API. Needs `pip install fastapi uvicorn`.
Run: uvicorn search_silo.api:app --port 8090

Every route except /health needs `Authorization: Bearer $SEARCH_SILO_API_TOKEN`.
Every route that reads or writes site data takes the site's own domain (`own_domain`) and opens
that site's database file (see jobs.db_path_for), so two sites never share one database.
Routes mirror the CLI commands in cli.py and call the same functions with the same arguments."""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import math
import os
import re
import secrets
import time
import urllib.request
from datetime import date, timedelta
from typing import Annotated, Any, Optional

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from . import (
    ai_visibility,
    cloud_vault,
    competitors,
    export_brief,
    fastapi_llm,
    geo_2027,
    handoff_export,
    http,
    jobs,
    langfuse_tracer,
    prompt_approval,
    report_html,
    selfcheck,
    silo_mapper,
    site_audit,
    trends,
    web_auth,
)
from .errors import NotConfigured, ProviderError, NotSupported
from .page_audit import audit_url, domain_of
from .providers import bing as bing_mod
from .registry import ENGINES, Registry
from .store import Store

LOCALHOST_CORS_ORIGIN_REGEX = r"^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$"
CORS_ALLOW_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
CORS_ALLOW_HEADERS = ["Authorization", "X-Silo-Token", "Content-Type", "Accept"]


def _is_production_env() -> bool:
    return (
        bool((os.getenv("K_SERVICE") or "").strip())
        or bool((os.getenv("CLOUD_RUN_JOB") or "").strip())
        or (os.getenv("SEARCH_SILO_ENV") or "").strip().lower() == "production"
    )


def _cors_explicit_origins() -> list[str]:
    raw = (os.getenv("SEARCH_SILO_CORS_ORIGINS") or "").strip()
    if not raw:
        return []
    origins: list[str] = []
    for part in raw.split(","):
        origin = part.strip().rstrip("/")
        if not origin or origin == "*" or "*" in origin:
            continue
        if not origin.startswith(("http://", "https://")):
            continue
        if origin not in origins:
            origins.append(origin)
    return origins


def _configure_cors(target_app: FastAPI) -> bool:
    """Register localhost-only CORS outside production, or explicit non-wildcard origins when configured."""
    is_prod = _is_production_env()
    explicit_origins = _cors_explicit_origins()
    if is_prod and not explicit_origins:
        return False
    target_app.add_middleware(
        CORSMiddleware,
        allow_origins=explicit_origins,
        allow_origin_regex=None if is_prod else LOCALHOST_CORS_ORIGIN_REGEX,
        allow_credentials=True,
        allow_methods=CORS_ALLOW_METHODS,
        allow_headers=CORS_ALLOW_HEADERS,
    )
    return True


app = FastAPI(title="search-silo", version="0.2.0")
_configure_cors(app)
app.add_middleware(GZipMiddleware, minimum_size=1024)
reg = Registry()
cloud_vault.install_token_sources()

MAX_ITEMS = 200            # keywords / queries per request
MAX_ITEM_CHARS = 200       # one keyword or query
MAX_ENGINES = 8
MAX_TOP = 50               # top / top_n
MAX_LIMIT = 1000           # site-audit page limit
MAX_DAYS = 480             # Search Console window
MAX_DOMAIN_CHARS = 253
MAX_SITE_CHARS = 300

Keyword = Annotated[str, Field(max_length=MAX_ITEM_CHARS)]
_HOST_RE = re.compile(r"[A-Za-z0-9.-]+")
_VALID_HOST_RE = re.compile(
    r"^(?:"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*"
    r"|\[[0-9A-Fa-f:]+\]"
    r")(?::([0-9]{1,5}))?$"
)
OAUTH_STATE_COOKIE = "silo_oauth_state"
OAUTH_STATE_TTL_S = 900

COSTS_CONTRACTS_DOMAIN = "costs-and-contracts-30591337479.europe-west2.run.app"
COSTS_CONTRACTS_DOMAINS = (
    COSTS_CONTRACTS_DOMAIN,
    "costsandcontracts.co.uk",
    "www.costsandcontracts.co.uk",
)
COSTS_CONTRACTS_SITE = {
    "domain": COSTS_CONTRACTS_DOMAIN,
    "brand": "Costs & Contracts",
    "country": "gb",
    "language": "en",
    "service": "UK Construction Adjudication",
}
COSTS_CONTRACTS_GCS_BRIEFS_PREFIX = (
    os.getenv("SEARCH_SILO_BRIEFS_PREFIX")
    or "gs://redbuilt-websites-search-silo/costs-and-contracts/"
)
COSTS_CONTRACTS_ROADMAP = (
    {
        "step": 1,
        "name": "canonical_knowledge_graph",
        "summary": "Canonical knowledge graph layer (service -> cost -> contract clause -> risk -> SLA -> pages).",
    },
    {
        "step": 2,
        "name": "service_structure_depth",
        "summary": "10-section service structure depth: overview, pricing, contract_terms, compliance, risk, sla, implementation, roi, faq, comparison.",
    },
    {
        "step": 3,
        "name": "topic_subtopic_quality_scale",
        "summary": "Upgraded topic/subtopic quality and scale across the repository architecture baseline.",
    },
    {
        "step": 4,
        "name": "clause_level_contract_research_pack",
        "summary": "Clause-level contract research pack.",
    },
    {
        "step": 5,
        "name": "cost_intelligence_model",
        "summary": "Cost intelligence model and scenario projections.",
    },
    {
        "step": 6,
        "name": "full_crosslink_architecture",
        "summary": "Full cross-link architecture across services, clauses, costs, and pages.",
    },
    {
        "step": 7,
        "name": "coverage_gap_report",
        "summary": "Machine-readable coverage gap report.",
    },
    {
        "step": 8,
        "name": "production_bundles",
        "summary": "Export production bundles (site_map, service_topic_keyword_map, page_blueprints).",
    },
)
COSTS_CONTRACTS_DOCUMENTED_ARTIFACTS = {
    "docs": (
        "docs/COSTS_CONTRACTS_SITE_STRUCTURE.md",
        "docs/COSTS_CONTRACTS_SITE_STRUCTURE_100k.md",
        "docs/FULL_SCALE_COSTS_CONTRACTS_RESEARCH_LOG.md",
    ),
    "scripts": (
        "scripts/build_full_scale_cost_contracts.py",
        "scripts/build_costs_contracts_implementation_exports.py",
        "scripts/build_costs_contracts_rollout_plan.py",
        "scripts/generate_costs_contracts_drafts.py",
        "scripts/generate_costs_contracts_framework.py",
        "scripts/validate_costs_contracts_outputs.py",
        "scripts/create_costs_contracts_subfolder.py",
        "scripts/compile_and_ingest_costs_contracts_silo_research.py",
        "scripts/audit_all_costs_contracts_competitors.py",
        "scripts/build_costs_contracts_full_keyword_universe.py",
    ),
    "source": (
        "src/full_scale_cost_contracts.py",
    ),
    "documented_outputs": (
        "output/full_scale/knowledge_graph.json",
        "output/full_scale/service_structure_map.json",
        "output/full_scale/topic_subtopic_keyword_index.json",
        "output/full_scale/contract_clause_research_pack.json",
        "output/full_scale/cost_intelligence_model.json",
        "output/full_scale/crosslink_architecture.json",
        "output/full_scale/coverage_gap_report.json",
        "output/full_scale/production_exports/site_map.json",
        "output/full_scale/production_exports/service_topic_keyword_map.json",
        "output/full_scale/production_exports/page_blueprints.json",
        "output/full_scale/summary.json",
    ),
}


def _is_costs_contracts_domain(dom: str) -> bool:
    return str(dom or "").strip().lower() in COSTS_CONTRACTS_DOMAINS


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _safe_int(value: Any) -> int:
    if isinstance(value, bool) or value is None:
        return 0
    try:
        if isinstance(value, int):
            return value
        num = float(value)
        if not math.isfinite(num):
            return 0
        return int(num)
    except (TypeError, ValueError, OverflowError):
        return 0


def build_site_developments(dom: str, pack: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Curated read-only Costs & Contracts research/developments summary.

    Returns None for other sites. Performs no filesystem reads, outbound calls, or
    secret access; DB facts come from the site content pack and repo paths are
    documented relative references from the recorded research log.
    """
    if not _is_costs_contracts_domain(dom):
        return None
    pack_dict = _as_dict(pack)
    silo_map = _as_dict(pack_dict.get("silo_map"))
    briefs = _as_list(pack_dict.get("content_briefs"))
    leaderboard = _as_list(pack_dict.get("leaderboard"))
    citation_report = _as_dict(pack_dict.get("ai_citation_report"))
    generated_pages_count = len(_as_list(pack_dict.get("generated_pages")))

    silo_summary = _as_dict(silo_map.get("summary"))
    services: list[str] = []
    for silo in _as_list(silo_map.get("silos")):
        if isinstance(silo, dict) and silo.get("service"):
            services.append(str(silo["service"]))

    brief_summaries: list[dict[str, Any]] = []
    completeness_counts = {"serp": 0, "competitor_pages": 0, "owned_metrics": 0, "ai_citations": 0}
    missing_data_items: list[str] = []
    seen_missing: set[str] = set()
    with_v48 = 0
    with_geo_2027 = 0
    for row in briefs:
        if not isinstance(row, dict):
            continue
        brief = _as_dict(row.get("brief"))
        geo = _as_dict(row.get("geo_2027"))
        schema_ver = brief.get("schema_version")
        if str(schema_ver or "") == "4.8":
            with_v48 += 1
        has_geo = bool(geo)
        if has_geo:
            with_geo_2027 += 1
        dc = _as_dict(brief.get("data_completeness"))
        for key in completeness_counts:
            if dc.get(key):
                completeness_counts[key] += 1
        for item in _as_list(brief.get("missing_data")):
            s_item = str(item)
            if s_item not in seen_missing:
                seen_missing.add(s_item)
                if len(missing_data_items) < 25:
                    missing_data_items.append(s_item)
        serp_obj = _as_dict(brief.get("serp"))
        serp_engines = serp_obj.get("engines")
        ai_cites = brief.get("ai_citations")
        brief_summaries.append({
            "keyword": row.get("keyword"),
            "slug": row.get("slug"),
            "country": row.get("country"),
            "updated_at": row.get("updated_at"),
            "brief_schema_version": schema_ver,
            "has_geo_2027": has_geo,
            "geo_standard": geo.get("standard") if has_geo else None,
            "data_completeness": dc,
            "serp_engines": sorted(serp_engines.keys()) if isinstance(serp_engines, dict) else [],
            "competitor_count": len(_as_list(brief.get("competitors"))),
            "ai_citation_engines": sorted(ai_cites.keys()) if isinstance(ai_cites, dict) else [],
        })

    lb_all: list[dict[str, Any]] = []
    for row in leaderboard:
        if not isinstance(row, dict):
            continue
        lb_all.append({
            "domain": row.get("domain"),
            "is_own": bool(row.get("is_own")),
            "keywords_ranked": row.get("keywords_ranked"),
            "appearances": row.get("appearances"),
            "top3": row.get("top3"),
            "avg_position": row.get("avg_position"),
            "visibility": row.get("visibility"),
        })
    lb_top = lb_all[:10]

    engines_raw = citation_report.get("engines") if isinstance(citation_report, dict) else {}
    engines_obj = engines_raw if isinstance(engines_raw, dict) else {}
    ai_engines = sorted(engines_obj.keys())
    total_queries = 0
    own_cited_in = 0
    cited_counter: dict[str, int] = {}
    own_flags: dict[str, bool] = {}
    for engine in ai_engines:
        e_data = _as_dict(engines_obj.get(engine))
        if not e_data:
            continue
        total_queries += _safe_int(e_data.get("queries"))
        own_cited_in += _safe_int(e_data.get("own_cited_in"))
        for item in _as_list(e_data.get("most_cited_domains")):
            if not isinstance(item, dict) or not item.get("domain"):
                continue
            d_name = str(item["domain"])
            cited_counter[d_name] = cited_counter.get(d_name, 0) + _safe_int(item.get("queries_cited_in"))
            if item.get("is_own"):
                own_flags[d_name] = True
    own_share = round(own_cited_in / total_queries, 3) if total_queries else None
    all_cited = [
        {"domain": d_name, "queries_cited_in": count, "is_own": bool(own_flags.get(d_name, False))}
        for d_name, count in sorted(cited_counter.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    top_cited = all_cited[:10]

    site_info = dict(COSTS_CONTRACTS_SITE)
    site_info["domain"] = str(dom or "").strip().lower() or COSTS_CONTRACTS_DOMAIN

    return {
        "available": True,
        "site": site_info,
        "summary": {
            "briefs_count": len(brief_summaries),
            "briefs_with_v4_8": with_v48,
            "briefs_with_geo_2027": with_geo_2027,
            "has_silo_map": bool(silo_map),
            "generated_pages_count": generated_pages_count,
            "leaderboard_domains_count": len(leaderboard),
            "ai_citation_engines_count": len(ai_engines),
        },
        "silo_map_summary": {
            "available": bool(silo_map),
            "db_id": silo_map.get("db_id"),
            "services": services,
            "services_count": silo_summary.get("services_count"),
            "total_pages": silo_summary.get("total_pages"),
            "total_keywords_mapped": silo_summary.get("total_keywords_mapped"),
            "live_research_enabled": silo_summary.get("live_research_enabled"),
        },
        "briefs_summary": brief_summaries,
        "live_research_completeness": {
            "total_briefs": len(brief_summaries),
            "briefs_with_serp": completeness_counts["serp"],
            "briefs_with_competitor_pages": completeness_counts["competitor_pages"],
            "briefs_with_owned_metrics": completeness_counts["owned_metrics"],
            "briefs_with_ai_citations": completeness_counts["ai_citations"],
            "missing_data_unique_count": len(seen_missing),
            "missing_data_items": missing_data_items,
        },
        "leaderboard_summary": {
            "total_domains": len(leaderboard),
            "top_domains": lb_top,
            "all_domains": lb_all,
        },
        "ai_citation_summary": {
            "engines": ai_engines,
            "total_queries": total_queries,
            "own_cited_in": own_cited_in,
            "own_citation_share": own_share,
            "top_cited_domains": top_cited,
            "all_cited_domains": all_cited,
        },
        "roadmap": [dict(step) for step in COSTS_CONTRACTS_ROADMAP],
        "documented_baseline": {
            "research_log_generated_utc": "2026-03-03",
            "cli_command": "framework-costs-contracts-full-scale",
            "gcs_content_briefs_prefix": COSTS_CONTRACTS_GCS_BRIEFS_PREFIX,
            "artifact_count": len(COSTS_CONTRACTS_DOCUMENTED_ARTIFACTS["documented_outputs"]),
            "docs": list(COSTS_CONTRACTS_DOCUMENTED_ARTIFACTS["docs"]),
            "scripts": list(COSTS_CONTRACTS_DOCUMENTED_ARTIFACTS["scripts"]),
            "source": list(COSTS_CONTRACTS_DOCUMENTED_ARTIFACTS["source"]),
            "documented_outputs": list(COSTS_CONTRACTS_DOCUMENTED_ARTIFACTS["documented_outputs"]),
        },
        "sources_note": (
            "Curated read-only summary of completed Costs & Contracts research and DB content-pack data. "
            "No live paid API calls or runtime filesystem reads are performed; repository paths are documented relative references."
        ),
    }


def _session_email(request: Request) -> str | None:
    cookie_val = request.cookies.get(web_auth.COOKIE_NAME)
    if not cookie_val:
        return None
    _sync_vault_if_present()
    if not (os.getenv("SESSION_SECRET_KEY") or os.getenv("SEARCH_SILO_API_TOKEN")):
        return None
    try:
        sess = web_auth.read_session(cookie_val)
    except Exception:
        return None
    return (sess.get("email") if sess else None) or None


def _token_auth_status(
    authorization: Optional[str],
    x_silo_token: Optional[str],
) -> tuple[bool, bool]:
    expected = (os.getenv("SEARCH_SILO_API_TOKEN") or "").strip()
    if not expected:
        return False, False
    supplied = (x_silo_token or "").strip()
    if not supplied:
        auth_val = authorization or ""
        supplied = auth_val[7:].strip() if auth_val.lower().startswith("bearer ") else ""
    return bool(supplied and hmac.compare_digest(supplied.encode(), expected.encode())), True


def _authenticated_actor(request: Request) -> str | None:
    email = _session_email(request)
    if email:
        return email
    valid, _ = _token_auth_status(
        request.headers.get("authorization"),
        request.headers.get("x-silo-token"),
    )
    return "token_auth" if valid else None


def _is_authenticated(request: Request) -> bool:
    return _authenticated_actor(request) is not None


def require_token(
    request: Request,
    authorization: Optional[str] = Header(default=None),
    x_silo_token: Optional[str] = Header(default=None, alias="X-Silo-Token"),
) -> None:
    """Every API route except /health requires EITHER:
    1. A verified Google (Gmail) sign-in session cookie (`silo_session`), OR
    2. `X-Silo-Token: $SEARCH_SILO_API_TOKEN` / `Authorization: Bearer $SEARCH_SILO_API_TOKEN`."""
    if _session_email(request):
        return
    valid, configured = _token_auth_status(authorization, x_silo_token)
    if not configured:
        raise HTTPException(503, "SEARCH_SILO_API_TOKEN is not set; the API is disabled")
    if not valid:
        raise HTTPException(401, "Sign in with Google or pass a valid X-Silo-Token")


api = APIRouter(dependencies=[Depends(require_token)])


# ---------------------------------------------------------------- per-site storage

def _norm_country(value: Optional[str], default: str = "gb") -> str:
    return (value or "").strip().lower() or default


def _norm_lang(value: Optional[str], default: str = "en") -> str:
    return (value or "").strip().lower() or default


def _norm_engines(raw: list[str]) -> list[str]:
    out: list[str] = []
    for item in raw or []:
        e = (item or "").strip().lower()
        if e and e not in out:
            out.append(e)
    return out


def _clean_kw(value: Optional[str]) -> str:
    return (value or "").strip().lower()


def _clean_keywords(raw: list[str]) -> list[str]:
    out: list[str] = []
    for item in raw or []:
        kw = " ".join((item or "").split()).lower()
        if kw and kw not in out:
            out.append(kw)
    return out


def checked_domain(own_domain: Optional[str]) -> str:
    """A plain host name only: letters, digits, dots, hyphens; no '..', no leading dot or hyphen,
    at most 253 characters. Returns the normalised domain. Anything else is a 422."""
    value = own_domain.strip() if isinstance(own_domain, str) else ""
    if (not value or len(value) > MAX_DOMAIN_CHARS or ".." in value or value[0] in ".-"
            or not _HOST_RE.fullmatch(value)):
        raise HTTPException(422, "own_domain must be a plain host name such as example.com")
    try:
        return domain_of(value)
    except ValueError:
        raise HTTPException(422, "own_domain must be a plain host name such as example.com")


def store_for(own_domain: str) -> Store:
    """The database file (or Cloud SQL site_domain partition) that belongs to one site."""
    domain = checked_domain(own_domain)
    return Store(jobs.db_path_for(os.getenv("SEARCH_SILO_DB"), domain), site_domain=domain)


def _vault_store() -> Store:
    return Store()


def _sync_vault_if_present() -> None:
    st = cloud_vault._open_existing_vault_store()
    if st is not None:
        try:
            cloud_vault.sync_cloud_credentials_to_env(st)
        finally:
            st.close()


def _require_own_domain(own_domain: Optional[str]) -> str:
    cleaned = own_domain.strip() if isinstance(own_domain, str) else ""
    if not cleaned:
        raise HTTPException(422, "own_domain is required when save is true")
    return cleaned


# ---------------------------------------------------------------- error mapping (one place)

def _not_configured(_request: Request, exc: NotConfigured) -> JSONResponse:
    return JSONResponse(status_code=503, content={"status": "not_configured", "detail": str(exc)})


def _provider_error(_request: Request, exc: ProviderError) -> JSONResponse:
    return JSONResponse(status_code=502, content={"status": "error", "detail": str(exc)})


def _bad_value(_request: Request, exc: ValueError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"status": "error", "detail": str(exc)})


app.add_exception_handler(NotConfigured, _not_configured)
app.add_exception_handler(ProviderError, _provider_error)
app.add_exception_handler(ValueError, _bad_value)


def _not_supported(_request: Request, exc: NotSupported) -> JSONResponse:
    return JSONResponse(status_code=422, content={"status": "not_supported", "detail": str(exc)})


app.add_exception_handler(NotSupported, _not_supported)


# ---------------------------------------------------------------- request bodies

class ResearchRequest(BaseModel):
    own_domain: str = Field(max_length=MAX_DOMAIN_CHARS)
    keywords: list[Keyword] = Field(min_length=1, max_length=MAX_ITEMS)
    engines: list[str] = Field(default=["google", "bing"], max_length=MAX_ENGINES)
    country: str = Field(default="gb", max_length=8)
    top_n: int = Field(default=10, ge=1, le=MAX_TOP)
    audit: bool = True
    page_speed: bool = False


class CitationRequest(BaseModel):
    own_domain: str = Field(max_length=MAX_DOMAIN_CHARS)
    queries: list[Keyword] = Field(min_length=1, max_length=MAX_ITEMS)


class GscImportRequest(BaseModel):
    own_domain: str = Field(max_length=MAX_DOMAIN_CHARS)
    site: str = Field(max_length=MAX_SITE_CHARS)
    days: int = Field(default=90, ge=1, le=MAX_DAYS)
    country: str = Field(default="gb", max_length=8)
    include_ai: bool = True


class BingImportRequest(BaseModel):
    own_domain: str = Field(max_length=MAX_DOMAIN_CHARS)
    site: str = Field(max_length=MAX_SITE_CHARS)


class VolumesRequest(BaseModel):
    own_domain: str = Field(max_length=MAX_DOMAIN_CHARS)
    keywords: Optional[list[Keyword]] = Field(default=None, max_length=MAX_ITEMS)
    country: str = Field(default="gb", max_length=8)
    language: str = Field(default="en", max_length=8)


class SerpFeaturesRequest(BaseModel):
    own_domain: str = Field(max_length=MAX_DOMAIN_CHARS)
    keywords: Optional[list[Keyword]] = Field(default=None, max_length=MAX_ITEMS)
    country: str = Field(default="gb", max_length=8)


class BacklinksRequest(BaseModel):
    own_domain: str = Field(max_length=MAX_DOMAIN_CHARS)
    top: int = Field(default=20, ge=1, le=MAX_TOP)


class BriefsRequest(BaseModel):
    own_domain: str = Field(max_length=MAX_DOMAIN_CHARS)
    top_n: int = Field(default=10, ge=1, le=MAX_TOP)


# ---------------------------------------------------------------- routes

@app.get("/health")
def health():
    return {"status": "ok"}


@api.get("/providers")
def providers():
    return reg.status()


def _record_run_safe(
    store: Any,
    step: str,
    detail: dict[str, Any] | str | None = None,
    *,
    status: str = "ok",
    site_domain: str | None = None,
    started_at: str | None = None,
) -> int | None:
    """Persist a run/search audit record in job_runs without breaking minimal test stubs."""
    if store is None or not hasattr(store, "record_run"):
        return None
    try:
        return store.record_run(step, detail, status=status, site_domain=site_domain, started_at=started_at)
    except Exception:
        return None


@api.get("/serp")
def serp(q: str = Query(..., min_length=1, max_length=MAX_ITEM_CHARS),
         engines: str = Query("google,bing,duckduckgo,brave", max_length=200),
         country: str = Query("gb", max_length=8),
         save: bool = False,
         own_domain: Optional[str] = Query(None, max_length=MAX_DOMAIN_CHARS)):
    q = (q or "").strip()
    if not q:
        raise HTTPException(422, "q is required")
    raw_names = [e for e in (engines or "").split(",") if e.strip()]
    if len(raw_names) > MAX_ENGINES:
        raise HTTPException(422, f"at most {MAX_ENGINES} engines")
    names = _norm_engines(raw_names)
    country = _norm_country(country)
    # Preserve explicit save=True validation contract while always recording every search in DB
    dom = _require_own_domain(own_domain) if save else (checked_domain(own_domain) if (own_domain or "").strip() else "")
    store = store_for(dom) if dom else _vault_store()
    try:
        resps = reg.serp_multi(q, names, country=country)
        for r in resps:
            try:
                store.save_serp(r, country, site_domain=dom or None)
            except Exception:
                pass
        _record_run_safe(
            store,
            "serp",
            {
                "query": q,
                "engines": names,
                "country": country,
                "results_count": sum(len(r.items) for r in resps),
                "statuses": {r.engine: r.status for r in resps},
            },
            site_domain=dom or None,
        )
        return [r.to_dict() for r in resps]
    finally:
        store.close()


@api.get("/audit")
def audit(url: str = Query(..., max_length=2048),
          own_domain: Optional[str] = Query(None, max_length=MAX_DOMAIN_CHARS)):
    url = (url or "").strip()
    if not url:
        raise HTTPException(422, "url is required")
    dom = checked_domain(own_domain) if (own_domain or "").strip() else ""
    result = audit_url(url)
    store = store_for(dom) if dom else _vault_store()
    try:
        try:
            store.save_audit(result)
        except Exception:
            pass
        _record_run_safe(
            store,
            "page_audit",
            {"url": url, "status": result.get("status"), "word_count": result.get("word_count")},
            status="ok" if result.get("status") == "ok" else str(result.get("status") or "error"),
            site_domain=dom or None,
        )
    finally:
        store.close()
    return result


@api.post("/research")
def research(req: ResearchRequest):
    dom = checked_domain(req.own_domain)
    country = _norm_country(req.country)
    keywords = _clean_keywords(req.keywords)
    if not keywords:
        raise HTTPException(422, "keywords are required")
    store = store_for(dom)
    try:
        engines = [e for e in _norm_engines(req.engines) if e in ENGINES]          # the CLI drops unknown engines
        res = competitors.research(store, reg, keywords, dom, engines, country,
                                   top_n=req.top_n, audit=req.audit, page_speed=req.page_speed)
        _record_run_safe(
            store,
            "research",
            {
                "keywords_count": len(keywords),
                "engines": engines,
                "country": country,
                "urls_found": res.get("urls_found"),
                "domains_found": res.get("domains_found"),
                "audits": res.get("audits"),
            },
            site_domain=dom,
        )
        try:
            from . import langfuse_logger
            langfuse_logger.log_trace_and_score(
                "search_silo.research",
                {"own_domain": dom, "keywords": keywords, "engines": engines, "country": country, "result": res},
                score_name="urls_found",
                score_value=float(res.get("urls_found") or 0),
                tags=["search_silo", "research", f"domain:{dom}"],
            )
        except Exception:
            pass
        return res
    finally:
        store.close()


@api.get("/report")
def report(own_domain: str = Query(..., max_length=MAX_DOMAIN_CHARS),
           top_n: int = Query(10, ge=1, le=MAX_TOP)):
    dom = checked_domain(own_domain)
    store = store_for(dom)
    try:
        return competitors.full_report(store, dom, top_n)
    finally:
        store.close()


@api.get("/report.html", response_class=HTMLResponse)
def report_html_page(own_domain: str = Query(..., max_length=MAX_DOMAIN_CHARS),
                     top_n: int = Query(10, ge=1, le=MAX_TOP)):
    dom = checked_domain(own_domain)
    store = store_for(dom)
    try:
        return HTMLResponse(report_html.build_report(store, dom, top_n))
    finally:
        store.close()


@api.get("/trends")
def trends_route(own_domain: str = Query(..., max_length=MAX_DOMAIN_CHARS),
                 top_n: int = Query(10, ge=1, le=MAX_TOP)):
    dom = checked_domain(own_domain)
    store = store_for(dom)
    try:
        return trends.full_trends(store, dom, top_n)
    finally:
        store.close()


@api.get("/brief")
def brief(own_domain: str = Query(..., max_length=MAX_DOMAIN_CHARS),
          keyword: str = Query(..., min_length=1, max_length=MAX_ITEM_CHARS),
          top_n: int = Query(10, ge=1, le=MAX_TOP)):
    dom = checked_domain(own_domain)
    kw = _clean_kw(keyword)
    if not kw:
        raise HTTPException(422, "keyword is required")
    store = store_for(dom)
    try:
        return export_brief.keyword_brief(store, kw, dom, top_n)
    finally:
        store.close()


@api.post("/briefs")
def briefs(req: BriefsRequest):
    dom = checked_domain(req.own_domain)
    store = store_for(dom)
    try:
        out_dir = os.path.join(os.getenv("SEARCH_SILO_BRIEFS_DIR") or "briefs", dom)
        res = export_brief.export_briefs(store, dom, out_dir, req.top_n)
        _record_run_safe(store, "export_briefs", {"top_n": req.top_n, "exported": res.get("exported") if isinstance(res, dict) else None}, site_domain=dom)
        return res
    finally:
        store.close()


@api.get("/site-audit")
def site_audit_route(site: str = Query(..., min_length=1, max_length=MAX_SITE_CHARS),
                     limit: int = Query(200, ge=1, le=MAX_LIMIT),
                     save: bool = False,
                     own_domain: Optional[str] = Query(None, max_length=MAX_DOMAIN_CHARS)):
    site = (site or "").strip()
    if not site:
        raise HTTPException(422, "site is required")
    dom = _require_own_domain(own_domain) if save else (checked_domain(own_domain) if (own_domain or "").strip() else "")
    store = store_for(dom) if dom else _vault_store()
    try:
        res = site_audit.audit_site(site, limit=limit, store=store)
        res.pop("results", None)            # the per-page list is large; the CLI drops it too
        _record_run_safe(
            store,
            "site_audit",
            {"site": site, "limit": limit, "pages_audited": res.get("pages_audited") or res.get("audited")},
            site_domain=dom or None,
        )
        return res
    finally:
        store.close()


@api.post("/import/gsc")
def import_gsc(req: GscImportRequest):
    dom = checked_domain(req.own_domain)
    country = _norm_country(req.country)
    store = store_for(dom)
    try:
        end = date.today() - timedelta(days=2)
        start = end - timedelta(days=req.days)
        rows = reg.gsc.search_analytics(req.site, start.isoformat(), end.isoformat())
        out: dict[str, Any] = {"gsc": store.save_owned(req.site, "gsc", rows, start.isoformat(), end.isoformat())}
        store.add_keywords([x.keys.get("query", "") for x in rows], country, "gsc")
        if req.include_ai:
            ai = reg.gsc.search_analytics(req.site, start.isoformat(), end.isoformat(), generative_ai=True)
            out["gsc_generative_ai"] = store.save_owned(req.site, "gsc_ai", ai, start.isoformat(), end.isoformat())
        return out
    finally:
        store.close()


@api.post("/import/bing")
def import_bing(req: BingImportRequest):
    dom = checked_domain(req.own_domain)
    store = store_for(dom)
    try:
        return {"bing_queries": store.save_owned(req.site, "bing", reg.bing.query_stats(req.site)),
                "bing_pages": store.save_owned(req.site, "bing_pages", reg.bing.page_stats(req.site))}
    finally:
        store.close()


@api.post("/volumes")
def volumes(req: VolumesRequest):
    dom = checked_domain(req.own_domain)
    country = _norm_country(req.country)
    language = _norm_lang(req.language)
    kws: Optional[list[str]] = None
    if req.keywords is not None:
        kws = _clean_keywords(req.keywords)
        if not kws:
            raise HTTPException(422, "keywords are required")
    store = store_for(dom)
    try:
        res = competitors.fetch_volumes(store, reg, kws, country, language)
        _record_run_safe(store, "volumes", {"country": country, "keywords_count": len(kws) if kws else 0}, site_domain=dom)
        return res
    finally:
        store.close()


@api.post("/serp-features")
def serp_features(req: SerpFeaturesRequest):
    dom = checked_domain(req.own_domain)
    country = _norm_country(req.country)
    kws: Optional[list[str]] = None
    if req.keywords:
        kws = _clean_keywords(req.keywords)
        if not kws:
            raise HTTPException(422, "keywords are required")
    store = store_for(dom)
    try:
        if kws is None:
            kws = store.all_keywords(country)
        res = competitors.fetch_serp_features(store, reg, kws, dom, country)
        _record_run_safe(store, "serp_features", {"country": country, "keywords_count": len(kws or [])}, site_domain=dom)
        return res
    finally:
        store.close()


@api.post("/backlinks")
def backlinks(req: BacklinksRequest):
    dom = checked_domain(req.own_domain)
    store = store_for(dom)
    try:
        res = competitors.fetch_backlinks(store, reg, dom, req.top)
        _record_run_safe(store, "backlinks", {"top": req.top}, site_domain=dom)
        return res
    finally:
        store.close()


@api.get("/ai/access")
def ai_access(site: str = Query(..., min_length=1, max_length=MAX_SITE_CHARS)):
    site = (site or "").strip()
    if not site:
        raise HTTPException(422, "site is required")
    return ai_visibility.ai_crawler_access(site)


@api.get("/ai/ready")
def ai_ready(url: str = Query(..., min_length=1, max_length=2048)):
    url = (url or "").strip()
    if not url:
        raise HTTPException(422, "url is required")
    return ai_visibility.ai_readiness(url)


@api.post("/ai/citations")
def ai_citations(req: CitationRequest):
    dom = checked_domain(req.own_domain)
    queries = _clean_keywords(req.queries)
    if not queries:
        raise HTTPException(422, "queries are required")
    store = store_for(dom)
    try:
        res = ai_visibility.citation_check(store, reg, queries, dom)
        _record_run_safe(
            store,
            "ai_citations",
            {"queries_count": len(queries), "engines": sorted((res.get("engines") or {}).keys()) if isinstance(res, dict) else []},
            site_domain=dom,
        )
        try:
            from . import langfuse_logger
            eng = res.get("engines") or {}
            ans = sum(int((v or {}).get("queries_answered") or 0) for v in eng.values()) if isinstance(eng, dict) else 0
            langfuse_logger.log_trace_and_score(
                "search_silo.ai_citations",
                {"own_domain": dom, "queries": queries, "result": res},
                score_name="queries_answered",
                score_value=float(ans),
                tags=["search_silo", "ai_citations", f"domain:{dom}"],
            )
        except Exception:
            pass
        return res
    finally:
        store.close()


@api.get("/ai/report")
def ai_report(own_domain: str = Query(..., max_length=MAX_DOMAIN_CHARS)):
    dom = checked_domain(own_domain)
    store = store_for(dom)
    try:
        return ai_visibility.citation_report(store, dom)
    finally:
        store.close()


@api.get("/geo/2027")
def geo_2027_endpoint(
    own_domain: str = Query(..., max_length=MAX_DOMAIN_CHARS),
    keyword: str = Query(..., max_length=MAX_ITEM_CHARS),
    country: str = Query("gb", max_length=8),
    top_n: int = Query(10, ge=1, le=MAX_TOP),
):
    dom = checked_domain(own_domain)
    country = _norm_country(country)
    kw = _clean_kw(keyword)
    if not kw:
        raise HTTPException(422, "keyword is required")
    store = store_for(dom)
    try:
        return geo_2027.geo_2027_brief(store, kw, dom, country=country, top_n=top_n)
    finally:
        store.close()


class SiloMapRequest(BaseModel):
    services: list[Keyword] = Field(min_length=1, max_length=50)
    own_domain: str = Field(default="", max_length=MAX_DOMAIN_CHARS)
    brand_name: str = Field(default="", max_length=160)
    country: str = Field(default="gb", max_length=8)
    language: str = Field(default="en", max_length=8)
    audience: str = Field(default="", max_length=240)
    live_research: bool = False


class SiloChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    flow_id: Optional[str] = Field(default=None, max_length=120)
    model: Optional[str] = Field(default=None, max_length=120)
    own_domain: Optional[str] = Field(default=None, max_length=MAX_DOMAIN_CHARS)
    silo_context: Optional[dict[str, Any]] = None


class ProviderKeysRequest(BaseModel):
    keys: dict[str, str] = Field(default_factory=dict)


class ProviderTestRequest(BaseModel):
    only: Optional[list[str]] = Field(default=None, max_length=30)
    include_paid: bool = False


class OAuthClientRequest(BaseModel):
    family: str = Field(pattern="^(google|bing)$")
    client_id: str = Field(min_length=3, max_length=500)
    client_secret: str = Field(min_length=3, max_length=500)


class OAuthPopupRequest(BaseModel):
    service: str = Field(min_length=2, max_length=60)


class BudgetCapRequest(BaseModel):
    provider: str = Field(min_length=2, max_length=60)
    daily_cap: int = Field(ge=0, le=100000)
    site_domain: str = Field(default="", max_length=MAX_DOMAIN_CHARS)


class GeneratePageRequest(BaseModel):
    own_domain: str = Field(min_length=3, max_length=MAX_DOMAIN_CHARS)
    keyword: Keyword
    slug: str = Field(min_length=1, max_length=240)
    title: str = Field(min_length=3, max_length=260)
    service: str = Field(default="", max_length=160)
    country: str = Field(default="gb", max_length=8)
    flow_id: Optional[str] = Field(default=None, max_length=120)
    model: Optional[str] = Field(default=None, max_length=120)


_RETIRED_ATTRS = {"openai", "perplexity"}
_RETIRED_NAMES = {"openai_web_search", "perplexity_sonar"}


def _valid_proto(value: str) -> str | None:
    if not value or any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        return None
    v = value.strip().lower()
    return v if v in ("http", "https") else None


def _valid_host(value: str) -> str | None:
    if not value or any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        return None
    v = value.strip()
    if not v or len(v) > 255 or ".." in v:
        return None
    if any(ch in v for ch in ("/", "\\", "@", "?", "#", ",", " ")):
        return None
    m = _VALID_HOST_RE.fullmatch(v)
    if not m:
        return None
    port_str = m.group(1)
    if port_str is not None:
        port = int(port_str)
        if port < 1 or port > 65535:
            return None
    return v


def _host_only(host_port: str) -> str:
    v = host_port.strip().lower()
    if v.startswith("["):
        end = v.find("]")
        return v[1:end] if end != -1 else v
    return v.split(":", 1)[0]


def _trust_proxy_headers() -> bool:
    for name in ("TRUST_PROXY_HEADERS", "TRUST_FORWARDED_HOST"):
        if (os.getenv(name) or "").strip().lower() in {"1", "true", "yes", "on"}:
            return True
    return False


def _is_trusted_forwarded_host(fwd_host: str) -> bool:
    allowed_hosts_raw = (os.getenv("ALLOWED_PUBLIC_HOSTS") or os.getenv("ALLOWED_HOSTS") or "").strip()
    if not allowed_hosts_raw:
        return True
    fwd_lower = fwd_host.lower()
    fwd_name = _host_only(fwd_lower)
    allowed_hosts = {h.strip().lower() for h in allowed_hosts_raw.split(",") if h.strip()}
    return fwd_lower in allowed_hosts or fwd_name in allowed_hosts


def _public_base_url(request: Request) -> str:
    base = (os.getenv("PUBLIC_BASE_URL") or "").strip().rstrip("/")
    if base:
        return base
    if _trust_proxy_headers():
        fwd_host = _valid_host(request.headers.get("x-forwarded-host") or "")
        if fwd_host and _is_trusted_forwarded_host(fwd_host):
            proto = _valid_proto(request.headers.get("x-forwarded-proto") or "") or _valid_proto(request.url.scheme) or "https"
            return f"{proto}://{fwd_host}"
    return str(request.base_url).rstrip("/")


def _callback_url(request: Request) -> str:
    return f"{_public_base_url(request)}/auth/google/callback"


def _oauth_callback_url(request: Request, family: str) -> str:
    return f"{_public_base_url(request)}/oauth/{family}/callback"


def _sanitize_error_text(val: Any, max_len: int = 200) -> str:
    text = str(val or "")
    text = re.sub(r"<[^>]*>", " ", text)
    text = text.replace("<", "").replace(">", "")
    text = re.sub(r"[\x00-\x1f\x7f\u2028\u2029]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > max_len:
        text = text[: max_len - 3].rstrip() + "..."
    return text or "oauth_error"


def _safe_json_for_script(obj: Any) -> str:
    raw = json.dumps(obj, ensure_ascii=False, allow_nan=False)
    return (
        raw.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _popup_html(title: str, message: str, payload: dict[str, Any], status_code: int = 200) -> HTMLResponse:
    safe_title = html.escape(title, quote=True)
    safe_msg = html.escape(message, quote=True)
    clean_payload = dict(payload)
    if "error" in clean_payload and clean_payload["error"] is not None:
        clean_payload["error"] = _sanitize_error_text(clean_payload["error"])
    js_payload = _safe_json_for_script(clean_payload)
    nonce = secrets.token_urlsafe(16)
    auto_close = "true" if clean_payload.get("ok") else "false"
    body = f"""<!doctype html><html><head><meta charset="utf-8"><title>{safe_title}</title>
<style nonce="{nonce}">body{{font-family:system-ui,sans-serif;background:#0b1020;color:#e8eefc;padding:28px;line-height:1.5}}
.box{{background:#121a30;border:1px solid #233154;border-radius:12px;padding:20px;max-width:540px;margin:20px auto}}
h2{{margin-top:0;color:#8ec0ff}}code{{background:#080d1a;padding:3px 6px;border-radius:6px;color:#ffd479;word-break:break-all}}
button{{background:#4f8cff;color:#fff;border:none;border-radius:8px;padding:8px 14px;cursor:pointer;font-weight:600}}</style>
</head><body><div class="box"><h2>{safe_title}</h2><p>{safe_msg}</p>
<button id="close-btn" type="button">Close Window</button></div>
<script nonce="{nonce}">
document.getElementById("close-btn").addEventListener("click", function() {{ window.close(); }});
try {{
  if (window.opener) {{
    window.opener.postMessage({js_payload}, window.location.origin);
  }}
}} catch (e) {{}}
if ({auto_close}) {{
  setTimeout(function() {{ window.close(); }}, 400);
}}
</script></body></html>"""
    csp = (
        f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
        f"base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )
    return HTMLResponse(
        body,
        status_code=status_code,
        headers={
            "Content-Security-Policy": csp,
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


def _oauth_state_secret() -> bytes | None:
    _sync_vault_if_present()
    raw = (
        os.getenv("OAUTH_STATE_SIGNING_KEY")
        or os.getenv("SESSION_SECRET_KEY")
        or os.getenv("SEARCH_SILO_API_TOKEN")
        or ""
    ).strip()
    return raw.encode("utf-8") if raw else None


def _cookie_secure(request: Request) -> bool:
    if request.url.scheme == "https":
        return True
    if _trust_proxy_headers() and _valid_proto(request.headers.get("x-forwarded-proto") or "") == "https":
        return True
    return _is_production_env()


def _sign_oauth_browser_state(service: str, family: str, authed: bool, admin_actor: str = "") -> str:
    secret = _oauth_state_secret()
    if not secret:
        raise HTTPException(503, "SESSION_SECRET_KEY or SEARCH_SILO_API_TOKEN is not set; OAuth is disabled")
    payload: dict[str, Any] = {
        "service": service,
        "family": family,
        "authed": bool(authed),
        "nonce": secrets.token_urlsafe(12),
        "exp": int(time.time()) + OAUTH_STATE_TTL_S,
    }
    if admin_actor:
        payload["admin"] = admin_actor
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":"), allow_nan=False).encode("utf-8")).decode("ascii")
    sig = hmac.new(secret, body.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def _verify_oauth_browser_state(cookie_val: str | None) -> dict[str, Any] | None:
    secret = _oauth_state_secret()
    if not secret or not isinstance(cookie_val, str) or "." not in cookie_val:
        return None
    body, sig = cookie_val.rsplit(".", 1)
    try:
        body_bytes = body.encode("ascii")
    except UnicodeEncodeError:
        return None
    expected = hmac.new(secret, body_bytes, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        pad = "=" * (-len(body) % 4)
        data = json.loads(base64.urlsafe_b64decode(body + pad).decode("utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    exp = data.get("exp")
    if isinstance(exp, bool) or not isinstance(exp, (int, float)) or not math.isfinite(exp) or exp < time.time():
        return None
    svc = data.get("service")
    if not isinstance(svc, str) or svc not in cloud_vault.POPUP_SERVICES:
        return None
    return data


def _set_oauth_cookies(response: Response, request: Request, service: str, family: str, authed: bool, admin_actor: str = "") -> None:
    cookie_secure = _cookie_secure(request)
    signed_state = _sign_oauth_browser_state(service, family, authed=authed, admin_actor=admin_actor)
    response.set_cookie(
        "silo_oauth_svc",
        service,
        max_age=OAUTH_STATE_TTL_S,
        httponly=True,
        secure=cookie_secure,
        samesite="lax",
    )
    response.set_cookie(
        OAUTH_STATE_COOKIE,
        signed_state,
        max_age=OAUTH_STATE_TTL_S,
        httponly=True,
        secure=cookie_secure,
        samesite="lax",
    )


@app.get("/auth/login")
def auth_login(request: Request):
    return RedirectResponse("/oauth/start/webui_admin", status_code=302)


def _complete_popup_result(request: Request, result: dict[str, Any], default_family: str = "google") -> HTMLResponse:
    if result.get("service") == "webui_admin":
        email = (result.get("email") or "").strip().lower()
        if not email:
            return _popup_html(
                "Google Account Email Missing",
                "Google sign-in did not return an email address.",
                {"type": "silo-oauth-done", "ok": False, "service": "webui_admin", "error": "missing email"},
                status_code=400,
            )
        allowed = web_auth.allowed_emails()
        if allowed and email not in allowed:
            return _popup_html(
                "Access Denied",
                f"Google account {email} is not in ALLOWED_GOOGLE_EMAILS.",
                {"type": "silo-oauth-done", "ok": False, "service": "webui_admin", "error": f"Access denied for {email}"},
                status_code=403,
            )
        resp = _popup_html(
            "Signed In to Search Silo Studio",
            f"Authenticated as {email}. This popup will close automatically.",
            {"type": "silo-oauth-done", "ok": True, "service": "webui_admin", "email": email},
        )
        resp.set_cookie(
            key=web_auth.COOKIE_NAME,
            value=web_auth.make_session_cookie(email, result.get("name", "")),
            max_age=web_auth.SESSION_TTL_S,
            httponly=True,
            secure=_cookie_secure(request),
            samesite="lax",
        )
        return resp

    svc = result.get("service", default_family)
    return _popup_html(
        "Service Connected",
        f"{svc} is now authenticated and encrypted in Cloud SQL. This window will close automatically.",
        {"type": "silo-oauth-done", "ok": True, "service": svc, "result": result},
    )


@app.get("/oauth/start/{service}")
def oauth_start_service(service: str, request: Request):
    if service not in cloud_vault.POPUP_SERVICES:
        raise HTTPException(404, f"Unknown OAuth service: {service}")
    actor = _authenticated_actor(request)
    authed = actor is not None
    if service != "webui_admin" and not authed:
        expected = (os.getenv("SEARCH_SILO_API_TOKEN") or "").strip()
        if not expected:
            raise HTTPException(503, "SEARCH_SILO_API_TOKEN is not set; the API is disabled")
        raise HTTPException(401, "Sign in with Google or pass a valid X-Silo-Token")
    family = cloud_vault.POPUP_SERVICES[service]["family"]
    cb = _oauth_callback_url(request, family)
    store = _vault_store()
    try:
        url = cloud_vault.start_popup_oauth(store, service, cb, public_base_url=_public_base_url(request))
        resp = RedirectResponse(url, status_code=302)
        _set_oauth_cookies(resp, request, service, family, authed=authed, admin_actor=actor or "")
        return resp
    except HTTPException:
        raise
    except Exception as exc:
        safe_err = _sanitize_error_text(exc)
        return _popup_html(
            "Google Web OAuth Client Setup Required" if family == "google" else "OAuth Client Setup Required",
            safe_err,
            {"type": "silo-oauth-done", "ok": False, "service": service, "error": safe_err, "callback_url": cb},
            status_code=400,
        )
    finally:
        store.close()


def _validate_bing_broker_payload(encoded_payload: str) -> None:
    if not isinstance(encoded_payload, str) or not encoded_payload.strip():
        raise ValueError("Invalid Bing OAuth payload")
    try:
        pad = "=" * (-len(encoded_payload) % 4)
        tok = json.loads(base64.urlsafe_b64decode(encoded_payload + pad).decode("utf-8"))
    except Exception as exc:
        raise ValueError("Invalid Bing OAuth payload") from exc
    if not isinstance(tok, dict):
        raise ValueError("Invalid Bing OAuth payload")
    access_raw = tok.get("access_token")
    access = access_raw.strip() if isinstance(access_raw, str) else ""
    if not access or len(access) < 8:
        raise ValueError("Bing OAuth token is missing or malformed")
    req = urllib.request.Request(
        f"{bing_mod.BWT_OAUTH}GetUserSites",
        headers={"Authorization": f"Bearer {access}", "Accept": "application/json"},
    )
    with http.no_redirect_urlopen(req, timeout=15) as resp:
        try:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        except ValueError as exc:
            raise ValueError("Bing token validation failed: invalid JSON response") from exc
    if not isinstance(data, dict) or not isinstance(data.get("d"), list):
        raise ValueError("Bing token validation failed: unexpected GetUserSites response")


def _check_provider_oauth_admin(
    request: Request,
    cookie_state: dict[str, Any],
    service: str,
    family: str = "",
) -> HTMLResponse | None:
    if service == "webui_admin":
        return None
    caller_actor = _authenticated_actor(request)
    cookie_admin = (cookie_state.get("admin") or "").strip()
    err_base: dict[str, Any] = {"type": "silo-oauth-done", "ok": False, "service": service}
    if family:
        err_base["family"] = family
    if not caller_actor:
        if not (cookie_state.get("authed") and cookie_admin == "token_auth"):
            return _popup_html(
                "Authentication Required",
                "Sign in as Search Silo Studio admin before connecting provider accounts.",
                {**err_base, "error": "authentication_required"},
                status_code=401,
            )
    if caller_actor and cookie_admin and caller_actor != "token_auth" and cookie_admin != "token_auth" and caller_actor != cookie_admin:
        return _popup_html(
            "Admin Session Mismatch",
            "OAuth callback does not match the initiating administrator session.",
            {**err_base, "error": "admin_session_mismatch"},
            status_code=403,
        )
    return None


def _handle_broker_receive(
    request: Request,
    service: str,
    cookie_state: dict[str, Any],
    payload: str = "",
    state: str = "",
) -> HTMLResponse:
    if state:
        broker_key = cloud_vault._broker_signing_key()
        valid_param = False
        if "." in state:
            if broker_key:
                body, sig = state.rsplit(".", 1)
                exp_sig = hmac.new(broker_key, body.encode("utf-8"), hashlib.sha256).hexdigest()
                if hmac.compare_digest(sig, exp_sig):
                    try:
                        pad = "=" * (-len(body) % 4)
                        sdata = json.loads(base64.urlsafe_b64decode(body + pad).decode("utf-8"))
                        sexp = sdata.get("exp") if isinstance(sdata, dict) else None
                        if (
                            isinstance(sexp, (int, float))
                            and not isinstance(sexp, bool)
                            and math.isfinite(sexp)
                            and sexp >= time.time()
                        ):
                            valid_param = True
                    except Exception:
                        valid_param = False
            if not valid_param:
                try:
                    st_data = cloud_vault._verify_state(state)
                    valid_param = st_data.get("service") == service
                except Exception:
                    valid_param = False
        if not valid_param:
            return _popup_html(
                "Invalid OAuth State",
                "Invalid or expired OAuth state parameter.",
                {"type": "silo-oauth-done", "ok": False, "service": service, "error": "invalid_state"},
                status_code=403,
            )

    auth_err = _check_provider_oauth_admin(request, cookie_state, service)
    if auth_err is not None:
        return auth_err

    if not payload:
        return _popup_html(
            "Missing OAuth Payload",
            "OAuth broker callback did not include a token payload.",
            {"type": "silo-oauth-done", "ok": False, "service": service, "error": "missing_payload"},
            status_code=400,
        )
    store = _vault_store()
    try:
        cloud_vault.sync_cloud_credentials_to_env(store)
        if service == "bing":
            _validate_bing_broker_payload(payload)
        result = cloud_vault.finish_broker_oauth(store, service, payload)
    except Exception as exc:
        safe_err = _sanitize_error_text(exc)
        return _popup_html(
            "Authentication Failed",
            safe_err,
            {"type": "silo-oauth-done", "ok": False, "service": service, "error": safe_err},
            status_code=400,
        )
    finally:
        store.close()
    return _complete_popup_result(request, result)


@app.get("/oauth/receive")
def oauth_broker_receive_default(request: Request, payload: str = "", state: str = ""):
    cookie_state = _verify_oauth_browser_state(request.cookies.get(OAUTH_STATE_COOKIE))
    if not cookie_state:
        return _popup_html(
            "Invalid OAuth Session",
            "Missing or invalid browser OAuth state cookie. Please restart sign-in.",
            {"type": "silo-oauth-done", "ok": False, "service": "webui_admin", "error": "invalid_oauth_state"},
            status_code=403,
        )
    svc = cookie_state["service"]
    cookie_svc = (request.cookies.get("silo_oauth_svc") or "").strip()
    if cookie_svc and cookie_svc != svc:
        return _popup_html(
            "OAuth Service Mismatch",
            "OAuth service cookie mismatch. Please restart sign-in.",
            {"type": "silo-oauth-done", "ok": False, "service": svc, "error": "oauth_service_mismatch"},
            status_code=403,
        )
    return _handle_broker_receive(request, svc, cookie_state, payload=payload, state=state)


@app.get("/oauth/receive/{service}")
def oauth_broker_receive(request: Request, service: str, payload: str = "", state: str = ""):
    if service not in cloud_vault.POPUP_SERVICES:
        return _popup_html(
            "Unsupported OAuth Service",
            "Unsupported OAuth service.",
            {"type": "silo-oauth-done", "ok": False, "service": _sanitize_error_text(service), "error": "unsupported_service"},
            status_code=404,
        )
    cookie_state = _verify_oauth_browser_state(request.cookies.get(OAUTH_STATE_COOKIE))
    cookie_svc = (request.cookies.get("silo_oauth_svc") or "").strip()
    if not cookie_state or cookie_state.get("service") != service or (cookie_svc and cookie_svc != service):
        return _popup_html(
            "Invalid OAuth Session",
            "Missing or invalid browser OAuth state cookie. Please restart sign-in.",
            {"type": "silo-oauth-done", "ok": False, "service": service, "error": "invalid_oauth_state"},
            status_code=403,
        )
    return _handle_broker_receive(request, service, cookie_state, payload=payload, state=state)


@app.get("/oauth/{family}/callback")
def oauth_popup_callback(request: Request, family: str, code: str = "", state: str = "", error: str = ""):
    if family not in ("google", "bing"):
        raise HTTPException(404, "Unknown OAuth family")
    if error:
        safe_err = _sanitize_error_text(error)
        return _popup_html(
            "Sign-In Cancelled",
            f"OAuth provider returned: {safe_err}",
            {"type": "silo-oauth-done", "ok": False, "family": family, "error": safe_err},
            status_code=403,
        )
    if not code or not state:
        return _popup_html(
            "Missing OAuth Parameters",
            "Missing authorization code or state parameter.",
            {"type": "silo-oauth-done", "ok": False, "family": family, "error": "missing_code_or_state"},
            status_code=400,
        )
    cookie_state = _verify_oauth_browser_state(request.cookies.get(OAUTH_STATE_COOKIE))
    if not cookie_state or cookie_state.get("family") != family:
        return _popup_html(
            "Invalid OAuth Session",
            "Missing or invalid browser OAuth state cookie. Please restart sign-in.",
            {"type": "silo-oauth-done", "ok": False, "family": family, "error": "invalid_oauth_state"},
            status_code=403,
        )
    auth_err = _check_provider_oauth_admin(request, cookie_state, str(cookie_state.get("service") or ""), family=family)
    if auth_err is not None:
        return auth_err
    store = _vault_store()
    try:
        cloud_vault.sync_cloud_credentials_to_env(store)
        st = cloud_vault._verify_state(state)
        if st.get("family") != family or st.get("service") != cookie_state.get("service"):
            return _popup_html(
                "OAuth State Mismatch",
                "OAuth state does not match the initiating browser session.",
                {"type": "silo-oauth-done", "ok": False, "family": family, "error": "oauth_state_mismatch"},
                status_code=403,
            )
        svc = st.get("service")
        auth_err = _check_provider_oauth_admin(request, cookie_state, str(svc or ""), family=family)
        if auth_err is not None:
            return auth_err
        cb = _oauth_callback_url(request, family)
        result = cloud_vault.finish_popup_oauth(store, family, code, state, cb)
    except Exception as exc:
        safe_err = _sanitize_error_text(exc)
        return _popup_html(
            "Authentication Failed",
            safe_err,
            {"type": "silo-oauth-done", "ok": False, "family": family, "error": safe_err},
            status_code=400,
        )
    finally:
        store.close()
    return _complete_popup_result(request, result, default_family=family)


@app.get("/auth/google/callback")
def auth_google_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    if error:
        safe_err = _sanitize_error_text(error)
        return HTMLResponse(
            f"<h2>Google Sign-In Cancelled</h2><p>{html.escape(safe_err)}</p><a href='/'>Back to Studio</a>",
            status_code=403,
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )
    if not code or not state:
        raise HTTPException(400, "Missing OAuth code or state.")
    try:
        user = web_auth.exchange_code(code, state, _callback_url(request))
    except PermissionError as exc:
        return HTMLResponse(f"<h2>Access Denied</h2><p>{html.escape(str(exc))}</p><a href='/'>Back to Studio</a>", status_code=403)
    except Exception as exc:
        return HTMLResponse(f"<h2>Sign-In Failed</h2><p>{html.escape(str(exc))}</p><a href='/'>Back to Studio</a>", status_code=400)
    resp = RedirectResponse("/", status_code=302)
    resp.set_cookie(
        key=web_auth.COOKIE_NAME,
        value=web_auth.make_session_cookie(user["email"], user.get("name", "")),
        max_age=web_auth.SESSION_TTL_S,
        httponly=True,
        secure=_cookie_secure(request),
        samesite="lax",
    )
    return resp


@app.get("/auth/logout")
def auth_logout():
    resp = RedirectResponse("/", status_code=302)
    resp.delete_cookie(web_auth.COOKIE_NAME)
    return resp


@app.get("/", response_class=HTMLResponse)
def studio_ui():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "studio.html")
    with open(path, encoding="utf-8") as fh:
        return HTMLResponse(fh.read(), headers={"Cache-Control": "no-store"})


@app.get("/ui/config")
def studio_ui_config(request: Request):
    user_email = _session_email(request)
    return {
        "langflow_url": (os.getenv("LANGFLOW_URL") or "").strip(),
        "langflow_version": "1.14.1",
        "default_flow_id": (os.getenv("DEFAULT_LANGFLOW_FLOW_ID") or "").strip(),
        "langfuse": langfuse_tracer.config(),
        "google_auth_enabled": True,
        "authenticated": bool(user_email),
        "user_email": user_email,
        "vertex_project": (os.getenv("VERTEX_PROJECT") or os.getenv("GCP_PROJECT") or "").strip(),
        "vertex_model": (os.getenv("GEMINI_SEARCH_MODEL") or "gemini-4-neon").strip(),
        "project": os.getenv("GCP_PROJECT") or os.getenv("GOOGLE_CLOUD_PROJECT") or "",
        "callback_urls": {
            "google": _oauth_callback_url(request, "google"),
            "bing": _oauth_callback_url(request, "bing"),
        },
        "standard": "SEO-GEO-2027",
    }


@api.get("/silo/providers")
def silo_enterprise_providers(request: Request, own_domain: Optional[str] = Query(default=None, max_length=MAX_DOMAIN_CHARS)):
    store = _vault_store()
    try:
        cloud_vault.sync_cloud_credentials_to_env(store)
        raw_status = reg.status()
        active_providers = [
            p for p in raw_status["providers"]
            if p.get("name") not in _RETIRED_NAMES
        ]
        # Add FastAPI Frontier LLM Proxy, Langflow 1.14.1, and Langfuse enterprise status
        fproxy_ok = fastapi_llm.is_configured()
        active_providers.append({
            "name": "fastapi_frontier_llm_fleet",
            "configured": fproxy_ok,
            "missing": [] if fproxy_ok else ["STATELESS_LLM_PROXY_API_KEY"],
            "notes": f"FastAPI Frontier LLM Proxy ({fastapi_llm.proxy_url()}) — Claude 5.5, GPT-6.2, Gemini 4, DeepSeek V4, Kimi K3.1, GLM 5.4",
        })
        lf_url = (os.getenv("LANGFLOW_URL") or "").strip()
        lf_flow = (os.getenv("DEFAULT_LANGFLOW_FLOW_ID") or "").strip()
        active_providers.append({
            "name": "langflow_v1_14_1",
            "configured": bool(lf_url and lf_flow),
            "missing": [] if (lf_url and lf_flow) else ["LANGFLOW_URL", "DEFAULT_LANGFLOW_FLOW_ID"],
            "notes": f"Langflow 1.14.1 ({lf_flow or 'no flow'})",
        })
        lfuse = langfuse_tracer.config()
        active_providers.append({
            "name": "langfuse_tracing",
            "configured": bool(lfuse.get("enabled")),
            "missing": [] if lfuse.get("enabled") else ["LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"],
            "notes": f"Langfuse ({lfuse.get('host') or 'cloud.langfuse.com'})",
        })

        oauth_tokens = set(cloud_vault.list_secret_names(store, "oauth_tokens"))
        g_client = cloud_vault.oauth_client_for(store, "google")
        b_client = cloud_vault.oauth_client_for(store, "bing")
        bing_key_ok = bool((os.getenv("BING_WEBMASTER_API_KEY") or "").strip())
        gads_env_ok = bool((os.getenv("GOOGLE_ADS_DEVELOPER_TOKEN") or "").strip()) and bool(
            (os.getenv("GOOGLE_ADS_CUSTOMER_ID") or "").strip()
        )
        oauth_services = {}
        for svc, spec in cloud_vault.POPUP_SERVICES.items():
            has_oauth = svc in oauth_tokens
            if svc == "webui_admin":
                connected, auth_mode = bool(_session_email(request)), "session"
            elif svc == "bing":
                connected = has_oauth or bing_key_ok
                auth_mode = "oauth" if has_oauth else ("api_key" if bing_key_ok else "none")
            elif svc == "google_ads":
                connected = has_oauth and gads_env_ok
                auth_mode = "oauth" if connected else "none"
            else:
                connected, auth_mode = has_oauth, ("oauth" if has_oauth else "none")
            hint = ""
            if not connected:
                if svc == "webui_admin":
                    if not g_client:
                        hint = "OAuth client not configured yet: save Google Client ID & Secret in Connections (or set GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET)."
                    else:
                        hint = "Click Authenticate via Popup and sign in with Google to establish the Studio admin session."
                elif svc == "bing":
                    if not b_client:
                        hint = "OAuth client not configured yet: save Microsoft / Bing Client ID & Secret in Connections (or set BING_CLIENT_ID / BING_CLIENT_SECRET), or save a BING_WEBMASTER_API_KEY in the vault."
                    else:
                        hint = "Click Authenticate via Popup to sign in to Bing Webmaster Tools, or save a BING_WEBMASTER_API_KEY in the vault."
                elif svc == "google_ads":
                    if not g_client:
                        hint = "OAuth client not configured yet: save Google Client ID & Secret in Connections (or set GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET)."
                    elif not gads_env_ok:
                        hint = "Save GOOGLE_ADS_DEVELOPER_TOKEN and GOOGLE_ADS_CUSTOMER_ID in the vault, then click Authenticate via Popup."
                    else:
                        hint = "Click Authenticate via Popup to authorize Google Ads."
                else:
                    if not g_client:
                        hint = "OAuth client not configured yet: save Google Client ID & Secret in Connections (or set GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET)."
                    else:
                        hint = "Click Authenticate via Popup to sign in with Google."
            oauth_services[svc] = {
                "title": spec["title"],
                "family": spec["family"],
                "connected": connected,
                "auth_mode": auth_mode,
                "oauth_connected": has_oauth,
                "hint": hint,
            }
        dom = checked_domain(own_domain) if (own_domain and own_domain.strip()) else ""
        return {
            "providers": active_providers,
            "engine_coverage": raw_status["engine_coverage"],
            "vertex_ai": {
                "keyless_iam": True,
                "vertex_project": (os.getenv("VERTEX_PROJECT") or os.getenv("GCP_PROJECT") or "").strip(),
                "vertex_location": (os.getenv("VERTEX_LOCATION") or "global").strip(),
                "model": (os.getenv("GEMINI_SEARCH_MODEL") or "gemini-4-neon").strip(),
                "configured": reg.gemini.is_configured(),
            },
            "oauth_clients": {
                "google": {"configured": bool(g_client), "source": g_client["source"] if g_client else None},
                "bing": {"configured": bool(b_client), "source": b_client["source"] if b_client else None},
            },
            "oauth_services": oauth_services,
            "callback_urls": {
                "google": _oauth_callback_url(request, "google"),
                "bing": _oauth_callback_url(request, "bing"),
            },
            "vault_saved_keys": cloud_vault.list_secret_names(store, "keys"),
            "allowed_key_names": sorted(cloud_vault.ALLOWED_KEY_NAMES),
            "budgets_today": store.list_budgets_today(dom),
            "default_budget_caps": silo_mapper.DEFAULT_BUDGET_CAPS,
        }
    finally:
        store.close()


@api.post("/silo/providers/keys")
def silo_save_provider_keys(req: ProviderKeysRequest):
    store = _vault_store()
    try:
        saved = cloud_vault.save_api_keys(store, req.keys)
        return {
            "saved": saved,
            "vault_saved_keys": cloud_vault.list_secret_names(store, "keys"),
        }
    finally:
        store.close()


@api.post("/silo/providers/oauth-client")
def silo_save_oauth_client(req: OAuthClientRequest):
    client_id = (req.client_id or "").strip()
    client_secret = (req.client_secret or "").strip()
    if len(client_id) < 3 or len(client_secret) < 3:
        raise HTTPException(422, "client_id and client_secret are required (min 3 chars)")
    store = _vault_store()
    try:
        cloud_vault.save_oauth_client(store, req.family, client_id, client_secret)
        return {"family": req.family, "configured": True, "source": "cloud_sql"}
    finally:
        store.close()


@api.post("/silo/providers/oauth-popup")
def silo_start_oauth_popup(req: OAuthPopupRequest, request: Request, response: Response):
    service = (req.service or "").strip().lower()
    if not service or service not in cloud_vault.POPUP_SERVICES:
        raise HTTPException(422, f"Unsupported popup OAuth service: {req.service}")
    family = cloud_vault.POPUP_SERVICES[service]["family"]
    cb = _oauth_callback_url(request, family)
    store = _vault_store()
    try:
        url = cloud_vault.start_popup_oauth(store, service, cb, public_base_url=_public_base_url(request))
        actor = _authenticated_actor(request) or ""
        _set_oauth_cookies(response, request, service, family, authed=bool(actor), admin_actor=actor)
        return {"service": service, "family": family, "url": url, "callback_url": cb}
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(422, _sanitize_error_text(str(exc)))
    except Exception as exc:
        raise HTTPException(400, _sanitize_error_text(str(exc)))
    finally:
        store.close()


@api.get("/silo/models")
def silo_list_frontier_models(refresh: bool = False):
    _sync_vault_if_present()
    return fastapi_llm.list_frontier_models(force_refresh=refresh)


@api.post("/silo/providers/test")
def silo_test_providers(req: ProviderTestRequest):
    _sync_vault_if_present()
    if req.only is not None:
        selected = []
        for raw in req.only:
            name = raw.strip().lower()
            if name and name not in _RETIRED_ATTRS:
                selected.append(name)
    else:
        selected = [n for n in selfcheck.CHECK_NAMES if n not in _RETIRED_ATTRS]
    try:
        return selfcheck.run_checks(reg, only=selected, include_paid=req.include_paid)
    except ValueError as exc:
        raise HTTPException(422, _sanitize_error_text(str(exc)))


@api.post("/silo/budgets")
def silo_set_budget(req: BudgetCapRequest):
    raw_domain = (req.site_domain or "").strip()
    dom = checked_domain(raw_domain) if raw_domain else ""
    provider = req.provider.strip().lower()
    if len(provider) < 2:
        raise HTTPException(422, "provider is required")
    store = store_for(dom) if dom else _vault_store()
    try:
        return store.set_daily_budget_cap(provider, req.daily_cap, site_domain=dom)
    finally:
        store.close()


@api.post("/silo/map")
def create_silo_map(req: SiloMapRequest):
    _sync_vault_if_present()
    raw_domain = (req.own_domain or "").strip()
    dom = checked_domain(raw_domain) if raw_domain else ""
    country = _norm_country(req.country)
    language = _norm_lang(req.language)
    store = store_for(dom) if dom else _vault_store()
    try:
        silo_map = silo_mapper.build_silo_map(
            services=req.services,
            own_domain=dom,
            brand_name=req.brand_name,
            country=country,
            language=language,
            audience=req.audience,
            live_research=req.live_research,
            store=store,
            reg=reg,
        )
        silo_map["db_id"] = store.save_silo_map(dom, req.brand_name, country, silo_map)
        _record_run_safe(
            store,
            "silo_map",
            {
                "db_id": silo_map["db_id"],
                "services_count": len(req.services or []),
                "country": country,
                "live_research": bool(req.live_research),
            },
            site_domain=dom or None,
        )
        trace_id = langfuse_tracer.record_trace(
            name="search-silo.silo_map",
            input_data={"services": req.services, "own_domain": dom, "country": country, "live": req.live_research},
            output_data={"db_id": silo_map["db_id"], "summary": silo_map["summary"]},
            metadata={"project": os.getenv("GCP_PROJECT") or os.getenv("GOOGLE_CLOUD_PROJECT") or ""},
        )
        if trace_id:
            silo_map["langfuse_trace_id"] = trace_id
        return silo_map
    finally:
        store.close()


@api.get("/silo/site/{own_domain}/content-pack")
def site_content_pack(own_domain: str, country: Optional[str] = Query(None, max_length=8)):
    """Complete site-scoped research pack from DB (silo map + all keyword briefs + 2027 GEO packets)
    ready for the SEO content creation pipeline or Langflow to beat every competitor."""
    dom = checked_domain(own_domain)
    store = store_for(dom)
    try:
        country = (country or "").strip().lower() or None
        pack = {
            "site_domain": dom,
            "silo_map": store.latest_silo_map(dom),
            "content_briefs": store.list_content_briefs(dom, country=country),
            "generated_pages": store.list_generated_pages(dom),
            "leaderboard": _as_list(competitors.leaderboard(store, dom, top_n=1000, country=country)),
            "ai_citation_report": ai_visibility.citation_report(store, dom),
        }
        pack["developments"] = build_site_developments(dom, pack)
        langfuse_tracer.record_trace(
            name="search-silo.content_pack",
            input_data={"site_domain": dom, "country": country},
            output_data={
                "briefs": len(_as_list(pack.get("content_briefs"))),
                "generated_pages": len(_as_list(pack.get("generated_pages"))),
                "has_silo_map": bool(pack.get("silo_map")),
                "has_developments": pack["developments"] is not None,
            },
        )
        return pack
    finally:
        store.close()


@api.get("/silo/site/{own_domain}/developments")
def site_developments(own_domain: str, country: Optional[str] = Query(None, max_length=8)):
    """Curated read-only developments/research summary for completed sites
    (currently Costs & Contracts)."""
    dom = checked_domain(own_domain)
    store = store_for(dom)
    try:
        country = (country or "").strip().lower() or None
        pack = {
            "site_domain": dom,
            "silo_map": store.latest_silo_map(dom),
            "content_briefs": store.list_content_briefs(dom, country=country),
            "generated_pages": store.list_generated_pages(dom),
            "leaderboard": _as_list(competitors.leaderboard(store, dom, top_n=1000, country=country)),
            "ai_citation_report": ai_visibility.citation_report(store, dom),
        }
        dev = build_site_developments(dom, pack)
        return {
            "site_domain": dom,
            "available": dev is not None,
            "developments": dev,
        }
    finally:
        store.close()


@api.get("/silo/site/{own_domain}/handoff-map")
def site_handoff_map(own_domain: str, country: Optional[str] = Query(None, max_length=8)):
    """Read-only HANDOFF.md summary map for all stored briefs of a site."""
    dom = checked_domain(own_domain)
    store = store_for(dom)
    try:
        norm_country = (country or "").strip().lower() or None
        return handoff_export.get_handoff_map(store, dom, country=norm_country)
    finally:
        store.close()


@api.get("/silo/site/{own_domain}/handoff-pages/{page_id}")
def site_handoff_page(
    own_domain: str,
    page_id: str,
    country: Optional[str] = Query(None, max_length=8),
):
    """Read-only HANDOFF.md page case payload for one planned page."""
    dom = checked_domain(own_domain)
    clean_page_id = (page_id or "").strip()
    if not clean_page_id or len(clean_page_id) > 120:
        raise HTTPException(404, f"Handoff page not found: {page_id}")
    store = store_for(dom)
    try:
        norm_country = (country or "").strip().lower() or None
        page = handoff_export.get_handoff_page(store, dom, clean_page_id, country=norm_country)
        if page is None:
            raise HTTPException(404, f"Handoff page not found: {clean_page_id}")
        return page
    finally:
        store.close()


@api.get("/silo/site/{own_domain}/handoff-bundle.zip")
def site_handoff_bundle_zip(own_domain: str, country: Optional[str] = Query(None, max_length=8)):
    """Read-only ZIP archive containing content_map.json and every page-<id>.json."""
    dom = checked_domain(own_domain)
    store = store_for(dom)
    try:
        norm_country = (country or "").strip().lower() or None
        zip_bytes, meta = handoff_export.build_handoff_zip_bytes(store, dom, country=norm_country)
        return Response(
            content=zip_bytes,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="handoff-{dom}.zip"',
                "Cache-Control": "no-store",
                "X-Handoff-Total-Pages": str(meta["total_pages"]),
                "X-Handoff-Problems-Count": str(meta["handoff_problems_count"]),
            },
        )
    finally:
        store.close()


@api.get("/silo/site/{own_domain}/pages")
def list_site_generated_pages(own_domain: str):
    dom = checked_domain(own_domain)
    store = store_for(dom)
    try:
        return {"site_domain": dom, "pages": store.list_generated_pages(dom)}
    finally:
        store.close()


@api.get("/silo/runs")
def list_recorded_runs(
    own_domain: Optional[str] = Query(default=None, max_length=MAX_DOMAIN_CHARS),
    limit: int = Query(50, ge=1, le=500),
):
    """List every recorded search, audit, and pipeline run stored in DB (job_runs)."""
    dom = checked_domain(own_domain) if (own_domain or "").strip() else ""
    store = store_for(dom) if dom else _vault_store()
    try:
        runs = store.list_runs(dom or None, limit=limit) if hasattr(store, "list_runs") else []
        return {"site_domain": dom or None, "count": len(runs), "runs": runs}
    finally:
        store.close()


def _run_model_fallback(
    model: str,
    prompt: str,
    system: str = "",
    flow_fallback_reason: str | None = None,
) -> tuple[str, str, dict[str, Any]]:
    """Direct model fallback when Langflow is unavailable: FastAPI proxy for non-Gemini, Vertex for Gemini."""
    if not model.startswith("gemini-4-") and fastapi_llm.is_configured():
        try:
            res = fastapi_llm.chat_completion(model, prompt, system=system)
            return f"fastapi_llm:{model}", res.get("answer", ""), res
        except Exception as exc:
            if flow_fallback_reason:
                status = exc.status if isinstance(exc, ProviderError) else None
                raise ProviderError(
                    "fastapi_llm_proxy",
                    status,
                    http.redact(f"Langflow failed ({flow_fallback_reason}); fallback {model} failed: {exc}"),
                ) from None
            if isinstance(exc, (NotConfigured, ProviderError, ValueError)):
                raise
            raise ProviderError("fastapi_llm_proxy", None, http.redact(str(exc))) from None
    if reg.gemini.is_configured():
        try:
            res = reg.gemini.ask(prompt, model=model if model.startswith("gemini-4-") else None)
            return "vertex_ai_gemini", res.get("answer", ""), res
        except Exception as exc:
            if flow_fallback_reason:
                status = exc.status if isinstance(exc, ProviderError) else None
                raise ProviderError(
                    "gemini_grounded",
                    status,
                    http.redact(f"Langflow failed ({flow_fallback_reason}); fallback {model} failed: {exc}"),
                ) from None
            if isinstance(exc, (NotConfigured, ProviderError, ValueError)):
                raise
            raise ProviderError("gemini_grounded", None, http.redact(str(exc))) from None
    if flow_fallback_reason:
        raise ProviderError(
            "langflow",
            None,
            http.redact(f"Langflow failed: {flow_fallback_reason}; no fallback model provider is configured."),
        )
    raise NotConfigured(
        "silo_llm",
        ["DEFAULT_LANGFLOW_FLOW_ID", "STATELESS_LLM_PROXY_API_KEY", "VERTEX_PROJECT or GEMINI_API_KEY"],
    )


@api.post("/silo/generate-page")
def generate_silo_page(req: GeneratePageRequest):
    """End-to-end 2027 competitor-beating SEO/GEO page generator via Langflow 1.14.1 + Keyless Vertex AI,
    persisting Markdown + clean 2027 JSON-LD into site_generated_pages."""
    _sync_vault_if_present()
    dom = checked_domain(req.own_domain)
    country = _norm_country(req.country)
    keyword = _clean_kw(req.keyword)
    slug = (req.slug or "").strip()
    title = (req.title or "").strip()
    service = (req.service or "").strip()
    if not keyword:
        raise HTTPException(422, "keyword is required")
    if not slug:
        raise HTTPException(422, "slug is required")
    if not title:
        raise HTTPException(422, "title is required")
    approval = prompt_approval.evaluate_generation_approval()
    if approval.get("blocked"):
        raise HTTPException(
            status_code=409,
            detail=f"Prompt approval required: {approval.get('summary') or 'unapproved prompts'}",
        )
    flow_id = (req.flow_id or os.getenv("DEFAULT_LANGFLOW_FLOW_ID") or "").strip() or None
    store = store_for(dom)
    try:
        raw_map = store.latest_silo_map(dom)
        latest_map = raw_map if isinstance(raw_map, dict) else {}
        raw_briefs = store.list_content_briefs(dom, country=country)
        briefs = raw_briefs if isinstance(raw_briefs, list) else []
        matched_brief = next(
            (b for b in briefs if isinstance(b, dict) and _clean_kw(str(b.get("keyword") or "")) == keyword),
            None,
        )
        geo_packet = (
            matched_brief.get("geo_2027")
            if matched_brief and matched_brief.get("geo_2027") is not None
            else geo_2027.geo_2027_brief(store, keyword, dom, country=country, top_n=10)
        )
        jsonld: dict[str, Any] = {}
        internal_links: list[str] = []
        raw_silos = latest_map.get("silos")
        silos = raw_silos if isinstance(raw_silos, list) else []
        for s in silos:
            if not isinstance(s, dict):
                continue
            svc = str(s.get("service") or "").strip().lower()
            if not service or svc == service.lower():
                tpl = s.get("jsonld_templates")
                jsonld = tpl if isinstance(tpl, dict) else {}
                raw_st = s.get("subtopics")
                subtopics = raw_st if isinstance(raw_st, list) else []
                internal_links = [
                    str(st.get("slug")) for st in subtopics if isinstance(st, dict) and st.get("slug")
                ]
                pillar = s.get("pillar")
                if isinstance(pillar, dict) and pillar.get("slug"):
                    internal_links.insert(0, str(pillar["slug"]))
                break

        prompt = (
            f"Write a complete, publication-ready 2027 SEO/GEO competitor-beating web page in Markdown.\n"
            f"- Site domain: {dom}\n"
            f"- Target URL slug: {slug}\n"
            f"- Page H1 Title: {title}\n"
            f"- Primary keyword: {keyword}\n"
            f"- Country / market: {country.upper()}\n"
            f"- Internal silo slugs to link naturally: {internal_links[:8]}\n"
            f"- 2027 GEO & Competitor Brief JSON: {json.dumps(geo_packet, default=str, allow_nan=False)[:3500]}\n\n"
            f"Mandatory 2027 SEO/GEO standards:\n"
            f"1. Start immediately under H1 with a 40-60 word BLUF (Bottom-Line-Up-Front) direct answer block.\n"
            f"2. Structure every H2/H3 section as a self-contained 120-280 word RAG-extractable passage.\n"
            f"3. Include at least one concrete comparison/fee/timeline Markdown table delivering net-new information gain over top SERP competitors.\n"
            f"4. Answer the AI Mode query fan-out sub-questions directly under clear H2/H3 headings.\n"
            f"5. Naturally weave internal markdown links to the sibling silo URLs listed above."
        )

        chosen_model = (req.model or "").strip() or "gemini-4-carbon"
        backend = "langflow"
        markdown_body = ""
        fallback_reason: str | None = None
        if flow_id:
            try:
                raw = silo_mapper.trigger_langflow(flow_id, prompt, model=chosen_model)
                try:
                    markdown_body = raw["outputs"][0]["outputs"][0]["results"]["message"]["text"]
                except Exception:
                    markdown_body = str(raw)
            except Exception as exc:
                fallback_reason = http.redact(str(exc) or type(exc).__name__)[:300]
        if fallback_reason or not flow_id:
            backend, markdown_body, _ = _run_model_fallback(
                chosen_model, prompt, flow_fallback_reason=fallback_reason
            )

        if not jsonld:
            jsonld = {
                "@context": "https://schema.org",
                "@type": "Article",
                "headline": title,
                "mainEntityOfPage": f"https://{dom}{slug if slug.startswith('/') else '/' + slug}",
                "author": {"@type": "Organization", "name": dom, "url": f"https://{dom}"},
            }

        trace_id = langfuse_tracer.record_trace(
            name="search-silo.generate_page",
            input_data={"site_domain": dom, "slug": slug, "keyword": keyword, "flow_id": flow_id, "model": chosen_model},
            output_data={"chars": len(markdown_body), "backend": backend},
            metadata={
                "langflow_version": "1.14.1",
                "model": chosen_model,
                "standard": "SEO-GEO-2027",
                "prompt_approval": {
                    "mode": approval.get("mode"),
                    "status": approval.get("status"),
                    "approved": approval.get("approved"),
                    "source": approval.get("source"),
                },
            },
        )
        page_id = store.save_generated_page(
            site_domain=dom,
            slug_val=slug,
            keyword=keyword,
            title=title,
            markdown_body=markdown_body,
            jsonld=jsonld,
            flow_id=flow_id,
            trace_id=trace_id,
        )
        _record_run_safe(
            store,
            "generate_page",
            {"page_id": page_id, "slug": slug, "keyword": keyword, "backend": backend, "model": chosen_model},
            site_domain=dom,
        )
        response = {
            "id": page_id,
            "site_domain": dom,
            "slug": slug,
            "keyword": keyword,
            "title": title,
            "model": chosen_model,
            "backend": backend,
            "flow_id": flow_id,
            "langfuse_trace_id": trace_id,
            "prompt_approval": approval,
            "markdown_body": markdown_body,
            "jsonld": jsonld,
        }
        if fallback_reason:
            response["fallback_reason"] = fallback_reason
        return response
    finally:
        store.close()


def _ensure_finite_json_value(value: Any, path: str = "silo_context") -> None:
    """Recursively reject non-finite float values (NaN/Infinity) in free-form JSON dicts."""
    if isinstance(value, float) and not math.isfinite(value):
        raise HTTPException(422, f"{path} must not contain non-finite float values (NaN/Infinity)")
    if isinstance(value, dict):
        for k, v in value.items():
            _ensure_finite_json_value(v, f"{path}.{k}")
    elif isinstance(value, (list, tuple)):
        for idx, item in enumerate(value):
            _ensure_finite_json_value(item, f"{path}[{idx}]")


@api.post("/silo/chat")
def silo_chat(req: SiloChatRequest):
    if req.silo_context is not None:
        _ensure_finite_json_value(req.silo_context)
    _sync_vault_if_present()
    flow_id = (req.flow_id or os.getenv("DEFAULT_LANGFLOW_FLOW_ID") or "").strip() or None
    chosen_model = (req.model or "").strip() or "gemini-4-carbon"
    context = dict(req.silo_context or {})
    raw_dom = req.own_domain.strip() if isinstance(req.own_domain, str) else ""
    if raw_dom:
        dom = checked_domain(raw_dom)
        store = store_for(dom)
        try:
            raw_map = store.latest_silo_map(dom)
            latest_map = raw_map if isinstance(raw_map, dict) else None
            raw_briefs = store.list_content_briefs(dom)
            briefs = raw_briefs if isinstance(raw_briefs, list) else []
            context["site_domain"] = dom
            if latest_map:
                context["silo_summary"] = latest_map.get("summary")
                raw_silos = latest_map.get("silos")
                silos = raw_silos if isinstance(raw_silos, list) else []
                context["services"] = [s.get("service") for s in silos if isinstance(s, dict)]
            context["persisted_brief_keywords"] = [
                b.get("keyword") for b in briefs[:15] if isinstance(b, dict) and b.get("keyword")
            ]
        finally:
            store.close()

    flow_fallback_reason: str | None = None
    if flow_id:
        prompt = req.message
        if context:
            prompt = f"Silo DB context: {context}\n\nUser request: {req.message}"
        try:
            raw = silo_mapper.trigger_langflow(flow_id, prompt, model=chosen_model)
        except Exception as exc:
            flow_fallback_reason = http.redact(str(exc) or type(exc).__name__)[:300]
        else:
            # Extract chat message from standard Langflow v1.14 response envelope
            reply = ""
            try:
                reply = raw["outputs"][0]["outputs"][0]["results"]["message"]["text"]
            except Exception:
                reply = str(raw)[:2000]
            trace_id = langfuse_tracer.record_trace(
                name="search-silo.langflow_chat",
                input_data={"flow_id": flow_id, "model": chosen_model, "message": req.message, "context_keys": sorted(context)},
                output_data={"reply_preview": reply[:500]},
                metadata={"langflow_version": "1.14.1", "model": chosen_model},
            )
            _cs = store_for(context["site_domain"]) if context.get("site_domain") else _vault_store()
            try:
                _record_run_safe(_cs, "silo_chat", {"backend": "langflow", "model": chosen_model, "message_preview": req.message[:200]}, site_domain=context.get("site_domain") or None)
            finally:
                _cs.close()
            return {"backend": "langflow", "flow_id": flow_id, "model": chosen_model, "reply": reply, "langfuse_trace_id": trace_id, "raw": raw}

    if not chosen_model.startswith("gemini-4-") and fastapi_llm.is_configured():
        ctx = f"Active silo context: {context}\n\n" if context else ""
        try:
            res = fastapi_llm.chat_completion(
                chosen_model,
                f"{ctx}{req.message}",
                system="You are a 2027 SEO/GEO Silo Architect. Answer concretely with topics, subtopics, keywords, competitiveness notes, and 2027 schema guidance.",
            )
        except Exception as exc:
            if flow_fallback_reason:
                status = exc.status if isinstance(exc, ProviderError) else None
                raise ProviderError(
                    "fastapi_llm_proxy",
                    status,
                    http.redact(f"Langflow failed ({flow_fallback_reason}); fallback {chosen_model} failed: {exc}"),
                ) from None
            if isinstance(exc, (NotConfigured, ProviderError, ValueError)):
                raise
            raise ProviderError("fastapi_llm_proxy", None, http.redact(str(exc))) from None
        reply = res.get("answer", "")
        trace_id = langfuse_tracer.record_trace(
            name="search-silo.fastapi_chat",
            input_data={"model": chosen_model, "message": req.message},
            output_data={"reply_preview": reply[:500]},
        )
        out = {"backend": "fastapi_llm_proxy", "model": chosen_model, "reply": reply, "citations": res.get("citations", []), "langfuse_trace_id": trace_id}
        if flow_fallback_reason:
            out["fallback_reason"] = flow_fallback_reason
        return out

    if not reg.gemini.is_configured():
        if flow_fallback_reason:
            raise ProviderError(
                "langflow",
                None,
                http.redact(f"Langflow failed: {flow_fallback_reason}; no fallback model provider is configured."),
            )
        raise NotConfigured(
            "silo_chat",
            ["DEFAULT_LANGFLOW_FLOW_ID", "STATELESS_LLM_PROXY_API_KEY", "VERTEX_PROJECT or GEMINI_API_KEY"],
        )
    ctx = f"Active silo context: {context}\n\n" if context else ""
    try:
        res = reg.gemini.ask(
            f"{ctx}You are a 2027 SEO/GEO Silo Architect. Answer concretely with topics, subtopics, "
            f"keywords, competitiveness notes, and 2027 schema guidance.\n\nUser: {req.message}",
            model=chosen_model if chosen_model.startswith("gemini-4-") else None,
        )
    except Exception as exc:
        if flow_fallback_reason:
            status = exc.status if isinstance(exc, ProviderError) else None
            raise ProviderError(
                "gemini_grounded",
                status,
                http.redact(f"Langflow failed ({flow_fallback_reason}); fallback gemini failed: {exc}"),
            ) from None
        if isinstance(exc, (NotConfigured, ProviderError, ValueError)):
            raise
        raise ProviderError("gemini_grounded", None, http.redact(str(exc))) from None
    reply = res.get("answer", "")
    trace_id = langfuse_tracer.record_trace(
        name="search-silo.gemini_chat",
        input_data={"message": req.message},
        output_data={"reply_preview": reply[:500], "citations": len(res.get("citations", []))},
    )
    out = {
        "backend": "gemini_grounded",
        "reply": reply,
        "citations": res.get("citations", []),
        "langfuse_trace_id": trace_id,
    }
    if flow_fallback_reason:
        out["fallback_reason"] = flow_fallback_reason
    return out


app.include_router(api)
