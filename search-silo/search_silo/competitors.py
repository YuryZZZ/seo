"""Competitor research: collect SERPs, measure the pages that rank, store everything,
then report where the own site stands against the pages that actually rank."""
from __future__ import annotations

import json
import math
import statistics
import time
from collections import Counter, defaultdict
from typing import Any, Callable

from .page_audit import audit_url, domain_of
from .registry import Registry
from .store import AUDIT_COLS, Store

SLEEP: Callable[[float], None] = time.sleep
COMPARE = ["word_count", "h2_count", "h3_count", "images", "internal_links", "external_links",
           "tables", "lists", "videos"]


def research(store: Store, reg: Registry, keywords: list[str], own_domain: str,
             engines: list[str], country: str = "gb", lang: str = "en", top_n: int = 10,
             audit: bool = True, page_speed: bool = False, delay_s: float = 1.0,
             site_domain: str | None = None) -> dict[str, Any]:
    own_domain = domain_of(own_domain)
    store.add_keywords(keywords, country, "research", site_domain=site_domain)
    serp_status: Counter[str] = Counter()
    urls: dict[str, None] = {}
    for kw in keywords:
        for engine in engines:
            resp = reg.serp(kw, engine, count=top_n, country=country, lang=lang)
            store.save_serp(resp, country, site_domain=site_domain)
            serp_status[f"{engine}:{resp.status}"] += 1
            for it in resp.items:
                if it.url and (it.position <= top_n or domain_of(it.url) == own_domain):
                    urls[it.url] = None
    audits: Counter[str] = Counter()
    if audit:
        last_hit: dict[str, float] = {}
        for url in urls:
            if store.audited_recently(url):
                audits["cached"] += 1
                continue
            d = domain_of(url)
            if d in last_hit and delay_s:
                SLEEP(delay_s)
            last_hit[d] = time.time()
            result = audit_url(url)
            store.save_audit(result)
            audits[result["status"]] += 1
    speed: Counter[str] = Counter()
    if page_speed:
        for url in urls:
            try:
                store.save_page_speed(reg.psi.run(url))
                speed["ok"] += 1
            except Exception as exc:          # recorded, never invented
                speed[type(exc).__name__] += 1
    authority = "skipped"
    domains = sorted({domain_of(u) for u in urls} | {own_domain})
    if reg.opr.is_configured():
        try:
            for r in reg.opr.ranks(domains):
                store.save_domain_metric(r["domain"], "open_pagerank", "page_rank_decimal", r["page_rank_decimal"])
            authority = "ok"
        except Exception as exc:
            authority = f"error: {exc}"
    else:
        authority = "not_configured"
    return {"keywords": len(keywords), "engines": engines, "serp_status": dict(serp_status),
            "urls_found": len(urls), "domains_found": len(domains), "audits": dict(audits),
            "page_speed": dict(speed), "authority": authority}


def _latest_results(store: Store, country: str | None = None,
                    site_domain: str | None = None) -> list[dict[str, Any]]:
    """Result rows of the latest ok snapshot per (keyword, country, engine).
    With country given, only snapshots for that country are used."""
    ids = store.latest_snapshot_ids(site_domain=site_domain, country=country)
    if not ids:
        return []
    marks = ",".join("?" * len(ids))
    rows = store.query(
        f"SELECT s.keyword, s.engine, s.country, r.position, r.url, r.domain, r.title FROM serp_results r "
        f"JOIN serp_snapshots s ON s.id = r.snapshot_id WHERE s.id IN ({marks})", tuple(ids))
    if country is None:
        return rows
    return [r for r in rows if r["country"] == country]


def _safe_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError, OverflowError):
        return None
    return f if math.isfinite(f) else None


def _safe_metric(val: Any) -> int | float:
    if val is None or isinstance(val, bool):
        return 0
    if isinstance(val, int):
        try:
            f = float(val)
        except OverflowError:
            return 0
        return val if math.isfinite(f) else 0
    if isinstance(val, float):
        return val if math.isfinite(val) else 0
    f = _safe_float(val)
    return f if f is not None else 0


def _safe_str_list(val: Any) -> list[str]:
    if not isinstance(val, list):
        return []
    return [x for x in val if isinstance(x, str)]


def _safe_domain_of(val: Any) -> str:
    if not isinstance(val, str) or not val.strip():
        return ""
    try:
        return domain_of(val.strip())
    except (ValueError, TypeError):
        return ""


