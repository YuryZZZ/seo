"""Optional HTTP API. Needs `pip install fastapi uvicorn`.
Run: uvicorn search_silo.api:app --port 8090

Every route except /health needs `Authorization: Bearer $SEARCH_SILO_API_TOKEN`.
Every route that reads or writes site data takes the site's own domain (`own_domain`) and opens
that site's database file (see jobs.db_path_for), so two sites never share one database.
Routes mirror the CLI commands in cli.py and call the same functions with the same arguments."""
from __future__ import annotations

import hmac
import os
import re
from datetime import date, timedelta
from typing import Annotated, Any, Optional

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from . import ai_visibility, competitors, export_brief, geo_2027, jobs, langfuse_tracer, report_html, silo_mapper, site_audit, trends, web_auth
from .errors import NotConfigured, ProviderError, NotSupported
from .page_audit import audit_url, domain_of
from .registry import ENGINES, Registry
from .store import Store

app = FastAPI(title="search-silo", version="0.1.0")
reg = Registry()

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


def _iap_email(request: Request) -> str | None:
    raw = (request.headers.get("x-goog-authenticated-user-email") or "").strip()
    if raw.lower().startswith("accounts.google.com:"):
        return raw.split(":", 1)[1].strip().lower() or None
    return None


def require_token(
    request: Request,
    authorization: Optional[str] = Header(default=None),
    x_silo_token: Optional[str] = Header(default=None, alias="X-Silo-Token"),
) -> None:
    """Every API route except /health requires EITHER:
    1. Cloud Run native IAP verified Gmail header (`X-Goog-Authenticated-User-Email`), OR
    2. A verified Google (Gmail) sign-in session cookie (`silo_session`), OR
    3. `X-Silo-Token: $SEARCH_SILO_API_TOKEN` / `Authorization: Bearer $SEARCH_SILO_API_TOKEN`."""
    if _iap_email(request):
        return
    if web_auth.is_enabled():
        sess = web_auth.read_session(request.cookies.get(web_auth.COOKIE_NAME))
        if sess is not None:
            return
    expected = (os.getenv("SEARCH_SILO_API_TOKEN") or "").strip()
    if not expected:
        raise HTTPException(503, "SEARCH_SILO_API_TOKEN is not set; the API is disabled")
    supplied = (x_silo_token or "").strip()
    if not supplied:
        auth_val = authorization or ""
        supplied = auth_val[7:].strip() if auth_val.lower().startswith("bearer ") else ""
    if not hmac.compare_digest(supplied.encode(), expected.encode()):
        raise HTTPException(401, "Sign in with Google or pass a valid X-Silo-Token")


api = APIRouter(dependencies=[Depends(require_token)])


# ---------------------------------------------------------------- per-site storage

def checked_domain(own_domain: Optional[str]) -> str:
    """A plain host name only: letters, digits, dots, hyphens; no '..', no leading dot or hyphen,
    at most 253 characters. Returns the normalised domain. Anything else is a 422."""
    value = own_domain if isinstance(own_domain, str) else ""
    if (not value or len(value) > MAX_DOMAIN_CHARS or ".." in value or value[0] in ".-"
            or not _HOST_RE.fullmatch(value)):
        raise HTTPException(422, "own_domain must be a plain host name such as example.com")
    return domain_of(value)


def store_for(own_domain: str) -> Store:
    """The database file that belongs to one site. Callers close it in a finally block."""
    domain = checked_domain(own_domain)
    return Store(jobs.db_path_for(os.getenv("SEARCH_SILO_DB"), domain))


def _require_own_domain(own_domain: Optional[str]) -> str:
    if not own_domain:
        raise HTTPException(422, "own_domain is required when save is true")
    return own_domain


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


@api.get("/serp")
def serp(q: str = Query(..., min_length=1, max_length=MAX_ITEM_CHARS),
         engines: str = Query("google,bing,duckduckgo,brave", max_length=200),
         country: str = Query("gb", max_length=8),
         save: bool = False,
         own_domain: Optional[str] = Query(None, max_length=MAX_DOMAIN_CHARS)):
    names = [e for e in engines.split(",") if e]
    if len(names) > MAX_ENGINES:
        raise HTTPException(422, f"at most {MAX_ENGINES} engines")
    store = store_for(_require_own_domain(own_domain)) if save else None   # validated before any spend
    try:
        resps = reg.serp_multi(q, names, country=country)
        if store is not None:
            for r in resps:
                store.save_serp(r, country)
        return [r.to_dict() for r in resps]
    finally:
        if store is not None:
            store.close()


