"""Research briefs: one JSON document per keyword, built only from rows in the silo database.

Nothing is estimated. A missing input comes out as None, [] or {} and is named in
`missing_data`. The own site is a parameter, so the same code serves any site."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import urllib.parse
import urllib.request
from typing import Any

from . import auth, http

from .competitors import _latest_audit, keyword_gaps
from .geo_2027 import geo_2027_brief
from .models import utcnow
from .page_audit import domain_of
from .store import Store

_SITE_PREFIX = "sc-domain:"
_SLUG_MAX = 80


def slug(keyword: str) -> str:
    """Lower-case, non-alphanumerics become '-', trimmed, at most 80 characters."""
    base = re.sub(r"[^a-z0-9]+", "-", keyword.lower()).strip("-")[:_SLUG_MAX].strip("-")
    return base or "keyword"


def _safe_domain_of(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        return ""
    try:
        return domain_of(value)
    except (ValueError, TypeError):
        return ""


def _safe_finite_num(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(num):
        return None
    return num


def _site_domain(site: str) -> str:
    if not isinstance(site, str):
        return ""
    s = site.strip()
    if s.lower().startswith(_SITE_PREFIX):
        s = s[len(_SITE_PREFIX):]
    return _safe_domain_of(s)


def _page_key(url: str | None) -> tuple[str, str, str] | None:
    """Normalise an owned page URL to (domain, path, query) for matching GSC page-level rows."""
    if not isinstance(url, str):
        return None
    raw = url.strip()
    if not raw:
        return None
    try:
        parts = urllib.parse.urlsplit(raw)
    except ValueError:
        return None
    if not parts.netloc:
        return ("", raw.rstrip("/") or "/", "")
    dom = _safe_domain_of(raw)
    if not dom:
        return None
    return (dom, parts.path.rstrip("/") or "/", parts.query)


def _latest_window_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep only the most recently stored date window. Daily pulls of a rolling window
    overlap, so summing across windows would count the same clicks many times."""
    if not rows:
        return rows
    last = max(rows, key=lambda r: r["id"])
    return [r for r in rows if (r["start_date"], r["end_date"]) == (last["start_date"], last["end_date"])]


def _item_text(item: Any) -> str:
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, dict):
        for key in ("question", "query", "title"):
            if isinstance(item.get(key), str):
                return item[key].strip()
    return ""


def _merge_extras(ok: dict[str, dict[str, Any]], key: str) -> list[str]:
    """Merge one extras list across engines (engines in name order), de-duplicated, order kept."""
    seen: set[str] = set()
    out: list[str] = []
    for engine in sorted(ok):
        raw = ok[engine].get("extras_json")
        try:
            extras = json.loads(raw or "{}")
        except (TypeError, ValueError):
            continue
        if not isinstance(extras, dict):
            continue
        items = extras.get(key)
        if not isinstance(items, list):
            continue
        for item in items:
            text = _item_text(item)
            if text and text.lower() not in seen:
                seen.add(text.lower())
                out.append(text)
    return out


def _choose_country(store: Store, kw: str, country: str | None,
                    site_domain: str | None = None) -> tuple[str | None, list[str]]:
    """The country a brief is built from, and every country that has snapshots for the keyword.
    An explicit country is used as given. Otherwise: the country of the most recent ok snapshot
    (or of the most recent snapshot when none is ok)."""
    sdom = store.scope_domain(site_domain)
    if sdom:
        present = [r["country"] for r in store.query(
            "SELECT DISTINCT country FROM serp_snapshots WHERE keyword=? AND site_domain=? ORDER BY country",
            (kw, sdom))]
    else:
        present = [r["country"] for r in store.query(
            "SELECT DISTINCT country FROM serp_snapshots WHERE keyword=? ORDER BY country", (kw,))]
    if country is not None:
        return country, present
    if not present:
        return None, []
    if len(present) == 1:
        return present[0], present
    if sdom:
        latest = store.query(
            "SELECT country FROM serp_snapshots WHERE keyword=? AND site_domain=? AND status='ok' "
            "ORDER BY id DESC LIMIT 1", (kw, sdom))
        if not latest:
            latest = store.query(
                "SELECT country FROM serp_snapshots WHERE keyword=? AND site_domain=? ORDER BY id DESC LIMIT 1",
                (kw, sdom))
    else:
        latest = store.query("SELECT country FROM serp_snapshots WHERE keyword=? AND status='ok' "
                             "ORDER BY id DESC LIMIT 1", (kw,))
        if not latest:
            latest = store.query("SELECT country FROM serp_snapshots WHERE keyword=? ORDER BY id DESC LIMIT 1", (kw,))
    return latest[0]["country"], present