def _latest_audit(store: Store, url: str) -> dict[str, Any] | None:
    if not isinstance(url, str) or not url.strip():
        return None
    rows = store.query("SELECT data_json FROM page_audits WHERE url=? AND status='ok' ORDER BY id DESC LIMIT 1", (url,))
    if not rows:
        return None
    row = rows[0]
    raw = row.get("data_json") if isinstance(row, dict) else None
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, (str, bytes, bytearray)):
        return None
    if isinstance(raw, str) and not raw.strip():
        return None
    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def leaderboard(store: Store, own_domain: str, top_n: int = 10, country: str | None = None,
                site_domain: str | None = None) -> list[dict[str, Any]]:
    own_domain = _safe_domain_of(own_domain)
    agg: dict[str, dict[str, Any]] = defaultdict(lambda: {"positions": [], "keywords": set()})
    for r in _latest_results(store, country, site_domain=site_domain):
        pos_val = _safe_float(r.get("position"))
        if pos_val is not None and 0 < pos_val <= top_n and math.isfinite(1.0 / pos_val):
            agg[r["domain"]]["positions"].append(pos_val)
            agg[r["domain"]]["keywords"].add(r["keyword"])
    auth = {r["domain"]: r["value"] for r in store.query(
        "SELECT domain, value FROM domain_metrics WHERE source='open_pagerank' ORDER BY fetched_at")}
    refdom = {r["domain"]: r["value"] for r in store.query(
        "SELECT domain, value FROM domain_metrics WHERE source='dataforseo_backlinks' "
        "AND metric='referring_domains' ORDER BY fetched_at")}
    out = []
    for d, a in agg.items():
        pos = a["positions"]
        vis = sum(1.0 / p for p in pos)
        out.append({"domain": d, "is_own": d == own_domain, "keywords_ranked": len(a["keywords"]),
                    "appearances": len(pos), "top3": sum(1 for p in pos if p <= 3),
                    "avg_position": round(statistics.mean(pos), 2),
                    "visibility": round(vis, 3) if math.isfinite(vis) else 0.0,
                    "open_pagerank": auth.get(d), "referring_domains": refdom.get(d)})
    return sorted(out, key=lambda x: -x["visibility"])


def keyword_gaps(store: Store, own_domain: str, top_n: int = 10, country: str | None = None,
                 site_domain: str | None = None) -> list[dict[str, Any]]:
    """For each (keyword, country): where the own site ranks, what the ranking pages look like,
    and which measured attributes the own page falls short on. Countries are never merged:
    the same keyword researched for two countries gives two entries. With country given,
    only that country is used."""
    own_domain = _safe_domain_of(own_domain)
    by_kw: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in _latest_results(store, country, site_domain=site_domain):
        by_kw[(r["keyword"], r["country"])].append(r)
    report = []
    for (kw, ctry), rows in sorted(by_kw.items()):
        valid_rows: list[tuple[float, dict[str, Any]]] = []
        for r in rows:
            pos_val = _safe_float(r.get("position"))
            if pos_val is not None and pos_val > 0:
                valid_rows.append((pos_val, r))
        own_rows = [(p, r) for p, r in valid_rows if r["domain"] == own_domain]
        own_pos = {r["engine"]: r["position"] for _, r in sorted(own_rows, key=lambda x: -x[0])}
        comp_urls = list(dict.fromkeys(r["url"] for p, r in sorted(valid_rows, key=lambda x: x[0])
                                       if r["domain"] != own_domain and p <= top_n))
        comp = [a for a in (_latest_audit(store, u) for u in comp_urls) if a]
        entry: dict[str, Any] = {"keyword": kw, "country": ctry, "own_positions": own_pos,
                                 "competitor_pages_measured": len(comp), "benchmark": {}, "gaps": []}
        if not comp:
            entry["note"] = "no competitor pages measured yet"
            report.append(entry)
            continue
        bench = {m: statistics.median([_safe_metric(a.get(m)) for a in comp]) for m in COMPARE}
        schema_freq = Counter(t for a in comp for t in _safe_str_list(a.get("schema_types")))
        common_schema = sorted(t for t, n in schema_freq.items() if n / len(comp) >= 0.5)
        bench.update({"common_schema_types": common_schema,
                      "share_with_author": round(sum(1 for a in comp if a.get("has_author")) / len(comp), 2),
                      "share_with_dates": round(sum(1 for a in comp if a.get("date_modified") or a.get("date_published")) / len(comp), 2)})
        entry["benchmark"] = bench
        own_url = min(own_rows, key=lambda x: x[0])[1]["url"] if own_rows else None
        own = _latest_audit(store, own_url) if own_url else None
        if not own_rows:
            entry["gaps"].append({"issue": "not_ranking", "detail": f"own site absent from top {top_n} on every engine checked"})
        if own:
            entry["own_url"] = own_url
            for m in COMPARE:
                own_val = _safe_metric(own.get(m))
                if bench[m] and own_val < 0.8 * bench[m]:
                    entry["gaps"].append({"issue": m, "own": own_val, "competitor_median": bench[m]})
            own_schemas = _safe_str_list(own.get("schema_types"))
            missing = [t for t in common_schema if t not in own_schemas]
            if missing:
                entry["gaps"].append({"issue": "schema_types_missing", "detail": missing})
            if bench["share_with_author"] >= 0.5 and not own.get("has_author"):
                entry["gaps"].append({"issue": "no_author_markup"})
        elif own_rows:
            entry["note"] = "own page ranks but has not been measured"
        report.append(entry)
    return report