@api.get("/audit")
def audit(url: str = Query(..., max_length=2048)):
    return audit_url(url)


@api.post("/research")
def research(req: ResearchRequest):
    store = store_for(req.own_domain)
    try:
        engines = [e for e in req.engines if e in ENGINES]          # the CLI drops unknown engines
        return competitors.research(store, reg, req.keywords, req.own_domain, engines, req.country,
                                    top_n=req.top_n, audit=req.audit, page_speed=req.page_speed)
    finally:
        store.close()


@api.get("/report")
def report(own_domain: str = Query(..., max_length=MAX_DOMAIN_CHARS),
           top_n: int = Query(10, ge=1, le=MAX_TOP)):
    store = store_for(own_domain)
    try:
        return competitors.full_report(store, own_domain, top_n)
    finally:
        store.close()


@api.get("/report.html", response_class=HTMLResponse)
def report_html_page(own_domain: str = Query(..., max_length=MAX_DOMAIN_CHARS),
                     top_n: int = Query(10, ge=1, le=MAX_TOP)):
    store = store_for(own_domain)
    try:
        return HTMLResponse(report_html.build_report(store, own_domain, top_n))
    finally:
        store.close()


@api.get("/trends")
def trends_route(own_domain: str = Query(..., max_length=MAX_DOMAIN_CHARS),
                 top_n: int = Query(10, ge=1, le=MAX_TOP)):
    store = store_for(own_domain)
    try:
        return trends.full_trends(store, own_domain, top_n)
    finally:
        store.close()


@api.get("/brief")
def brief(own_domain: str = Query(..., max_length=MAX_DOMAIN_CHARS),
          keyword: str = Query(..., min_length=1, max_length=MAX_ITEM_CHARS),
          top_n: int = Query(10, ge=1, le=MAX_TOP)):
    store = store_for(own_domain)
    try:
        return export_brief.keyword_brief(store, keyword, own_domain, top_n)
    finally:
        store.close()


@api.post("/briefs")
def briefs(req: BriefsRequest):
    store = store_for(req.own_domain)
    try:
        out_dir = os.path.join(os.getenv("SEARCH_SILO_BRIEFS_DIR") or "briefs", domain_of(req.own_domain))
        return export_brief.export_briefs(store, req.own_domain, out_dir, req.top_n)
    finally:
        store.close()


@api.get("/site-audit")
def site_audit_route(site: str = Query(..., min_length=1, max_length=MAX_SITE_CHARS),
                     limit: int = Query(200, ge=1, le=MAX_LIMIT),
                     save: bool = False,
                     own_domain: Optional[str] = Query(None, max_length=MAX_DOMAIN_CHARS)):
    store = store_for(_require_own_domain(own_domain)) if save else None
    try:
        res = site_audit.audit_site(site, limit=limit, store=store)
        res.pop("results", None)            # the per-page list is large; the CLI drops it too
        return res
    finally:
        if store is not None:
            store.close()


@api.post("/import/gsc")
def import_gsc(req: GscImportRequest):
    store = store_for(req.own_domain)
    try:
        end = date.today() - timedelta(days=2)
        start = end - timedelta(days=req.days)
        rows = reg.gsc.search_analytics(req.site, start.isoformat(), end.isoformat())
        out: dict[str, Any] = {"gsc": store.save_owned(req.site, "gsc", rows, start.isoformat(), end.isoformat())}
        store.add_keywords([x.keys.get("query", "") for x in rows], req.country, "gsc")
        if req.include_ai:
            ai = reg.gsc.search_analytics(req.site, start.isoformat(), end.isoformat(), generative_ai=True)
            out["gsc_generative_ai"] = store.save_owned(req.site, "gsc_ai", ai, start.isoformat(), end.isoformat())
        return out
    finally:
        store.close()


@api.post("/import/bing")
def import_bing(req: BingImportRequest):
    store = store_for(req.own_domain)
    try:
        return {"bing_queries": store.save_owned(req.site, "bing", reg.bing.query_stats(req.site)),
                "bing_pages": store.save_owned(req.site, "bing_pages", reg.bing.page_stats(req.site))}
    finally:
        store.close()


@api.post("/volumes")
def volumes(req: VolumesRequest):
    store = store_for(req.own_domain)
    try:
        kws = list(dict.fromkeys(req.keywords)) if req.keywords else None
        return competitors.fetch_volumes(store, reg, kws, req.country, req.language)
    finally:
        store.close()