def _serp_state(store: Store, kw: str, country: str | None,
                site_domain: str | None = None) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    """Latest ok snapshot per engine within one country, plus the last status of engines
    that have no ok snapshot in that country."""
    if country is None:
        return {}, {}
    sdom = store.scope_domain(site_domain)
    if sdom:
        ok_rows = store.query(
            "SELECT s.id, s.engine, s.extras_json FROM serp_snapshots s JOIN "
            "(SELECT MAX(id) AS mid FROM serp_snapshots WHERE keyword=? AND country=? AND site_domain=? "
            "AND status='ok' GROUP BY engine) m ON s.id = m.mid", (kw, country, sdom))
        last_rows = store.query(
            "SELECT s.engine, s.status FROM serp_snapshots s JOIN "
            "(SELECT MAX(id) AS mid FROM serp_snapshots WHERE keyword=? AND country=? AND site_domain=? "
            "GROUP BY engine) m ON s.id = m.mid", (kw, country, sdom))
    else:
        ok_rows = store.query(
            "SELECT s.id, s.engine, s.extras_json FROM serp_snapshots s JOIN "
            "(SELECT MAX(id) AS mid FROM serp_snapshots WHERE keyword=? AND country=? AND status='ok' "
            "GROUP BY engine) m ON s.id = m.mid", (kw, country))
        last_rows = store.query(
            "SELECT s.engine, s.status FROM serp_snapshots s JOIN "
            "(SELECT MAX(id) AS mid FROM serp_snapshots WHERE keyword=? AND country=? GROUP BY engine) m "
            "ON s.id = m.mid", (kw, country))
    ok = {r["engine"]: r for r in ok_rows}
    failed = {r["engine"]: r["status"] for r in last_rows if r["engine"] not in ok}
    return ok, failed