def full_report(store: Store, own_domain: str, top_n: int = 10, country: str | None = None,
                site_domain: str | None = None) -> dict[str, Any]:
    board = leaderboard(store, own_domain, top_n, country, site_domain=site_domain)
    return {"own_domain": _safe_domain_of(own_domain), "top_n": top_n, "country": country,
            "data_caveat": ("Benchmarks describe pages that rank; matching them does not by itself "
                            "produce a ranking. Link authority and real-user signals are not in page audits."),
            "leaderboard": board[:50],
            "keyword_gaps": keyword_gaps(store, own_domain, top_n, country, site_domain=site_domain)}


def fetch_backlinks(store: Store, reg: Registry, own_domain: str, top: int = 20,
                    site_domain: str | None = None) -> dict[str, Any]:
    """Real backlink totals for the own site and the top competing domains on the leaderboard."""
    own = _safe_domain_of(own_domain)
    domains = list(dict.fromkeys([own] + [r["domain"] for r in leaderboard(store, own, site_domain=site_domain)[:top]]))
    out = reg.backlinks.summaries(domains)
    results = out.get("results") if isinstance(out, dict) else []
    saved = 0
    for r in results or []:
        if not isinstance(r, dict) or not r.get("domain"):
            continue
        saved += 1
        for metric in ("backlinks", "referring_domains", "referring_main_domains", "rank", "spam_score"):
            val = _safe_float(r.get(metric))
            if val is not None:
                store.save_domain_metric(r["domain"], "dataforseo_backlinks", metric, val)
    failed = out.get("failed", []) if isinstance(out, dict) else []
    return {"domains_requested": len(domains), "saved": saved, "failed": failed}


def fetch_volumes(store: Store, reg: Registry, keywords: list[str] | None = None,
                  country: str = "gb", language: str = "en",
                  site_domain: str | None = None) -> dict[str, Any]:
    """Real monthly search volumes for the given keywords (default: every keyword in the DB)."""
    prov = reg.volume_provider()
    if prov is None:
        return {"status": "not_configured",
                "detail": "set Google Ads (GOOGLE_ADS_DEVELOPER_TOKEN, GOOGLE_ADS_CUSTOMER_ID) or DataForSEO credentials"}
    raw = keywords or store.all_keywords(country, site_domain=site_domain)
    # De-duplicate on the cleaned, lower-cased form so counts match what is stored.
    kws = list(dict.fromkeys(" ".join(str(k).split()).lower() for k in raw if str(k).strip()))
    if not kws:
        return {"status": "skipped", "detail": "no keywords"}
    rows = prov.volumes(kws, country=country, language=language)
    store.save_volumes(rows, country, site_domain=site_domain)
    covered = {" ".join(str(r["keyword"]).split()).lower() for r in rows} & set(kws)
    return {"status": "ok", "source": prov.name, "requested": len(kws), "returned": len(covered),
            "without_volume_data": max(0, len(kws) - len(covered))}


def fetch_serp_features(store: Store, reg: Registry, keywords: list[str], own_domain: str,
                        country: str = "gb", lang: str = "en",
                        site_domain: str | None = None) -> dict[str, Any]:
    """Per keyword: does Google show an AI Overview, who does it cite, who holds the featured snippet."""
    done = errors = with_ai = own_cited = 0
    for kw in keywords:
        try:
            f = reg.features.features(kw, own_domain=own_domain, country=country, lang=lang)
        except Exception as exc:
            errors += 1
            last_error = f"{type(exc).__name__}: {exc}"[:300]
            if type(exc).__name__ == "NotConfigured":
                return {"status": "not_configured", "detail": str(exc)}
            continue
        store.save_serp_features(f, country, site_domain=site_domain)
        done += 1
        with_ai += int(bool(f["ai_overview"]["present"]))
        own_cited += int(bool(f["ai_overview"].get("own_cited")))
    out = {"status": "ok" if done else "error", "keywords": len(keywords), "checked": done, "errors": errors,
           "with_ai_overview": with_ai, "own_cited_in_ai_overview": own_cited}
    if errors:
        out["last_error"] = last_error
    return out
