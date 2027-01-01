"""PostgreSQL & SQLite idempotent seeder for Costs & Contracts full Silo SEO pack
(281 pages, 25,000 keywords, 377 SERPs, 358 AI answers, 2,868 competitor audits + 201 dev audits).

Usage (inside Cloud Run Job or locally with SEARCH_SILO_DB set):
  python -m search_silo.seed_pack --force
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import re
from pathlib import Path
from typing import Any

from . import competitors as silo_competitors
from . import export_brief, geo_2027
from .models import SerpItem, SerpResponse, utcnow
from .page_audit import domain_of
from .store import AUDIT_COLS, Store

PRIMARY_DOMAIN = "costsandcontracts.co.uk"
LEGACY_DOMAIN = "costs-and-contracts-30591337479.europe-west2.run.app"
BRAND_NAME = "Costs & Contracts"
COUNTRY = "gb"
_SLUG_RE = re.compile(r"[^a-z0-9]+")
DEFAULT_BUNDLE = Path(__file__).resolve().parent / "seed_data" / "costs_contracts_seed_bundle.json.gz"


def _slug(text: str) -> str:
    return _SLUG_RE.sub("-", (text or "").strip().lower()).strip("-")[:80] or "topic"


def _safe_domain(url: str) -> str:
    try:
        return domain_of(url)
    except Exception:
        return ""


def _bulk_save_audits(store: Store, audits: list[dict[str, Any]]) -> int:
    if not audits:
        return 0
    cols = [
        "url", "domain", "status", "status_code", *AUDIT_COLS, "has_author", "has_open_graph",
        "schema_types_json", "date_published", "date_modified", "data_json", "fetched_at",
    ]
    now = utcnow()
    rows = [
        (
            a.get("url"),
            a.get("domain"),
            a.get("status"),
            a.get("status_code"),
            *[a.get(c) for c in AUDIT_COLS],
            None if "has_author" not in a else int(bool(a["has_author"])),
            None if "has_open_graph" not in a else int(bool(a["has_open_graph"])),
            json.dumps(a.get("schema_types", []), allow_nan=False),
            a.get("date_published"),
            a.get("date_modified"),
            json.dumps(a, allow_nan=False),
            now,
        )
        for a in audits
        if isinstance(a, dict) and a.get("url")
    ]
    sql = f"INSERT INTO page_audits ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})"
    # Insert in chunks of 500 for fast PostgreSQL/SQLite throughput
    for i in range(0, len(rows), 500):
        store._execmany(sql, rows[i : i + 500])
    store.db.commit()
    return len(rows)


def seed_database(dsn: str, bundle_path: Path = DEFAULT_BUNDLE, *, force: bool = False) -> dict[str, Any]:
    if not bundle_path.exists():
        raise FileNotFoundError(f"Seed bundle not found: {bundle_path}")
    with gzip.open(bundle_path, "rt", encoding="utf-8") as fh:
        bundle = json.load(fh)

    pack = bundle["pack"]
    comp_master = bundle["comp_master"]
    full_kw_universe = bundle["full_kw_universe"]
    payload_by_url = bundle["payload_by_url"]

    primary_keywords = [
        p["primary_keyword"]
        for sh in pack.get("shards") or []
        for p in sh.get("pages") or []
        if p.get("primary_keyword")
    ]
    universe_keywords = [
        str(k.get("keyword") or "").strip()
        for k in (full_kw_universe.get("keywords") or [])
        if k.get("keyword")
    ]
    all_keywords = list(dict.fromkeys([*primary_keywords, *universe_keywords]))

    stats: dict[str, Any] = {}
    for dom in (PRIMARY_DOMAIN, LEGACY_DOMAIN):
        store = Store(dsn, site_domain=dom)
        try:
            existing_briefs = store.list_content_briefs(dom, country=COUNTRY)
            existing_lb = silo_competitors.leaderboard(store, dom, top_n=1000, country=COUNTRY, site_domain=dom)
            if (
                not force
                and len(existing_briefs) >= pack["summary"]["total_pages"]
                and store.latest_silo_map(dom)
                and len(existing_lb) >= 500
            ):
                stats[dom] = {
                    "status": "already_populated",
                    "briefs_count": len(existing_briefs),
                    "leaderboard_domains": len(existing_lb),
                }
                continue

            if force:
                # Delete only rows scoped to this site_domain (never wipe other sites in shared Postgres!)
                store._exec(
                    "DELETE FROM serp_results WHERE snapshot_id IN (SELECT id FROM serp_snapshots WHERE site_domain=?)",
                    (dom,),
                )
                store._exec("DELETE FROM serp_snapshots WHERE site_domain=?", (dom,))
                store._exec(
                    "DELETE FROM ai_citations WHERE answer_id IN (SELECT id FROM ai_answers WHERE site_domain=?)",
                    (dom,),
                )
                store._exec("DELETE FROM ai_answers WHERE site_domain=?", (dom,))
                store._exec("DELETE FROM keywords WHERE site_domain=?", (dom,))
                store.db.commit()

            # Save audits only once on PRIMARY_DOMAIN (page_audits is shared by URL across domains in Postgres)
            comp_audits_saved = 0
            if dom == PRIMARY_DOMAIN or not store.is_postgres:
                if force and not store.is_postgres:
                    store._exec("DELETE FROM page_audits")
                    store.db.commit()
                _bulk_save_audits(store, pack.get("live_page_audits") or [])
                comp_audits_saved = _bulk_save_audits(store, comp_master.get("competitor_page_audits") or [])

            serp_saved = 0
            for snap in comp_master.get("serp_snapshots") or []:
                items = [
                    SerpItem(
                        position=int(it.get("position") or idx),
                        title=str(it.get("title") or "")[:300],
                        url=str(it.get("url") or "").strip(),
                        snippet=str(it.get("snippet") or "")[:500],
                    )
                    for idx, it in enumerate(snap.get("items") or [], 1)
                    if str(it.get("url") or "").strip()
                ]
                if not items:
                    continue
                resp = SerpResponse(
                    engine=str(snap.get("engine") or "brave"),
                    provider=str(snap.get("provider") or "brave_web_search"),
                    query=str(snap.get("keyword") or "").strip(),
                    status="ok",
                    items=items,
                    extras={
                        "people_also_ask": snap.get("people_also_ask") or [],
                        "related_searches": snap.get("related_searches") or [],
                    },
                )
                store.save_serp(resp, country=str(snap.get("country") or COUNTRY), site_domain=dom)
                serp_saved += 1

            ai_saved = 0
            for ai in comp_master.get("ai_answers") or []:
                cits = [str(u).strip() for u in (ai.get("citations") or []) if str(u).strip()]
                doms = [str(d).strip().lower() for d in (ai.get("cited_domains") or []) if str(d).strip()]
                if not doms:
                    doms = [_safe_domain(u) for u in cits]
                if not cits and doms:
                    cits = [f"https://{d}/" for d in doms]
                store.save_ai_answer(
                    query=str(ai.get("query") or "").strip(),
                    engine=str(ai.get("engine") or "google_ai_search"),
                    provider=str(ai.get("provider") or "search_web"),
                    status=str(ai.get("status") or "ok"),
                    answer=str(ai.get("answer") or "")[:4000],
                    citations=cits,
                    own_domain=dom,
                    domains=doms if len(doms) == len(cits) else None,
                    site_domain=dom,
                )
                ai_saved += 1

            # Register all 25,000+ keywords in chunks
            for i in range(0, len(all_keywords), 2000):
                store.add_keywords(all_keywords[i : i + 2000], country=COUNTRY, source="full_keyword_universe", site_domain=dom)

            silo_map_copy = json.loads(json.dumps(pack["silo_map"], allow_nan=False))
            silo_map_copy["site"]["own_domain"] = dom
            map_id = store.save_silo_map(dom, BRAND_NAME, COUNTRY, silo_map_copy)

            gaps_idx = export_brief._gaps_index(store, dom, 1000, site_domain=dom)
            briefs_saved = 0
            for sh in pack.get("shards") or []:
                for p in sh.get("pages") or []:
                    kw = p["primary_keyword"]
                    kw_slug = _slug(kw)
                    pl = payload_by_url.get(p["url_path"]) or {}
                    rb = dict(pl.get("research_brief") or {})
                    base_brief = export_brief._build(store, kw, dom, 1000, gaps_idx, country=COUNTRY, site_domain=dom)
                    real_serp = base_brief.get("serp") or {}
                    real_comps = base_brief.get("competitors") or []
                    real_bm = base_brief.get("benchmark") or {}
                    real_gaps = base_brief.get("gaps") or []
                    real_ai = base_brief.get("ai_citations") or {}

                    enriched_brief = {
                        **base_brief,
                        **rb,
                        "schema_version": "4.8",
                        "site_domain": dom,
                        "keyword": kw,
                        "serp": real_serp,
                        "competitors": real_comps if real_comps else (rb.get("competitors") or []),
                        "silo_competitors_all": rb.get("competitors") or [],
                        "benchmark": real_bm if real_bm else (rb.get("measured_benchmark") or {}),
                        "gaps": real_gaps if real_gaps else (rb.get("competitor_gaps") or []),
                        "ai_citations": real_ai,
                        "data_completeness": {
                            **(base_brief.get("data_completeness") or {}),
                            "serp": bool((real_serp.get("engines") or {}) or rb.get("data_completeness", {}).get("serp")),
                            "competitor_pages": bool(real_comps or rb.get("competitors")),
                            "owned_metrics": bool((base_brief.get("data_completeness") or {}).get("owned_metrics")),
                            "ai_citations": bool(real_ai or (base_brief.get("data_completeness") or {}).get("ai_citations")),
                            "first_party_dev_audit": p.get("dev_status") == "live_unpublished_dev",
                        },
                        "waterfall_ready_payload": {
                            "keyword": pl.get("keyword") or kw,
                            "location": pl.get("location") or "United Kingdom",
                            "site_base_url": pl.get("site_base_url") or "https://www.costsandcontracts.co.uk",
                            "content_type_profile": pl.get("content_type_profile") or "main_service_page",
                            "overall_site_description": pl.get("overall_site_description") or "",
                            "page_topics_and_outcome": pl.get("page_topics_and_outcome") or "",
                            "first_party_evidence": pl.get("first_party_evidence") or [],
                        },
                    }
                    geo_base = geo_2027.geo_2027_brief(store, kw, dom, country=COUNTRY, top_n=1000)
                    geo_packet = {
                        **geo_base,
                        "standard": "geo-2027-v1",
                        "query_fanout_lattice": p.get("ai_query_fanout") or [],
                        "bluf_answer_first": p.get("bluf_answer_first") or "",
                        "uk_statutory_and_contract_anchors": p.get("uk_statutory_and_contract_anchors") or [],
                        "target_jsonld_types": p.get("target_jsonld_types") or [],
                        "information_gain_hooks": p.get("information_gain_hooks") or [],
                        "site_state": "unpublished_under_development",
                    }
                    store.save_content_brief(dom, kw, COUNTRY, kw_slug, enriched_brief, geo_packet)
                    briefs_saved += 1

            lb_final = silo_competitors.leaderboard(store, dom, top_n=1000, country=COUNTRY, site_domain=dom)
            run_id = store.record_run(
                "cloud_seed_ingest",
                {
                    "silo_map_db_id": map_id,
                    "keywords_registered": len(all_keywords),
                    "briefs_saved": briefs_saved,
                    "serp_snapshots_saved": serp_saved,
                    "ai_answers_saved": ai_saved,
                    "competitor_audits_saved": comp_audits_saved,
                    "leaderboard_domains": len(lb_final),
                },
                site_domain=dom,
            )
            stats[dom] = {
                "status": "ingested",
                "run_id": run_id,
                "silo_map_db_id": map_id,
                "keywords_registered": len(all_keywords),
                "briefs_saved": briefs_saved,
                "serp_snapshots_saved": serp_saved,
                "ai_answers_saved": ai_saved,
                "competitor_audits_saved": comp_audits_saved,
                "leaderboard_domains": len(lb_final),
            }
        finally:
            store.close()
    return {"status": "ok", "domains": stats}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed Costs & Contracts full Silo research into SEARCH_SILO_DB.")
    parser.add_argument("--bundle", default=str(DEFAULT_BUNDLE), help="Path to gzipped seed bundle JSON")
    parser.add_argument("--force", action="store_true", help="Force re-ingest even if DB already populated")
    args = parser.parse_args(argv)
    dsn = (os.getenv("SEARCH_SILO_DB") or "").strip()
    if not dsn:
        raise SystemExit("SEARCH_SILO_DB env var is required")
    res = seed_database(dsn, Path(args.bundle), force=args.force)
    print(json.dumps(res, indent=2, allow_nan=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
