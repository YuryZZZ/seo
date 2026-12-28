"""Optional HTTP API. Needs `pip install fastapi uvicorn`.
Run: uvicorn search_silo.api:app --port 8090

Every route except /health needs `Authorization: Bearer $SEARCH_SILO_API_TOKEN`.
Every route that reads or writes site data takes the site's own domain (`own_domain`) and opens
that site's database file (see jobs.db_path_for), so two sites never share one database.
Routes mirror the CLI commands in cli.py and call the same functions with the same arguments."""
from __future__ import annotations

import hmac
import html
import json
import os
import re
from datetime import date, timedelta
from typing import Annotated, Any, Optional

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from . import (
    ai_visibility,
    cloud_vault,
    competitors,
    export_brief,
    geo_2027,
    jobs,
    langfuse_tracer,
    report_html,
    selfcheck,
    silo_mapper,
    site_audit,
    trends,
    web_auth,
)
from .errors import NotConfigured, ProviderError, NotSupported
from .page_audit import audit_url, domain_of
from .registry import ENGINES, Registry
from .store import Store

app = FastAPI(title="search-silo", version="0.2.0")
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


def _iap_email(request: Request) -> str | None:
    raw = (request.headers.get("x-goog-authenticated-user-email") or "").strip()
    if raw.lower().startswith("accounts.google.com:"):
        return raw.split(":", 1)[1].strip().lower() or None
    return None


def _session_email(request: Request) -> str | None:
    iap = _iap_email(request)
    if iap:
        return iap
    cookie_val = request.cookies.get(web_auth.COOKIE_NAME)
    if not cookie_val:
        return None
    _sync_vault_if_present()
    if not ((os.getenv("SESSION_SECRET_KEY") or os.getenv("SEARCH_SILO_API_TOKEN")) and web_auth.allowed_emails()):
        return None
    try:
        sess = web_auth.read_session(cookie_val)
    except Exception:
        return None
    return (sess.get("email") if sess else None) or None


def require_token(
    request: Request,
    authorization: Optional[str] = Header(default=None),
    x_silo_token: Optional[str] = Header(default=None, alias="X-Silo-Token"),
) -> None:
    """Every API route except /health requires EITHER:
    1. Cloud Run native IAP verified Gmail header (`X-Goog-Authenticated-User-Email`), OR
    2. A verified Google (Gmail) sign-in session cookie (`silo_session`), OR
    3. `X-Silo-Token: $SEARCH_SILO_API_TOKEN` / `Authorization: Bearer $SEARCH_SILO_API_TOKEN`."""
    if _session_email(request):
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
    """The database file (or Cloud SQL site_domain partition) that belongs to one site."""
    domain = checked_domain(own_domain)
    return Store(jobs.db_path_for(os.getenv("SEARCH_SILO_DB"), domain), site_domain=domain)


def _vault_store() -> Store:
    return Store(os.getenv("SEARCH_SILO_DB") or "search_silo.db")


def _sync_vault_if_present() -> None:
    st = cloud_vault._open_existing_vault_store()
    if st is not None:
        try:
            cloud_vault.sync_cloud_credentials_to_env(st)
        finally:
            st.close()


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


_RETIRED_ATTRS = {"openai", "perplexity"}
_RETIRED_NAMES = {"openai_web_search", "perplexity_sonar"}


def _public_base_url(request: Request) -> str:
    base = (os.getenv("PUBLIC_BASE_URL") or "").strip().rstrip("/")
    if not base:
        proto = request.headers.get("x-forwarded-proto") or request.url.scheme
        host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
        base = f"{proto}://{host}"
    return base


def _callback_url(request: Request) -> str:
    return f"{_public_base_url(request)}/auth/google/callback"


def _oauth_callback_url(request: Request, family: str) -> str:
    return f"{_public_base_url(request)}/oauth/{family}/callback"


def _popup_html(title: str, message: str, payload: dict[str, Any], status_code: int = 200) -> HTMLResponse:
    safe_title = html.escape(title)
    safe_msg = html.escape(message)
    js_payload = json.dumps(payload)
    body = f"""<!doctype html><html><head><meta charset="utf-8"><title>{safe_title}</title>
<style>body{{font-family:system-ui,sans-serif;background:#0b1020;color:#e8eefc;padding:28px;line-height:1.5}}
.box{{background:#121a30;border:1px solid #233154;border-radius:12px;padding:20px;max-width:540px;margin:20px auto}}
h2{{margin-top:0;color:#8ec0ff}}code{{background:#080d1a;padding:3px 6px;border-radius:6px;color:#ffd479;word-break:break-all}}
button{{background:#4f8cff;color:#fff;border:none;border-radius:8px;padding:8px 14px;cursor:pointer;font-weight:600}}</style>
</head><body><div class="box"><h2>{safe_title}</h2><p>{safe_msg}</p>
<button onclick="window.close()">Close Window</button></div>
<script>
try {{
  if (window.opener) {{
    window.opener.postMessage({js_payload}, window.location.origin);
  }}
}} catch (e) {{}}
if ({'true' if payload.get('ok') else 'false'}) {{
  setTimeout(function() {{ window.close(); }}, 400);
}}
</script></body></html>"""
    return HTMLResponse(body, status_code=status_code)