def _serp_results(store: Store, ok: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    if not ok:
        return []
    engine_of = {r["id"]: engine for engine, r in ok.items()}
    marks = ",".join("?" * len(engine_of))
    rows = store.query(
        f"SELECT snapshot_id, position, url, domain, title FROM serp_results "
        f"WHERE snapshot_id IN ({marks}) ORDER BY position, snapshot_id", tuple(engine_of))
    for r in rows:
        r["engine"] = engine_of[r["snapshot_id"]]
    return rows


def _build(store: Store, keyword: str, own_domain: str, top_n: int,
           gaps_index: dict[tuple[str, str], dict[str, Any]], country: str | None = None,
           site_domain: str | None = None) -> dict[str, Any]:
    kw = keyword.strip().lower()
    own = domain_of(own_domain)
    sdom = store.scope_domain(site_domain)
    missing: list[str] = []

    # Country: one country per brief, never a mix of two
    used, present = _choose_country(store, kw, country, site_domain=sdom or None)
    if country is None and len(present) > 1:
        missing.append("keyword has snapshots for several countries (%s); this brief uses %s"
                       % (", ".join(present), used))

    # SERP: latest ok snapshot per engine, within the chosen country
    ok, failed = _serp_state(store, kw, used, site_domain=sdom or None)
    rows = _serp_results(store, ok)
    engines: dict[str, list[dict[str, Any]]] = {}
    for engine in sorted(ok):
        engines[engine] = [{"position": r["position"], "url": r["url"], "domain": r["domain"], "title": r["title"]}
                           for r in rows if r["engine"] == engine and r["position"] <= top_n][:top_n]
    serp_present = any(engines.values())
    paa: list[str] = []
    related: list[str] = []
    if not serp_present:
        missing.append("no successful SERP snapshot for this keyword")
    for engine in sorted(failed):
        missing.append(f"SERP for {engine} unavailable (last status: {failed[engine]})")
    if serp_present:
        paa = _merge_extras(ok, "people_also_ask")
        related = _merge_extras(ok, "related_searches")
        if not paa:
            missing.append("no People Also Ask stored for this keyword")
        if not related:
            missing.append("no related searches stored for this keyword")

    # Own site positions
    own_rows = [r for r in rows if r["domain"] == own]
    positions: dict[str, int] = {}
    for r in own_rows:
        if r["engine"] not in positions or r["position"] < positions[r["engine"]]:
            positions[r["engine"]] = r["position"]
    ranking_url = min(own_rows, key=lambda r: r["position"])["url"] if own_rows else None

    # Competitors: best position per domain within top_n, with the audit of that page
    best: dict[str, dict[str, Any]] = {}
    for r in rows:
        if r["domain"] == own or r["position"] > top_n:
            continue
        cur = best.get(r["domain"])
        if cur is None or r["position"] < cur["best_position"]:
            best[r["domain"]] = {"domain": r["domain"], "best_position": r["position"], "url": r["url"]}
    competitors: list[dict[str, Any]] = []
    measured = 0
    for c in sorted(best.values(), key=lambda c: (c["best_position"], c["domain"])):
        a = _latest_audit(store, c["url"])
        if a is None:
            missing.append(f"competitor page not measured: {c['url']}")
            a = {}
        else:
            measured += 1
        competitors.append({"domain": c["domain"], "best_position": c["best_position"], "url": c["url"],
                            "word_count": a.get("word_count"), "h2_count": a.get("h2_count"),
                            "schema_types": a.get("schema_types"), "has_author": a.get("has_author"),
                            "date_modified": a.get("date_modified")})

    # Benchmark and gaps: taken from competitors.keyword_gaps for this keyword
    gap = gaps_index.get((kw, used)) or {}
    benchmark = gap.get("benchmark") or {}
    gaps = gap.get("gaps") or []
    if not benchmark:
        missing.append("benchmark unavailable: no competitor pages measured")

    # Search Console: owned_metrics for this keyword and this own site
    if sdom:
        gsc = [r for r in store.query(
            "SELECT id, site, start_date, end_date, page, clicks, impressions, position FROM owned_metrics "
            "WHERE source='gsc' AND lower(query)=? AND site_domain=? ORDER BY id", (kw, sdom))
            if _site_domain(r["site"]) == own]
    else:
        gsc = [r for r in store.query(
            "SELECT id, site, start_date, end_date, page, clicks, impressions, position FROM owned_metrics "
            "WHERE source='gsc' AND lower(query)=? ORDER BY id", (kw,))
            if _site_domain(r["site"]) == own]
    gsc = _latest_window_rows(gsc)
    search_console: dict[str, Any] | None = None
    if gsc:
        total_clicks = sum(_safe_finite_num(r.get("clicks")) or 0 for r in gsc)
        total_imp = sum(_safe_finite_num(r.get("impressions")) or 0 for r in gsc)
        with_pos = [
            (pos, _safe_finite_num(r.get("impressions")) or 0)
            for r in gsc
            if (pos := _safe_finite_num(r.get("position"))) is not None
        ]
        pos_weight = sum(imp for _pos, imp in with_pos)
        avg_pos = round(sum(pos * imp for pos, imp in with_pos) / pos_weight, 2) \
            if pos_weight else None
        search_console = {"clicks": total_clicks, "impressions": total_imp, "avg_position": avg_pos}
    else:
        missing.append("no Search Console rows for this keyword")

    kw_pages = {
        k for k in (
            *(_page_key(r.get("page")) for r in gsc),
            *(_page_key(r.get("url")) for r in own_rows),
        )
        if k is not None
    }
    if sdom:
        all_ai_rows = [r for r in store.query(
            "SELECT id, site, start_date, end_date, query, page, clicks FROM owned_metrics "
            "WHERE source='gsc_ai' AND site_domain=? ORDER BY id", (sdom,))
            if _site_domain(r["site"]) == own]
    else:
        all_ai_rows = [r for r in store.query(
            "SELECT id, site, start_date, end_date, query, page, clicks FROM owned_metrics "
            "WHERE source='gsc_ai' ORDER BY id")
            if _site_domain(r["site"]) == own]
    latest_ai_rows = _latest_window_rows(all_ai_rows)
    ai_rows = [r for r in latest_ai_rows if (r.get("query") or "").strip().lower() == kw]
    if not ai_rows and kw_pages:
        # Real GSC generative_ai=True forbids query and stores page-level rows (query IS NULL).
        ai_rows = [
            r for r in latest_ai_rows
            if not (r.get("query") or "").strip() and _page_key(r.get("page")) in kw_pages
        ]
    site_or_page_ai = [r for r in latest_ai_rows if not (r.get("query") or "").strip()]
    has_page_dim = any(_page_key(r.get("page")) is not None for r in site_or_page_ai)
    if ai_rows:
        ai_feature_clicks: float | None = sum(_safe_finite_num(r.get("clicks")) or 0 for r in ai_rows)
        ai_rows_present = True
    elif site_or_page_ai and has_page_dim and kw_pages:
        ai_feature_clicks = 0
        ai_rows_present = True
    elif site_or_page_ai and not has_page_dim:
        ai_feature_clicks = sum(_safe_finite_num(r.get("clicks")) or 0 for r in site_or_page_ai)
        ai_rows_present = True
    else:
        ai_feature_clicks = None
        ai_rows_present = False
        missing.append("no AI-feature Search Console rows for this keyword")

    # AI answers: latest ok answer per engine for this exact keyword
    if sdom:
        answers = store.query(
            "SELECT a.id, a.engine FROM ai_answers a JOIN "
            "(SELECT MAX(id) AS mid FROM ai_answers WHERE lower(query)=? AND site_domain=? AND status='ok' GROUP BY engine) m "
            "ON a.id = m.mid ORDER BY a.engine", (kw, sdom))
    else:
        answers = store.query(
            "SELECT a.id, a.engine FROM ai_answers a JOIN "
            "(SELECT MAX(id) AS mid FROM ai_answers WHERE lower(query)=? AND status='ok' GROUP BY engine) m "
            "ON a.id = m.mid ORDER BY a.engine", (kw,))
    ai_citations: dict[str, Any] = {}
    for a in answers:
        cits = store.query("SELECT domain FROM ai_citations WHERE answer_id=? ORDER BY position", (a["id"],))
        domains = list(dict.fromkeys(c["domain"] for c in cits if isinstance(c.get("domain"), str) and c["domain"].strip()))
        ai_citations[a["engine"]] = {"own_cited": any(_safe_domain_of(d) == own for d in domains),
                                     "cited_domains": domains}
    if not ai_citations:
        missing.append("no successful AI answer recorded for this keyword")

    md_map = _missing_data_map(serp_present, failed, measured, search_console, ai_rows_present, ai_citations)
    return {
        "schema_version": "4.8",
        "keyword": kw,
        "own_domain": own,
        "country": used,
        "generated_at": utcnow(),
        "data_completeness": {"serp": serp_present, "competitor_pages": measured > 0,
                              "owned_metrics": search_console is not None,
                              "ai_citations": bool(ai_citations)},
        "serp": {"engines": engines, "people_also_ask": paa, "related_searches": related},
        "own": {"positions": positions, "ranking_url": ranking_url,
                "search_console": search_console, "ai_feature_clicks": ai_feature_clicks},
        "competitors": competitors,
        "benchmark": benchmark,
        "gaps": gaps,
        "ai_citations": ai_citations,
        "missing_data": missing,
        "missing_data_map": md_map,
    }


def _gaps_index(store: Store, own: str, top_n: int,
                site_domain: str | None = None) -> dict[tuple[str, str], dict[str, Any]]:
    """Gap entries keyed by (keyword, country). Built without a country filter so every
    country keeps its own entry; each brief looks up the country it was built from."""
    return {(g["keyword"], g["country"]): g for g in keyword_gaps(store, own, top_n, site_domain=site_domain)}


def keyword_brief(store: Store, keyword: str, own_domain: str, top_n: int = 10,
                  country: str | None = None, site_domain: str | None = None) -> dict[str, Any]:
    """Research brief for one keyword. Keyword matching ignores case.
    With country given, only that country's SERP and benchmark are used."""
    own = domain_of(own_domain)
    return _build(store, keyword, own, top_n, _gaps_index(store, own, top_n, site_domain=site_domain),
                  country, site_domain=site_domain)


def canonical_json_bytes(payload: dict[str, Any]) -> bytes:
    """Canonical UTF-8 JSON bytes (keys sorted, compact separators) matching canonical_sha256."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def canonical_sha256(payload: dict[str, Any]) -> str:
    """SHA-256 hex digest of canonical JSON serialization (keys sorted, compact separators)."""
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def _brief_uri(domain: str, fname: str, out_dir: str) -> str:
    bucket = (os.getenv("GCS_BRIEF_BUCKET") or "").strip().strip("/")
    if bucket:
        return f"gs://{bucket}/{domain}/{fname}"
    return os.path.join(out_dir, fname)


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse HTTP redirects so GCS Bearer tokens are never forwarded to another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

    http_error_301 = urllib.request.HTTPRedirectHandler.http_error_302
    http_error_303 = urllib.request.HTTPRedirectHandler.http_error_302
    http_error_307 = urllib.request.HTTPRedirectHandler.http_error_302
    http_error_308 = urllib.request.HTTPRedirectHandler.http_error_302


_GCS_OPENER = urllib.request.build_opener(_NoRedirectHandler)
_DEFAULT_GCS_OPENER = _GCS_OPENER


def _maybe_upload_gcs(domain: str, fname: str, raw_bytes: bytes) -> bool:
    """Upload canonical brief bytes to gs://${GCS_BRIEF_BUCKET}/${domain}/${fname} when running in Cloud Run or GCS_BRIEF_UPLOAD=1."""
    bucket = (os.getenv("GCS_BRIEF_BUCKET") or "").strip().strip("/")
    if not bucket:
        return False
    enabled = os.getenv("GCS_BRIEF_UPLOAD", "").strip().lower() in ("1", "true", "yes") or bool(
        os.getenv("K_SERVICE") or os.getenv("CLOUD_RUN_JOB")
    )
    if not enabled:
        return False
    try:
        token = auth.google_access_token(["https://www.googleapis.com/auth/devstorage.read_write"])
        obj_name = urllib.parse.quote(f"{domain}/{fname}", safe="")
        url = f"https://storage.googleapis.com/upload/storage/v1/b/{urllib.parse.quote(bucket, safe='')}/o?uploadType=media&name={obj_name}"
        req = urllib.request.Request(
            url,
            data=raw_bytes,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        use_custom_opener = (
            _GCS_OPENER is not _DEFAULT_GCS_OPENER
            or getattr(_GCS_OPENER.open, "__func__", None) is not urllib.request.OpenerDirector.open
        )
        opener_cm = (
            _GCS_OPENER.open(req, timeout=20)
            if use_custom_opener
            else http.no_redirect_urlopen(req, timeout=20)
        )
        with opener_cm as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


def _missing_data_map(
    serp_present: bool,
    failed_engines: dict[str, str],
    measured: int,
    search_console: dict[str, Any] | None,
    ai_rows_present: bool,
    ai_citations: dict[str, Any],
) -> dict[str, str]:
    """Structured machine-readable missing_data map for Waterfall v4.8 L2/L3 columns."""
    out: dict[str, str] = {}
    if not serp_present:
        out["serp"] = "missing_snapshot"
    for engine, status in sorted(failed_engines.items()):
        out[f"serp.{engine}"] = status
    if measured == 0:
        out["competitor_pages"] = "not_measured"
    if search_console is None:
        out["search_console"] = "no_gsc_rows"
    if not ai_rows_present:
        out["gsc_generative_ai"] = "no_genai_rows"
    for unbound_engine in ("openai_web_search", "perplexity_sonar"):
        if unbound_engine not in ai_citations and not os.getenv(
            "OPENAI_API_KEY" if unbound_engine == "openai_web_search" else "PERPLEXITY_API_KEY"
        ):
            out[unbound_engine] = "provider_unbound"
    if not ai_citations:
        out["ai_citations"] = "no_ai_answers"
    return out


class _SiteScopedStore:
    """Thin Store proxy ensuring geo_2027_brief queries on serp_snapshots/ai_answers stay tenant-scoped."""

    def __init__(self, store: Store, site_domain: str):
        self._store = store
        self._sdom = site_domain

    def query(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        if self._sdom:
            if "FROM serp_snapshots WHERE keyword=? AND country=? AND status='ok'" in sql:
                sql = sql.replace(
                    "FROM serp_snapshots WHERE keyword=? AND country=? AND status='ok'",
                    "FROM serp_snapshots WHERE site_domain=? AND keyword=? AND country=? AND status='ok'",
                )
                params = (self._sdom, *params)
            elif "FROM ai_answers WHERE lower(query)=? AND status='ok'" in sql:
                sql = sql.replace(
                    "FROM ai_answers WHERE lower(query)=? AND status='ok'",
                    "FROM ai_answers WHERE site_domain=? AND lower(query)=? AND status='ok'",
                )
                params = (self._sdom, *params)
        return self._store.query(sql, params)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._store, name)


def export_briefs(store: Store, own_domain: str, out_dir: str, top_n: int = 10,
                  country: str | None = None, site_domain: str | None = None) -> dict[str, Any]:
    """Write one <slug>.json per keyword that has a SERP snapshot, plus index.json.

    Two keywords that give the same slug get '-2', '-3'... so no file is overwritten;
    index.json records the keyword next to each file name.
    A keyword with no successful SERP snapshot still gets a brief (serp: false, with the reason
    in missing_data) but is never counted as complete, and is counted in skipped_no_serp."""
    own = domain_of(own_domain)
    sdom = store.scope_domain(site_domain)
    if sdom:
        if country is None:
            keywords = [r["keyword"] for r in store.query(
                "SELECT DISTINCT keyword FROM serp_snapshots WHERE site_domain=? ORDER BY keyword", (sdom,))]
        else:
            keywords = [r["keyword"] for r in store.query(
                "SELECT DISTINCT keyword FROM serp_snapshots WHERE site_domain=? AND country=? ORDER BY keyword",
                (sdom, country))]
    elif country is None:
        keywords = [r["keyword"] for r in store.query(
            "SELECT DISTINCT keyword FROM serp_snapshots ORDER BY keyword")]
    else:
        keywords = [r["keyword"] for r in store.query(
            "SELECT DISTINCT keyword FROM serp_snapshots WHERE country=? ORDER BY keyword", (country,))]
    gaps_index = _gaps_index(store, own, top_n, site_domain=sdom or None)
    os.makedirs(out_dir, exist_ok=True)
    used: set[str] = {"index"}          # index.json must never be overwritten by a keyword file
    index: list[dict[str, Any]] = []
    complete = 0
    skipped_no_serp = 0
    for kw in keywords:
        base = slug(kw)
        name, n = base, 1
        while name in used:
            n += 1
            suffix = f"-{n}"
            name = base[:_SLUG_MAX - len(suffix)].rstrip("-") + suffix
        used.add(name)
        brief = _build(store, kw, own, top_n, gaps_index, country, site_domain=sdom or None)
        geo_store: Any = _SiteScopedStore(store, sdom) if sdom else store
        geo_packet = geo_2027_brief(geo_store, kw, own, country=brief["country"] or country or "gb", top_n=top_n)
        store.save_content_brief(own, kw, brief["country"] or country or "gb", name, brief, geo_packet)
        fname = f"{name}.json"
        raw_bytes = canonical_json_bytes(brief)
        digest = hashlib.sha256(raw_bytes).hexdigest()
        brief_path = _brief_uri(own, fname, out_dir)
        with open(os.path.join(out_dir, fname), "wb") as fh:
            fh.write(raw_bytes)
        uploaded = _maybe_upload_gcs(own, fname, raw_bytes)
        if brief_path.startswith("gs://") and not uploaded:
            brief_path = os.path.abspath(os.path.join(out_dir, fname))
        try:
            from . import langfuse_logger
            langfuse_logger.record_exported_brief(
                own,
                kw,
                brief,
                brief_path=brief_path,
                brief_sha256=digest,
                gcs_uploaded=bool(uploaded),
            )
        except Exception:
            pass
        index.append({"keyword": kw, "country": brief["country"], "file": fname,
                      "research_brief_path": brief_path, "research_brief_sha256": digest,
                      "gcs_uploaded": bool(uploaded),
                      "data_completeness": brief["data_completeness"]})
        if not brief["data_completeness"]["serp"]:
            skipped_no_serp += 1
        elif all(brief["data_completeness"].values()):
            complete += 1
    idx_bytes = json.dumps(index, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    with open(os.path.join(out_dir, "index.json"), "wb") as fh:
        fh.write(idx_bytes)
    _maybe_upload_gcs(own, "index.json", idx_bytes)
    return {"out_dir": out_dir, "briefs": len(index), "complete": complete,
            "skipped_no_serp": skipped_no_serp}