@api.post("/serp-features")
def serp_features(req: SerpFeaturesRequest):
    store = store_for(req.own_domain)
    try:
        kws = list(dict.fromkeys(req.keywords)) if req.keywords else store.all_keywords(req.country)
        return competitors.fetch_serp_features(store, reg, kws, req.own_domain, req.country)
    finally:
        store.close()


@api.post("/backlinks")
def backlinks(req: BacklinksRequest):
    store = store_for(req.own_domain)
    try:
        return competitors.fetch_backlinks(store, reg, req.own_domain, req.top)
    finally:
        store.close()


@api.get("/ai/access")
def ai_access(site: str):
    return ai_visibility.ai_crawler_access(site)


@api.get("/ai/ready")
def ai_ready(url: str):
    return ai_visibility.ai_readiness(url)


@api.post("/ai/citations")
def ai_citations(req: CitationRequest):
    store = store_for(req.own_domain)
    try:
        return ai_visibility.citation_check(store, reg, req.queries, req.own_domain)
    finally:
        store.close()


@api.get("/ai/report")
def ai_report(own_domain: str = Query(..., max_length=MAX_DOMAIN_CHARS)):
    store = store_for(own_domain)
    try:
        return ai_visibility.citation_report(store, own_domain)
    finally:
        store.close()


@api.get("/geo/2027")
def geo_2027_endpoint(
    own_domain: str = Query(..., max_length=MAX_DOMAIN_CHARS),
    keyword: str = Query(..., max_length=MAX_ITEM_CHARS),
    country: str = Query("gb", max_length=8),
    top_n: int = Query(10, ge=1, le=MAX_TOP),
):
    store = store_for(own_domain)
    try:
        return geo_2027.geo_2027_brief(store, keyword, own_domain, country=country, top_n=top_n)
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
    own_domain: Optional[str] = Field(default=None, max_length=MAX_DOMAIN_CHARS)
    silo_context: Optional[dict[str, Any]] = None


def _callback_url(request: Request) -> str:
    base = (os.getenv("PUBLIC_BASE_URL") or "").strip().rstrip("/")
    if not base:
        proto = request.headers.get("x-forwarded-proto") or request.url.scheme
        host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
        base = f"{proto}://{host}"
    return f"{base}/auth/google/callback"


@app.get("/auth/login")
def auth_login(request: Request):
    if not web_auth.is_enabled():
        raise HTTPException(503, "Google OAuth sign-in is not configured on this service.")
    return RedirectResponse(web_auth.build_login_url(_callback_url(request)), status_code=302)


@app.get("/auth/google/callback")
def auth_google_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    if error:
        return HTMLResponse(f"<h2>Google Sign-In Cancelled</h2><p>{error}</p><a href='/auth/login'>Try again</a>", status_code=403)
    if not code or not state:
        raise HTTPException(400, "Missing OAuth code or state.")
    try:
        user = web_auth.exchange_code(code, state, _callback_url(request))
    except PermissionError as exc:
        return HTMLResponse(f"<h2>Access Denied</h2><p>{exc}</p><a href='/auth/login'>Switch Google account</a>", status_code=403)
    except Exception as exc:
        return HTMLResponse(f"<h2>Sign-In Failed</h2><p>{exc}</p><a href='/auth/login'>Try again</a>", status_code=400)
    resp = RedirectResponse("/", status_code=302)
    resp.set_cookie(
        key=web_auth.COOKIE_NAME,
        value=web_auth.make_session_cookie(user["email"], user.get("name", "")),
        max_age=web_auth.SESSION_TTL_S,
        httponly=True,
        secure=True,
        samesite="lax",
    )
    return resp


@app.get("/auth/logout")
def auth_logout():
    resp = RedirectResponse("/auth/login", status_code=302)
    resp.delete_cookie(web_auth.COOKIE_NAME)
    return resp


@app.get("/", response_class=HTMLResponse)
def studio_ui(request: Request):
    if web_auth.is_enabled():
        if web_auth.read_session(request.cookies.get(web_auth.COOKIE_NAME)) is None:
            return RedirectResponse("/auth/login", status_code=302)
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "studio.html")
    with open(path, encoding="utf-8") as fh:
        return HTMLResponse(fh.read())