@app.get("/auth/login")
def auth_login(request: Request):
    return RedirectResponse(f"/oauth/start/webui_admin", status_code=302)


@app.get("/oauth/start/webui_admin")
def oauth_start_webui_admin(request: Request):
    store = _vault_store()
    try:
        cb = _oauth_callback_url(request, "google")
        url = cloud_vault.start_popup_oauth(store, "webui_admin", cb)
        return RedirectResponse(url, status_code=302)
    except Exception as exc:
        cb = _oauth_callback_url(request, "google")
        return _popup_html(
            "Google Web OAuth Client Setup Required",
            f"{exc} Register Authorized Redirect URI: {cb} and save the Web OAuth Client ID & Secret in Connections.",
            {"type": "silo-oauth-done", "ok": False, "service": "webui_admin", "error": str(exc), "callback_url": cb},
            status_code=400,
        )
    finally:
        store.close()


@app.get("/oauth/{family}/callback")
def oauth_popup_callback(request: Request, family: str, code: str = "", state: str = "", error: str = ""):
    if family not in ("google", "bing"):
        raise HTTPException(404, "Unknown OAuth family")
    if error:
        return _popup_html(
            "Sign-In Cancelled",
            f"OAuth provider returned: {error}",
            {"type": "silo-oauth-done", "ok": False, "family": family, "error": error},
            status_code=403,
        )
    if not code or not state:
        return _popup_html(
            "Missing OAuth Parameters",
            "Missing authorization code or state parameter.",
            {"type": "silo-oauth-done", "ok": False, "family": family, "error": "missing_code_or_state"},
            status_code=400,
        )
    store = _vault_store()
    try:
        cloud_vault.sync_cloud_credentials_to_env(store)
        cb = _oauth_callback_url(request, family)
        result = cloud_vault.finish_popup_oauth(store, family, code, state, cb)
    except Exception as exc:
        return _popup_html(
            "Authentication Failed",
            str(exc),
            {"type": "silo-oauth-done", "ok": False, "family": family, "error": str(exc)},
            status_code=400,
        )
    finally:
        store.close()

    if result.get("service") == "webui_admin":
        email = (result.get("email") or "").strip().lower()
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
            secure=request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https",
            samesite="lax",
        )
        return resp

    svc = result.get("service", family)
    return _popup_html(
        "Service Connected",
        f"{svc} is now authenticated and encrypted in Cloud SQL. This window will close automatically.",
        {"type": "silo-oauth-done", "ok": True, "service": svc, "result": result},
    )


@app.get("/auth/google/callback")
def auth_google_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    if error:
        return HTMLResponse(f"<h2>Google Sign-In Cancelled</h2><p>{html.escape(error)}</p><a href='/'>Back to Studio</a>", status_code=403)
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
        secure=True,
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
        return HTMLResponse(fh.read())


@app.get("/ui/config")
def studio_ui_config(request: Request):
    user_email = _session_email(request)
    return {
        "langflow_url": (os.getenv("LANGFLOW_URL") or "").strip(),
        "langflow_version": "1.14.1",
        "default_flow_id": (os.getenv("DEFAULT_LANGFLOW_FLOW_ID") or "").strip(),
        "langfuse": langfuse_tracer.config(),
        "google_auth_enabled": bool(web_auth.allowed_emails()),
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
        # Add Tavily, Keyless Vertex AI Gemini, Langflow 1.14.1, and Langfuse
        tavily_ok = bool((os.getenv("TAVILY_API_KEY") or "").strip())
        active_providers.append({
            "name": "tavily_ai_search",
            "configured": tavily_ok,
            "missing": [] if tavily_ok else ["TAVILY_API_KEY"],
            "notes": "Tavily AI RAG & SERP Search",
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
            "oauth_services": {
                svc: {
                    "title": spec["title"],
                    "family": spec["family"],
                    "connected": (svc in oauth_tokens) if svc != "webui_admin" else bool(_session_email(request)),
                }
                for svc, spec in cloud_vault.POPUP_SERVICES.items()
            },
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
    store = _vault_store()
    try:
        cloud_vault.save_oauth_client(store, req.family, req.client_id, req.client_secret)
        return {"family": req.family, "configured": True, "source": "cloud_sql"}
    finally:
        store.close()


@api.post("/silo/providers/oauth-popup")
def silo_start_oauth_popup(req: OAuthPopupRequest, request: Request):
    if req.service not in cloud_vault.POPUP_SERVICES:
        raise HTTPException(422, f"Unsupported popup OAuth service: {req.service}")
    family = cloud_vault.POPUP_SERVICES[req.service]["family"]
    cb = _oauth_callback_url(request, family)
    store = _vault_store()
    try:
        url = cloud_vault.start_popup_oauth(store, req.service, cb)
        return {"service": req.service, "family": family, "url": url, "callback_url": cb}
    finally:
        store.close()


@api.post("/silo/providers/test")
def silo_test_providers(req: ProviderTestRequest):
    _sync_vault_if_present()
    if req.only is not None:
        selected = [x for x in req.only if x not in _RETIRED_ATTRS]
    else:
        selected = [n for n in selfcheck.CHECK_NAMES if n not in _RETIRED_ATTRS]
    report = selfcheck.run_checks(reg, only=selected, include_paid=req.include_paid)
    # Also include Tavily status check without leaking key
    tkey = (os.getenv("TAVILY_API_KEY") or "").strip()
    if req.only is None or "tavily" in (req.only or []):
        if not tkey:
            report["results"]["tavily"] = {"status": "skipped", "reason": "not configured", "missing": ["TAVILY_API_KEY"], "cost": "paid"}
            report["summary"]["skipped"] += 1
        elif not req.include_paid:
            report["results"]["tavily"] = {"status": "skipped", "reason": "paid call skipped", "missing": [], "cost": "paid"}
            report["summary"]["skipped"] += 1
        else:
            try:
                t_resp = silo_mapper._tavily_search("construction contract uk", count=2)
                ok = bool(t_resp and t_resp.items)
                report["results"]["tavily"] = {
                    "status": "pass" if ok else "fail",
                    "cost": "paid",
                    "seconds": 0.0,
                    "problems": [] if ok else ["no items returned from Tavily"],
                    "note": f"{len(t_resp.items)} items" if t_resp else "",
                    "sample": None,
                }
                report["summary"]["pass" if ok else "fail"] += 1
            except Exception as exc:
                report["results"]["tavily"] = {
                    "status": "fail",
                    "cost": "paid",
                    "seconds": 0.0,
                    "problems": [str(exc)[:240]],
                    "note": "",
                    "sample": None,
                }
                report["summary"]["fail"] += 1
    return report


@api.post("/silo/budgets")
def silo_set_budget(req: BudgetCapRequest):
    dom = checked_domain(req.site_domain) if req.site_domain.strip() else ""
    store = store_for(dom) if dom else _vault_store()
    try:
        return store.set_daily_budget_cap(req.provider.strip().lower(), req.daily_cap, site_domain=dom)
    finally:
        store.close()


@api.post("/silo/map")
def create_silo_map(req: SiloMapRequest):
    _sync_vault_if_present()
    store = store_for(req.own_domain) if req.own_domain.strip() else _vault_store()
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
            "generated_pages": store.list_generated_pages(dom),
            "leaderboard": competitors.leaderboard(store, dom, country=country)[:20],
            "ai_citation_report": ai_visibility.citation_report(store, dom),
        }
        langfuse_tracer.record_trace(
            name="search-silo.content_pack",
            input_data={"site_domain": dom, "country": country},
            output_data={
                "briefs": len(pack["content_briefs"]),
                "generated_pages": len(pack["generated_pages"]),
                "has_silo_map": pack["silo_map"] is not None,
            },
        )
        return pack
    finally:
        store.close()


@api.get("/silo/site/{own_domain}/pages")
def list_site_generated_pages(own_domain: str):
    store = store_for(own_domain)
    try:
        dom = checked_domain(own_domain)
        return {"site_domain": dom, "pages": store.list_generated_pages(dom)}
    finally:
        store.close()


@api.post("/silo/generate-page")
def generate_silo_page(req: GeneratePageRequest):
    """End-to-end 2027 competitor-beating SEO/GEO page generator via Langflow 1.14.1 + Keyless Vertex AI,
    persisting Markdown + clean 2027 JSON-LD into site_generated_pages."""
    _sync_vault_if_present()
    dom = checked_domain(req.own_domain)
    flow_id = (req.flow_id or os.getenv("DEFAULT_LANGFLOW_FLOW_ID") or "").strip() or None
    store = store_for(dom)
    try:
        latest_map = store.latest_silo_map(dom) or {}
        briefs = store.list_content_briefs(dom, country=req.country)
        matched_brief = next((b for b in briefs if b["keyword"] == req.keyword.strip().lower()), None)
        geo_packet = (
            matched_brief["geo_2027"]
            if matched_brief
            else geo_2027.geo_2027_brief(store, req.keyword, dom, country=req.country, top_n=10)
        )
        jsonld: dict[str, Any] = {}
        internal_links: list[str] = []
        for s in latest_map.get("silos") or []:
            if not req.service or s.get("service", "").lower() == req.service.lower():
                jsonld = s.get("jsonld_templates") or {}
                internal_links = [st.get("slug", "") for st in (s.get("subtopics") or []) if st.get("slug")]
                if s.get("pillar", {}).get("slug"):
                    internal_links.insert(0, s["pillar"]["slug"])
                break

        prompt = (
            f"Write a complete, publication-ready 2027 SEO/GEO competitor-beating web page in Markdown.\n"
            f"- Site domain: {dom}\n"
            f"- Target URL slug: {req.slug}\n"
            f"- Page H1 Title: {req.title}\n"
            f"- Primary keyword: {req.keyword}\n"
            f"- Country / market: {req.country.upper()}\n"
            f"- Internal silo slugs to link naturally: {internal_links[:8]}\n"
            f"- 2027 GEO & Competitor Brief JSON: {json.dumps(geo_packet, default=str)[:3500]}\n\n"
            f"Mandatory 2027 SEO/GEO standards:\n"
            f"1. Start immediately under H1 with a 40-60 word BLUF (Bottom-Line-Up-Front) direct answer block.\n"
            f"2. Structure every H2/H3 section as a self-contained 120-280 word RAG-extractable passage.\n"
            f"3. Include at least one concrete comparison/fee/timeline Markdown table delivering net-new information gain over top SERP competitors.\n"
            f"4. Answer the AI Mode query fan-out sub-questions directly under clear H2/H3 headings.\n"
            f"5. Naturally weave internal markdown links to the sibling silo URLs listed above."
        )

        backend = "langflow"
        markdown_body = ""
        if flow_id:
            raw = silo_mapper.trigger_langflow(flow_id, prompt)
            try:
                markdown_body = raw["outputs"][0]["outputs"][0]["results"]["message"]["text"]
            except Exception:
                markdown_body = str(raw)
        elif reg.gemini.is_configured():
            backend = "vertex_ai_gemini"
            res = reg.gemini.ask(prompt)
            markdown_body = res.get("answer", "")
        else:
            raise NotConfigured("Neither Langflow 1.14.1 flow_id nor Vertex AI Gemini is configured.")

        if not jsonld:
            jsonld = {
                "@context": "https://schema.org",
                "@type": "Article",
                "headline": req.title,
                "mainEntityOfPage": f"https://{dom}{req.slug if req.slug.startswith('/') else '/' + req.slug}",
                "author": {"@type": "Organization", "name": dom, "url": f"https://{dom}"},
            }

        trace_id = langfuse_tracer.record_trace(
            name="search-silo.generate_page",
            input_data={"site_domain": dom, "slug": req.slug, "keyword": req.keyword, "flow_id": flow_id},
            output_data={"chars": len(markdown_body), "backend": backend},
            metadata={"langflow_version": "1.14.1", "standard": "SEO-GEO-2027"},
        )
        page_id = store.save_generated_page(
            site_domain=dom,
            slug_val=req.slug,
            keyword=req.keyword,
            title=req.title,
            markdown_body=markdown_body,
            jsonld=jsonld,
            flow_id=flow_id,
            trace_id=trace_id,
        )
        return {
            "id": page_id,
            "site_domain": dom,
            "slug": req.slug,
            "keyword": req.keyword,
            "title": req.title,
            "backend": backend,
            "flow_id": flow_id,
            "langfuse_trace_id": trace_id,
            "markdown_body": markdown_body,
            "jsonld": jsonld,
        }
    finally:
        store.close()


@api.post("/silo/chat")
def silo_chat(req: SiloChatRequest):
    _sync_vault_if_present()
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
        raise NotConfigured("Neither a Langflow flow_id nor Vertex AI Gemini is configured for chat.")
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