@app.get("/ui/config")
def studio_ui_config(request: Request):
    iap_user = _iap_email(request)
    sess = web_auth.read_session(request.cookies.get(web_auth.COOKIE_NAME)) if web_auth.is_enabled() else None
    user_email = iap_user or (sess.get("email") if sess else None)
    return {
        "langflow_url": (os.getenv("LANGFLOW_URL") or "").strip(),
        "langflow_version": "1.14.1",
        "default_flow_id": (os.getenv("DEFAULT_LANGFLOW_FLOW_ID") or "").strip(),
        "langfuse": langfuse_tracer.config(),
        "google_auth_enabled": bool(iap_user) or web_auth.is_enabled(),
        "user_email": user_email,
        "project": os.getenv("GCP_PROJECT") or os.getenv("GOOGLE_CLOUD_PROJECT") or "",
        "standard": "SEO-GEO-2027",
    }


@api.post("/silo/map")
def create_silo_map(req: SiloMapRequest):
    store = store_for(req.own_domain) if req.own_domain.strip() else Store()
    try:
        silo_map = silo_mapper.build_silo_map(
            services=req.services,
            own_domain=req.own_domain,
            brand_name=req.brand_name,
            country=req.country,
            language=req.language,
            audience=req.audience,
            live_research=req.live_research,
            store=store,
            reg=reg,
        )
        silo_map["db_id"] = store.save_silo_map(req.own_domain, req.brand_name, req.country, silo_map)
        trace_id = langfuse_tracer.record_trace(
            name="search-silo.silo_map",
            input_data={"services": req.services, "own_domain": req.own_domain, "country": req.country, "live": req.live_research},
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
    store = store_for(own_domain)
    try:
        dom = checked_domain(own_domain)
        pack = {
            "site_domain": dom,
            "silo_map": store.latest_silo_map(dom),
            "content_briefs": store.list_content_briefs(dom, country=country),
            "leaderboard": competitors.leaderboard(store, dom, country=country)[:20],
            "ai_citation_report": ai_visibility.citation_report(store, dom),
        }
        langfuse_tracer.record_trace(
            name="search-silo.content_pack",
            input_data={"site_domain": dom, "country": country},
            output_data={"briefs": len(pack["content_briefs"]), "has_silo_map": pack["silo_map"] is not None},
        )
        return pack
    finally:
        store.close()


@api.post("/silo/chat")
def silo_chat(req: SiloChatRequest):
    flow_id = (req.flow_id or os.getenv("DEFAULT_LANGFLOW_FLOW_ID") or "").strip() or None
    context = dict(req.silo_context or {})
    if req.own_domain and req.own_domain.strip():
        store = store_for(req.own_domain)
        try:
            dom = checked_domain(req.own_domain)
            latest_map = store.latest_silo_map(dom)
            briefs = store.list_content_briefs(dom)
            context["site_domain"] = dom
            if latest_map:
                context["silo_summary"] = latest_map.get("summary")
                context["services"] = [s.get("service") for s in latest_map.get("silos") or []]
            context["persisted_brief_keywords"] = [b["keyword"] for b in briefs[:15]]
        finally:
            store.close()

    if flow_id:
        prompt = req.message
        if context:
            prompt = f"Silo DB context: {context}\n\nUser request: {req.message}"
        raw = silo_mapper.trigger_langflow(flow_id, prompt)
        # Extract chat message from standard Langflow v1.14 response envelope
        reply = ""
        try:
            reply = raw["outputs"][0]["outputs"][0]["results"]["message"]["text"]
        except Exception:
            reply = str(raw)[:2000]
        trace_id = langfuse_tracer.record_trace(
            name="search-silo.langflow_chat",
            input_data={"flow_id": flow_id, "message": req.message, "context_keys": sorted(context)},
            output_data={"reply_preview": reply[:500]},
            metadata={"langflow_version": "1.14.1"},
        )
        return {"backend": "langflow", "flow_id": flow_id, "reply": reply, "langfuse_trace_id": trace_id, "raw": raw}

    if not reg.gemini.is_configured():
        raise NotConfigured("Neither a Langflow flow_id nor GEMINI_API_KEY is configured for chat.")
    ctx = f"Active silo context: {context}\n\n" if context else ""
    res = reg.gemini.ask(
        f"{ctx}You are a 2027 SEO/GEO Silo Architect. Answer concretely with topics, subtopics, "
        f"keywords, competitiveness notes, and 2027 schema guidance.\n\nUser: {req.message}"
    )
    reply = res.get("answer", "")
    trace_id = langfuse_tracer.record_trace(
        name="search-silo.gemini_chat",
        input_data={"message": req.message},
        output_data={"reply_preview": reply[:500], "citations": len(res.get("citations", []))},
    )
    return {
        "backend": "gemini_grounded",
        "reply": reply,
        "citations": res.get("citations", []),
        "langfuse_trace_id": trace_id,
    }


app.include_router(api)
