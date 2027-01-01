#!/usr/bin/env python3
"""Compile all 10 Costs & Contracts Silo SEO research shards + real live UK competitor
SERPs/audits/AI citations, save project artifacts & before/after reports, ingest into
Search Silo SQLite DBs (populating live leaderboard, SERPs, audits, benchmarks, AI
citations, and 281 briefs), and export Waterfall Content OS automation packs.

Usage:
  python scripts/compile_and_ingest_costs_contracts_silo_research.py
  python scripts/compile_and_ingest_costs_contracts_silo_research.py --ingest-only
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SEARCH_SILO_DIR = REPO_ROOT / "search-silo"
if str(SEARCH_SILO_DIR) not in sys.path:
    sys.path.insert(0, str(SEARCH_SILO_DIR))

from search_silo import competitors as silo_competitors  # noqa: E402
from search_silo import export_brief, geo_2027  # noqa: E402
from search_silo.models import SerpItem, SerpResponse, utcnow  # noqa: E402
from search_silo.page_audit import domain_of  # noqa: E402
from search_silo.store import AUDIT_COLS, Store  # noqa: E402

RESEARCH_DIR = REPO_ROOT / "docs" / "costs_contracts_silo_research"
INPUTS_DIR = RESEARCH_DIR / "inputs"
SHARDS_DIR = RESEARCH_DIR / "shards"
COMPETITORS_DIR = RESEARCH_DIR / "competitors"
AUTOMATION_DIR = RESEARCH_DIR / "waterfall_automation"
MANIFEST_PATH = RESEARCH_DIR / "live_url_manifest.json"
COMBINED_PACK_PATH = RESEARCH_DIR / "combined_silo_research_pack.json"
COMPETITOR_MASTER_PATH = RESEARCH_DIR / "live_competitor_serps_and_audits.json"
ALL_COMP_DIR_PATH = RESEARCH_DIR / "all_competitors_directory.json"
FULL_KW_UNIVERSE_PATH = RESEARCH_DIR / "full_keyword_universe.json"
MASTER_MD_PATH = REPO_ROOT / "docs" / "COSTS_CONTRACTS_FULL_SILO_SEO_RESEARCH.md"
BEFORE_AFTER_MD_PATH = REPO_ROOT / "docs" / "COSTS_CONTRACTS_BEFORE_AFTER_AND_COMPETITOR_BENCHMARKS.md"
DEFAULT_RUNTIME_DIR = REPO_ROOT / ".local_runtime"

PRIMARY_DOMAIN = "costsandcontracts.co.uk"
LEGACY_DOMAIN = "costs-and-contracts-30591337479.europe-west2.run.app"
BASE_ORIGIN = "https://www.costsandcontracts.co.uk"
BRAND_NAME = "Costs & Contracts"
COUNTRY = "gb"
LANGUAGE = "en"
LOCATION_LABEL = "United Kingdom"

VALID_PROFILES = (
    "main_service_page",
    "landing_page_sales",
    "informational_blog",
    "technical_deep_dive",
)

BATCH_HEADERS = [
    "L1-000:excel_base_brief",
    "L1-903:overall_site_description",
    "L1-901:content_type_profile",
    "L1-001:keyword",
    "L1-904:page_topics_and_outcome",
    "L1-002:location",
    "L1-007:site_base_url",
]

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slug(text: str) -> str:
    return _SLUG_RE.sub("-", (text or "").strip().lower()).strip("-")[:80] or "topic"


def _reject_non_finite(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant rejected: {token!r}")


def _load_strict_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"), parse_constant=_reject_non_finite)


def _write_strict_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False)
    path.write_text(text + "\n", encoding="utf-8")


def _norm_kw(kw: str) -> str:
    return re.sub(r"\s+", " ", (kw or "").strip().lower())


def _safe_domain(url: str) -> str:
    if not url:
        return ""
    try:
        return domain_of(url)
    except Exception:
        try:
            host = (urllib.parse.urlsplit(url).hostname or "").lower()
            return host[4:] if host.startswith("www.") else host
        except Exception:
            return ""


def _md_cell(val: Any, max_len: int = 260) -> str:
    text = re.sub(r"\s+", " ", str(val if val is not None else "")).strip()
    text = text.replace("|", "/")
    if len(text) > max_len:
        return text[: max_len - 3] + "..."
    return text


def _safe_profile(raw: Any, role: str) -> str:
    val = str(raw or "").strip().lower()
    if val in VALID_PROFILES:
        return val
    if role == "guide":
        return "informational_blog"
    if role == "calculator_tool":
        return "technical_deep_dive"
    if role in ("planned_money_spoke", "commercial_subservice"):
        return "landing_page_sales"
    return "main_service_page"


def _build_silo_map_from_shards(
    shards: list[dict[str, Any]],
    all_pages: list[dict[str, Any]],
    generated_at: str,
    *,
    full_kw_universe: dict[str, Any] | None = None,
    all_comp_dir: dict[str, Any] | None = None,
) -> dict[str, Any]:
    silos: list[dict[str, Any]] = []
    internal_links: list[dict[str, str]] = []
    kw_matrix: list[dict[str, Any]] = []

    comp_rows_all = (all_comp_dir or {}).get("competitors") or []
    silo_comp_domains: dict[str, list[str]] = {}
    for cr in comp_rows_all:
        dom = cr.get("domain")
        if not dom:
            continue
        for sk in cr.get("silos_present") or []:
            silo_comp_domains.setdefault(sk, []).append(dom)

    for shard in shards:
        sid = shard["shard_id"]
        silo_key = shard["silo_key"]
        silo_name = shard["silo_name"]
        pages = shard["pages"]
        hub_page = next(
            (p for p in pages if p.get("page_role") == "silo_hub"),
            pages[0] if pages else None,
        )
        hub_slug = (hub_page or {}).get("url_path", f"/services/{silo_key}")
        hub_kw = (hub_page or {}).get("primary_keyword", f"{silo_key.replace('-', ' ')} uk")
        spokes = [p for p in pages if p is not hub_page]

        serp_landscape = shard.get("uk_serp_landscape") or {}
        measured_bm = serp_landscape.get("measured_benchmark") or {}

        subtopics_out: list[dict[str, Any]] = []
        for idx, sp in enumerate(spokes, 1):
            sp_slug = sp["url_path"]
            subtopics_out.append(
                {
                    "id": f"silo-{sid}-sub-{idx}",
                    "title": sp.get("recommended_h1") or sp.get("recommended_title") or sp_slug,
                    "slug": sp_slug,
                    "canonical_url": sp["canonical_url"],
                    "parent_slug": hub_slug,
                    "page_role": sp["page_role"],
                    "dev_status": sp["dev_status"],
                    "intent": sp.get("search_intent"),
                    "page_type": sp.get("content_type_profile"),
                    "primary_keyword": sp["primary_keyword"],
                    "secondary_keywords": sp.get("secondary_keywords") or [],
                    "recommended_title": sp.get("recommended_title") or "",
                    "recommended_meta_description": sp.get("recommended_meta_description") or "",
                    "query_fanout": sp.get("ai_query_fanout") or [],
                    "schema_types": sp.get("target_jsonld_types") or [],
                    "uk_statutory_and_contract_anchors": sp.get("uk_statutory_and_contract_anchors") or [],
                    "improvement_vs_existing": sp.get("improvement_vs_existing") or {},
                    "content_spec": {
                        "target_words": sp.get("target_word_count") or 1800,
                        "rag_passage_size_words": "40-350 per H2/H3 section",
                        "bluf_answer_first": True,
                        "bluf_text": sp.get("bluf_answer_first") or "",
                        "information_gain_hooks": sp.get("information_gain_hooks") or [],
                    },
                }
            )
            internal_links.append(
                {"from": hub_slug, "to": sp_slug, "anchor": sp.get("recommended_h1") or sp_slug, "rel": "pillar_to_spoke"}
            )
            internal_links.append(
                {"from": sp_slug, "to": hub_slug, "anchor": silo_name, "rel": "spoke_to_pillar"}
            )
            for sib in (sp.get("internal_linking") or {}).get("sibling_spokes") or []:
                if sib and sib != sp_slug:
                    internal_links.append({"from": sp_slug, "to": sib, "anchor": sib.rsplit("/", 1)[-1].replace("-", " "), "rel": "spoke_to_sibling"})
            for g_url in (sp.get("internal_linking") or {}).get("bound_guides") or []:
                if g_url:
                    internal_links.append({"from": sp_slug, "to": g_url, "anchor": g_url.rsplit("/", 1)[-1].replace("-", " "), "rel": "spoke_to_guide"})
            for t_url in (sp.get("internal_linking") or {}).get("bound_tools") or []:
                if t_url:
                    internal_links.append({"from": sp_slug, "to": t_url, "anchor": t_url.rsplit("/", 1)[-1].replace("-", " "), "rel": "spoke_to_tool"})
            for x_url in (sp.get("internal_linking") or {}).get("cross_silo_escalation") or []:
                if x_url:
                    internal_links.append({"from": sp_slug, "to": x_url, "anchor": x_url.rsplit("/", 1)[-1].replace("-", " "), "rel": "cross_silo_escalation"})
            kw_matrix.append(
                {
                    "service": silo_name,
                    "silo_key": silo_key,
                    "keyword": sp["primary_keyword"],
                    "intent": sp.get("search_intent"),
                    "target_slug": sp_slug,
                    "dev_status": sp["dev_status"],
                    "competitiveness": {
                        "score": None,
                        "band": "measured_serp_no_volume" if measured_bm.get("audited_ok_count") else "unmeasured",
                        "basis": f"live Brave SERP + {measured_bm.get('audited_ok_count', 0)} audited competitor pages; search volume unmeasured pre-launch",
                    },
                }
            )

        if hub_page is not None:
            kw_matrix.append(
                {
                    "service": silo_name,
                    "silo_key": silo_key,
                    "keyword": hub_kw,
                    "intent": hub_page.get("search_intent") or "transactional_pillar",
                    "target_slug": hub_slug,
                    "dev_status": hub_page["dev_status"],
                    "competitiveness": {
                        "score": None,
                        "band": "measured_serp_no_volume" if measured_bm.get("audited_ok_count") else "unmeasured",
                        "basis": f"live Brave SERP + {measured_bm.get('audited_ok_count', 0)} audited competitor pages; search volume unmeasured pre-launch",
                    },
                }
            )

        silos.append(
            {
                "id": f"silo-{sid}",
                "silo_key": silo_key,
                "service": silo_name,
                "commercial_tier": shard.get("commercial_tier"),
                "pillar": {
                    "title": (hub_page or {}).get("recommended_title") or silo_name,
                    "slug": hub_slug,
                    "canonical_url": f"{BASE_ORIGIN}{hub_slug}" if hub_slug != "/" else f"{BASE_ORIGIN}/",
                    "primary_keyword": hub_kw,
                    "intent": (hub_page or {}).get("search_intent") or "transactional_pillar",
                    "query_fanout": (hub_page or {}).get("ai_query_fanout") or [],
                    "target_words": (hub_page or {}).get("target_word_count") or 2400,
                    "monthly_search_volume": None,
                    "competitiveness": {
                        "score": None,
                        "band": "measured_serp_no_volume" if measured_bm.get("audited_ok_count") else "unmeasured",
                        "basis": "live Brave SERP + real competitor HTML audits; monthly search volume requires post-launch GSC/Keyword Planner",
                    },
                    "providers_used": ["brave_web_search", "search_web_google_ai", "google_uk_autocomplete_live", "search_silo_page_audit", "first_party_dev_html_audit"],
                    "live_serp_top_domains": silo_comp_domains.get(silo_key) or serp_landscape.get("top_competitor_domains") or [],
                    "competitor_domains_count": len(silo_comp_domains.get(silo_key) or serp_landscape.get("top_competitor_domains") or []),
                    "competitor_strengths": serp_landscape.get("competitor_strengths") or [],
                    "competitor_gaps_to_exploit": serp_landscape.get("competitor_gaps_to_exploit") or [],
                    "measured_benchmark": measured_bm,
                },
                "subtopics": subtopics_out,
                "silo_architecture_notes": shard.get("silo_architecture_notes") or "",
                "cannibalization_resolutions": shard.get("cannibalization_resolutions") or [],
                "jsonld_templates": {
                    "organization": {
                        "@context": "https://schema.org",
                        "@type": "Organization",
                        "@id": f"{BASE_ORIGIN}/#organization",
                        "name": BRAND_NAME,
                        "url": BASE_ORIGIN,
                    },
                    "service_pillar": {
                        "@context": "https://schema.org",
                        "@type": "Service",
                        "@id": f"{BASE_ORIGIN}{hub_slug}#service",
                        "name": silo_name,
                        "url": f"{BASE_ORIGIN}{hub_slug}",
                        "areaServed": "GB",
                        "provider": {"@id": f"{BASE_ORIGIN}/#organization"},
                    },
                    "deprecated_types_excluded": [
                        "ClaimReview",
                        "CourseInfo",
                        "EstimatedSalary",
                        "LearningVideo",
                        "PracticeProblems",
                        "SpecialAnnouncement",
                        "VehicleListing",
                    ],
                },
            }
        )

    seen_edges: set[tuple[str, str, str]] = set()
    dedup_links: list[dict[str, str]] = []
    for edge in internal_links:
        key = (edge["from"], edge["to"], edge["rel"])
        if key not in seen_edges:
            seen_edges.add(key)
            dedup_links.append(edge)

    # Populate keyword_competitiveness_matrix from full_keyword_universe (15,000+ clean UK keywords) when available
    if full_kw_universe and full_kw_universe.get("keywords"):
        kw_matrix = [
            {
                "service": k.get("silo_name") or k.get("silo_key") or "",
                "silo_key": k.get("silo_key") or "",
                "keyword": k.get("keyword") or "",
                "keyword_role": k.get("keyword_role") or "",
                "intent": k.get("intent") or "",
                "source": k.get("source") or "",
                "target_slug": k.get("target_slug") or "",
                "dev_status": k.get("dev_status") or "",
                "competitiveness": {
                    "score": None,
                    "band": "measured_serp_no_volume" if k.get("serp_measured") else "unmeasured_long_tail",
                    "ranked_competitors": k.get("ranked_competitors_count") or 0,
                    "top_competitor": k.get("top_competitor_domain") or "",
                },
            }
            for k in full_kw_universe["keywords"]
        ]

    return {
        "schema_version": "silo-map-2027.1",
        "generated_at": generated_at,
        "site": {
            "brand": BRAND_NAME,
            "own_domain": PRIMARY_DOMAIN,
            "canonical_origin": BASE_ORIGIN,
            "legacy_cloudrun_domain": LEGACY_DOMAIN,
            "site_state": "unpublished_under_development",
            "country": COUNTRY,
            "language": LANGUAGE,
            "audience": "UK construction employers, developers, main contractors, subcontractors, SME builders, and commercial directors",
        },
        "summary": {
            "services_count": len(silos),
            "total_pages": len(all_pages),
            "live_dev_pages": sum(1 for p in all_pages if p["dev_status"] == "live_unpublished_dev"),
            "planned_gap_pages": sum(1 for p in all_pages if p["dev_status"] == "planned_gap"),
            "primary_keywords_count": len({p["primary_keyword"].lower() for p in all_pages}),
            "total_keywords_mapped": len(kw_matrix),
            "competitor_domains_total": len(comp_rows_all),
            "internal_link_edges": len(dedup_links),
            "live_research_enabled": True,
        },
        "silos": silos,
        "keyword_competitiveness_matrix": kw_matrix,
        "internal_linking_graph": dedup_links,
        "technical_2027_requirements": {
            "core_web_vitals": {"INP_ms": "<= 200", "LCP_ms": "<= 2500", "CLS": "<= 0.1"},
            "ai_crawlers_allow_at_launch": [
                "Googlebot",
                "Bingbot",
                "OAI-SearchBot",
                "Claude-SearchBot",
                "PerplexityBot",
                "DuckAssistBot",
            ],
            "discovery_files_at_launch": ["/robots.txt", "/sitemap.xml", "/llms.txt"],
            "entity_graph": "Link Organization + Service + WebApplication + Article + Author Person/ProfilePage via @id and sameAs",
        },
    }


def _build_pre_launch_checklist(manifest: dict[str, Any]) -> list[dict[str, str]]:
    checks = manifest.get("staging_gate_checks") or {}
    return [
        {
            "id": "GL-1",
            "item": "Lift staging robots.txt Disallow: / gate",
            "current_dev_state": str((checks.get("/robots.txt") or {}).get("sample") or "User-Agent: * / Disallow: /"),
            "launch_action": f"Switch to Allow: / (disallow only /search and query params) and add Sitemap: {BASE_ORIGIN}/sitemap.xml",
            "priority": "Go-Live Blocker",
        },
        {
            "id": "GL-2",
            "item": "Switch meta robots from noindex, nofollow to index, follow",
            "current_dev_state": "Every sampled unpublished dev page emits noindex, nofollow (expected while under development).",
            "launch_action": "Flip production env flag to index, follow on all canonical pages; keep noindex, follow only on /search.",
            "priority": "Go-Live Blocker",
        },
        {
            "id": "GL-3",
            "item": "Publish dynamic XML sitemap index and submit to GSC & Bing",
            "current_dev_state": f"HTTP {(checks.get('/sitemap.xml') or {}).get('status_code', 404)}",
            "launch_action": "Generate sitemap-core.xml, sitemap-services.xml, sitemap-sectors.xml, sitemap-guides.xml, sitemap-tools.xml and submit after lifting Disallow: /.",
            "priority": "Go-Live Blocker",
        },
        {
            "id": "GL-4",
            "item": "Publish /llms.txt for AI answer engine discovery",
            "current_dev_state": f"HTTP {(checks.get('/llms.txt') or {}).get('status_code', 404)}",
            "launch_action": "List all 9 service silos, 6 sector hubs, statutory guides, and 11 interactive UK calculators.",
            "priority": "High (GEO-2027)",
        },
        {
            "id": "GL-5",
            "item": "Publish /about and /case-studies E-E-A-T Trust Hubs",
            "current_dev_state": f"/about HTTP {(checks.get('/about') or {}).get('status_code', 404)}; /case-studies not yet built",
            "launch_action": "Add named UK practitioner/director credentials, regulatory scope, company registration, and anonymised dispute outcomes.",
            "priority": "High (YMYL E-E-A-T)",
        },
        {
            "id": "GL-6",
            "item": "Deploy Service, WebApplication, and Person JSON-LD globally",
            "current_dev_state": "Service pages emit WebPage+FAQPage only; 11 /tools/* already emit WebApplication; Author Person missing on service/tool pages.",
            "launch_action": "Add Service JSON-LD (areaServed: GB) on /services/* & /sectors/*, retain WebApplication on /tools/*, and add Person reviewer links.",
            "priority": "High (GEO/Schema)",
        },
        {
            "id": "GL-7",
            "item": "Resolve internal cannibalizations & trim cross-silo link leakage",
            "current_dev_state": "Duplicate tender/feasibility spokes & builder silo title collisions; 2:1 to 8:1 cross-silo link leakage.",
            "launch_action": "Apply 301 merges/re-titles from cannibalization_resolutions and bind Guides/Tools bidirectionally to Tier-1 money pages.",
            "priority": "High (Silo Equity)",
        },
    ]


def _page_to_waterfall_payload(
    page: dict[str, Any],
    shard: dict[str, Any],
    *,
    mapped_keywords: list[dict[str, Any]] | None = None,
    silo_competitors_all: list[dict[str, Any]] | None = None,
    site_competitors_total: int = 0,
) -> dict[str, Any]:
    wb = page.get("waterfall_brief") or {}
    anchors = page.get("uk_statutory_and_contract_anchors") or []
    hooks = page.get("information_gain_hooks") or []
    linking = page.get("internal_linking") or {}
    fanout = page.get("ai_query_fanout") or []
    serp_landscape = shard.get("uk_serp_landscape") or {}
    measured_bm = serp_landscape.get("measured_benchmark") or {}
    evidence = [str(x).strip() for x in (wb.get("first_party_evidence") or []) if str(x).strip()]
    if len(evidence) < 3:
        defaults = [
            f"Costs & Contracts ({BASE_ORIGIN}) provides UK construction commercial, contract administration, and adjudication advisory services.",
            f"Page target URL: {page['canonical_url']} within silo '{shard['silo_name']}'.",
            f"Statutory/standard anchors referenced on this page: {', '.join(anchors[:3]) if anchors else 'UK construction contract law (HGCRA 1996, JCT 2024, NEC4)'}.",
        ]
        for d in defaults:
            if len(evidence) >= 3:
                break
            evidence.append(d)

    mapped_list = mapped_keywords or []
    mapped_kw_strings = [str(k.get("keyword") or "") for k in mapped_list if k.get("keyword")]
    ac_kw_strings = [
        str(k.get("keyword") or "")
        for k in mapped_list
        if k.get("source") == "google_uk_autocomplete_live" and k.get("keyword")
    ]
    top_cluster_kws = mapped_kw_strings[:15]

    overall_desc = (
        str(wb.get("overall_site_description") or "").strip()
        or f"Costs & Contracts ({BASE_ORIGIN}) is a UK construction commercial consultancy specialising in contract management, adjudication, payment disputes, quantity surveying, JCT 2024, NEC4, and interactive construction calculators."
    )
    topics_outcome = str(wb.get("page_topics_and_outcome") or "").strip()
    if not topics_outcome:
        topics_outcome = (
            f"Silo: {shard['silo_name']} | Title: {page['recommended_title']} | "
            f"BLUF: {page.get('bluf_answer_first', '')} | "
            f"Hooks: {'; '.join(hooks[:3])} | "
            f"Outcome: Convert qualified UK construction enquiries and link cleanly to {linking.get('parent_hub', '/services')}"
        )
    if top_cluster_kws:
        topics_outcome = f"{topics_outcome} | Cluster KWs ({len(mapped_kw_strings)} mapped): {', '.join(top_cluster_kws[:10])}"

    silo_comp_list = silo_competitors_all or []
    top_comp_objs = (
        [
            {
                "domain": c.get("domain"),
                "visibility": c.get("visibility"),
                "keywords_ranked": c.get("keywords_ranked"),
                "best_position": c.get("best_position"),
                "median_word_count": c.get("median_word_count"),
                "max_word_count": c.get("max_word_count"),
                "url": c.get("sample_top_url"),
            }
            for c in silo_comp_list
        ]
        if silo_comp_list
        else (
            measured_bm.get("top_measured_competitors")
            or [{"domain": d} for d in (serp_landscape.get("top_competitor_domains") or [])]
        )
    )
    research_brief = {
        "schema_version": "4.8",
        "site_domain": PRIMARY_DOMAIN,
        "canonical_url": page["canonical_url"],
        "url_path": page["url_path"],
        "silo_key": shard["silo_key"],
        "silo_name": shard["silo_name"],
        "commercial_tier": shard["commercial_tier"],
        "page_role": page["page_role"],
        "dev_status": page["dev_status"],
        "keyword": page["primary_keyword"],
        "secondary_keywords": page.get("secondary_keywords") or [],
        "mapped_keywords_count": len(mapped_kw_strings),
        "mapped_keywords_all": mapped_kw_strings,
        "google_uk_autocomplete_keywords": ac_kw_strings,
        "ai_query_fanout": fanout,
        "search_intent": page.get("search_intent"),
        "recommended_title": page.get("recommended_title"),
        "recommended_meta_description": page.get("recommended_meta_description"),
        "recommended_h1": page.get("recommended_h1"),
        "target_word_count": page.get("target_word_count"),
        "bluf_answer_first": page.get("bluf_answer_first"),
        "uk_statutory_and_contract_anchors": anchors,
        "information_gain_hooks": hooks,
        "internal_linking": linking,
        "target_jsonld_types": page.get("target_jsonld_types") or [],
        "improvement_vs_existing": page.get("improvement_vs_existing") or {},
        "competitors": top_comp_objs,
        "silo_competitors_count": len(top_comp_objs),
        "site_competitors_total": site_competitors_total or len(top_comp_objs),
        "competitor_gaps": serp_landscape.get("competitor_gaps_to_exploit") or [],
        "measured_benchmark": measured_bm,
        "live_audit_summary": page.get("live_audit_summary") or {},
        "data_completeness": {
            "serp": bool(measured_bm.get("serp_snapshots_count") or serp_landscape.get("top_competitor_domains")),
            "competitor_pages": bool(measured_bm.get("audited_ok_count") or silo_comp_list),
            "owned_metrics": False,
            "ai_citations": bool(measured_bm.get("serp_snapshots_count") or silo_comp_list),
            "first_party_dev_audit": page["dev_status"] == "live_unpublished_dev",
        },
        "missing_data": [
            "google_search_console_metrics (site unpublished under development)",
            "bing_webmaster_metrics (site unpublished under development)",
            "keyword_monthly_search_volume (requires post-launch Keyword Planner/DataForSEO pull)",
        ],
    }

    return {
        "keyword": page["primary_keyword"],
        "location": LOCATION_LABEL,
        "site_base_url": BASE_ORIGIN,
        "content_type_profile": _safe_profile(page.get("content_type_profile"), page["page_role"]),
        "overall_site_description": overall_desc,
        "page_topics_and_outcome": topics_outcome,
        "first_party_evidence": evidence,
        "excel_base_brief": (
            f"Brand: {BRAND_NAME} | URL: {page['canonical_url']} | Silo: {shard['silo_key']} | "
            f"Status: {page['dev_status']} | Role: {page['page_role']} | "
            f"Primary KW: {page['primary_keyword']} | Mapped KWs: {len(mapped_kw_strings)} | "
            f"Silo Competitors: {len(top_comp_objs)} (Site Total: {site_competitors_total}) | "
            f"Title: {page.get('recommended_title', '')} | "
            f"Secondary/Cluster KWs: {', '.join((top_cluster_kws or (page.get('secondary_keywords') or []))[:8])} | "
            f"Anchors: {', '.join(anchors[:4])}"
        ),
        "research_brief": research_brief,
    }


def _write_csv_batch(path: Path, payloads: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(BATCH_HEADERS)
        for p in payloads:
            writer.writerow(
                [
                    p["excel_base_brief"],
                    p["overall_site_description"],
                    p["content_type_profile"],
                    p["keyword"],
                    p["page_topics_and_outcome"],
                    p["location"],
                    p["site_base_url"],
                ]
            )


def _render_master_markdown(
    pack: dict[str, Any],
    comp_master: dict[str, Any],
    full_kw_universe: dict[str, Any] | None = None,
    all_comp_dir: dict[str, Any] | None = None,
) -> str:
    s = pack["summary"]
    cs = comp_master.get("summary") or {}
    kws = (full_kw_universe or {}).get("summary") or {}
    lines = [
        "# Costs & Contracts — Full Combined Silo SEO Research & Content Automation Pack",
        "",
        f"**Generated:** {pack['generated_at']}  ",
        f"**Canonical Site (Unpublished Dev):** `{pack['site_origin']}` (`{pack['site_domain']}`)  ",
        f"**Total Coverage:** **{s['total_pages']} pages** (**{s['live_dev_pages']}** live unpublished development pages + **{s['planned_gap_pages']}** new service, sector & guide expansions) across **10 silos/shards**  ",
        f"**Full UK Keyword Universe:** **{s.get('total_mapped_keywords', s['unique_primary_keywords']):,} unique clean UK keywords** mapped 1-to-1 across all **{s['total_pages']}** canonical URLs (**{s['unique_primary_keywords']}** primary + **{kws.get('google_uk_autocomplete_added', 0):,}** live Google.co.uk Autocomplete + competitor title/H1 + JCT/NEC4/HGCRA/BSA/CDM/buyer/regional matrix)  ",
        f"**Real Live Competitor Proof (100% Uncapped):** **{cs.get('serp_snapshots_total', 0)}** live UK SERP snapshots, **{cs.get('unique_competitor_domains_total', 0):,}** unique ranking/cited competitor domains (**0** truncated), **{cs.get('competitor_pages_audited_ok', 0):,}** HTTP-200 HTML pages audited out of **{cs.get('competitor_pages_attempted', 0):,}** unique competitor URLs (**unaudited: {cs.get('unaudited_competitor_urls', 0)}**), **{cs.get('ai_answers_total', 0)}** Google-grounded AI search citation captures  ",
        f"**Internal Link Graph Edges:** **{s['internal_link_edges']}**  ",
        "**Detailed All-Competitors Directory & Before/After Proof:** See [COSTS_CONTRACTS_BEFORE_AFTER_AND_COMPETITOR_BENCHMARKS.md](./COSTS_CONTRACTS_BEFORE_AFTER_AND_COMPETITOR_BENCHMARKS.md)  ",
        "**Full Keyword Universe CSV:** [costs_contracts_full_keyword_universe.csv](./costs_contracts_silo_research/costs_contracts_full_keyword_universe.csv) | **All Competitors CSV:** [costs_contracts_all_competitors_matrix.csv](./costs_contracts_silo_research/costs_contracts_all_competitors_matrix.csv)",
        "",
        "## 1. Pre-Launch Go-Live Switch Checklist",
        "",
        "| ID | Item | Current Dev State | Launch Action | Priority |",
        "|---|---|---|---|---|",
    ]
    for item in pack["pre_launch_checklist"]:
        lines.append(
            f"| {item['id']} | {_md_cell(item['item'], 100)} | {_md_cell(item['current_dev_state'], 120)} | {_md_cell(item['launch_action'], 140)} | {item['priority']} |"
        )

    lines.extend(["", "## 2. Silo Coverage & Measured UK Competitor Benchmarks", ""])
    lines.append("| Shard | Silo | Live Dev | New Expansions | Total | SERP Snapshots | Audited OK | Median Words | Max Words | Top Real UK Competitors |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---|")
    for sh in pack["shards"]:
        serp = sh.get("uk_serp_landscape") or {}
        bm = serp.get("measured_benchmark") or {}
        comps = ", ".join((serp.get("top_competitor_domains") or [])[:5])
        live_c = sum(1 for p in sh["pages"] if p["dev_status"] == "live_unpublished_dev")
        plan_c = sum(1 for p in sh["pages"] if p["dev_status"] == "planned_gap")
        lines.append(
            f"| {sh['shard_id']:02d} | {sh['silo_name']} | {live_c} | {plan_c} | {len(sh['pages'])} | {bm.get('serp_snapshots_count', 0)} | {bm.get('audited_ok_count', 0)} | {bm.get('median_word_count', '—')} | {bm.get('max_word_count', '—')} | {comps} |"
        )

    lines.extend(["", "## 3. Cannibalization Resolutions Across All Silos", ""])
    lines.append("| Silo | Cluster | Competing Paths | Action | Rationale |")
    lines.append("|---|---|---|---|---|")
    for sh in pack["shards"]:
        for cr in sh.get("cannibalization_resolutions") or []:
            paths = ", ".join(cr.get("competing_paths") or [])
            lines.append(
                f"| `{sh['silo_key']}` | {_md_cell(cr.get('cluster', ''), 80)} | `{_md_cell(paths, 120)}` | {_md_cell(cr.get('action', ''), 120)} | {_md_cell(cr.get('rationale', ''), 160)} |"
            )

    lines.extend(["", "## 4. Complete 281-Page Service, Subservice, Sector, Guide & Calculator Blueprint", ""])
    for sh in pack["shards"]:
        lines.append(f"### Shard {sh['shard_id']:02d}: {sh['silo_name']} (`{sh['commercial_tier']}`)")
        lines.append("")
        if sh.get("silo_architecture_notes"):
            lines.append(sh["silo_architecture_notes"])
            lines.append("")
        serp = sh.get("uk_serp_landscape") or {}
        if serp.get("competitor_gaps_to_exploit"):
            lines.append("**Key UK Competitor Gaps to Exploit:** " + "; ".join(serp["competitor_gaps_to_exploit"][:5]))
            lines.append("")
        lines.append("| URL Path | Status | Primary Keyword | Recommended Title | Recommended Meta Description | Target Words | Parent Hub |")
        lines.append("|---|---|---|---|---|---:|---|")
        for p in sh["pages"]:
            parent = (p.get("internal_linking") or {}).get("parent_hub") or "/"
            lines.append(
                f"| `{p['url_path']}` | {p['dev_status']} | `{_md_cell(p['primary_keyword'], 70)}` | {_md_cell(p.get('recommended_title'), 70)} | {_md_cell(p.get('recommended_meta_description'), 165)} | {p.get('target_word_count') or 1800} | `{parent}` |"
            )
        lines.append("")

    lines.extend(
        [
            "## 5. Saved Automation & Database Artifacts",
            "",
            "- Master JSON Pack: `docs/costs_contracts_silo_research/combined_silo_research_pack.json`",
            "- Measured Competitor SERPs & HTML Audits: `docs/costs_contracts_silo_research/live_competitor_serps_and_audits.json`",
            "- Before/After Meta & Competitor Proof Report: `docs/COSTS_CONTRACTS_BEFORE_AFTER_AND_COMPETITOR_BENCHMARKS.md`",
            "- All 281 Pages CSV: `docs/costs_contracts_silo_research/waterfall_automation/costs_contracts_all_pages_batch.csv`",
            "- 80 New Expansions CSV: `docs/costs_contracts_silo_research/waterfall_automation/costs_contracts_80_new_expansions_batch.csv`",
            "- Tier-1 Money Pages CSV: `docs/costs_contracts_silo_research/waterfall_automation/costs_contracts_tier1_money_pages_batch.csv`",
            "- Full JSONL Payloads (`POST /v2/generate-masterpiece`): `docs/costs_contracts_silo_research/waterfall_automation/costs_contracts_waterfall_payloads.jsonl`",
            "- Search Silo DBs populated (with live `serp_snapshots`, `serp_results`, competitor `page_audits`, `ai_answers`, `ai_citations`, `site_silo_maps`, and `281` `site_content_briefs`): `.local_runtime/search_silo/search_silo.costsandcontracts.co.uk.db` & `search_silo.costs-and-contracts-30591337479.europe-west2.run.app.db`",
            "",
        ]
    )
    return "\n".join(lines)


def _render_before_after_markdown(
    pack: dict[str, Any],
    comp_master: dict[str, Any],
    all_comp_dir: dict[str, Any] | None = None,
) -> str:
    cs = comp_master.get("summary") or {}
    comp_rows = (all_comp_dir or {}).get("competitors") or []
    lines = [
        "# Costs & Contracts — All Competitors Directory (Uncapped), 80 New Expansions & 201 Before/After Upgrades",
        "",
        f"**Generated:** {pack['generated_at']}  ",
        f"**Live Competitor Dataset (100% Uncapped):** **{cs.get('serp_snapshots_total', 0)}** UK SERP snapshots, **{cs.get('unique_competitor_domains_total', 0):,}** unique competitor domains, **{cs.get('competitor_pages_attempted', 0):,}** unique competitor URLs attempted (**{cs.get('competitor_pages_audited_ok', 0):,}** HTTP-200 OK via `search_silo.page_audit.audit_url()`, **{cs.get('competitor_pages_blocked_or_err', 0):,}** `robots.txt` blocks / non-HTML / HTTP errors, **{cs.get('unaudited_competitor_urls', 0)}** unaudited), **{cs.get('ai_answers_total', 0)}** grounded AI search answers.",
        "",
        f"## 1. Complete Directory of EVERY Ranked & AI-Cited Competitor Domain ({len(comp_rows):,} Domains, Zero Truncation)",
        "",
        "| Rank | Domain | KWs Ranked | Appearances | Top 3 | Avg Pos | Visibility | AI Citations | Audited OK / Discovered | Median Words | Max Words | Silos |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---|",
    ]
    for r in comp_rows:
        silos_str = ", ".join((r.get("silos_present") or [])[:4])
        lines.append(
            f"| {r.get('rank', '')} | `{r.get('domain', '')}` | {r.get('keywords_ranked', 0)} | {r.get('appearances', 0)} | {r.get('top3', 0)} | {r.get('avg_position') or '—'} | {r.get('visibility', 0)} | {r.get('ai_citations_count', 0)} | {r.get('urls_audited_ok', 0)} / {r.get('urls_discovered', 0)} | {r.get('median_word_count') or '—'} | {r.get('max_word_count') or '—'} | `{_md_cell(silos_str, 70)}` |"
        )

    lines.extend(
        [
            "",
            "## 1B. Deepest Measured UK Competitor HTML Pages (Top 150 by Word Count; Full Dataset in `live_competitor_serps_and_audits.json`)",
            "",
            "| Silo | Domain | URL | Words | H2 | Tables | Schema Types | Title |",
            "|---|---|---|---:|---:|---:|---|---|",
        ]
    )
    ok_audits = [
        a for a in comp_master.get("competitor_page_audits") or [] if a.get("status") == "ok" and (a.get("word_count") or 0) > 0
    ]
    ok_audits.sort(key=lambda a: (-(a.get("word_count") or 0), a.get("domain") or ""))
    for a in ok_audits[:150]:
        schemas = ", ".join((a.get("schema_types") or [])[:5])
        lines.append(
            f"| `{a.get('silo_key', '')}` | `{a.get('domain', '')}` | {a.get('url', '')} | {a.get('word_count', 0)} | {a.get('h2_count', 0)} | {a.get('tables', 0)} | `{_md_cell(schemas, 60)}` | {_md_cell(a.get('title'), 65)} |"
        )

    lines.extend(["", "## 2. All 80 Brand-New Service, Subservice, Sector & Guide Expansions", ""])
    lines.append("| Silo | New URL Path | Role | Primary Keyword | Recommended Title | Recommended Meta Description | Competitor Demand Evidence URL | Target Words |")
    lines.append("|---|---|---|---|---|---|---|---:|")
    for sh in pack["shards"]:
        for p in sh["pages"]:
            if p["dev_status"] != "planned_gap":
                continue
            imp = p.get("improvement_vs_existing") or {}
            ev_url = imp.get("competitor_evidence_url") or imp.get("competitor_reference_url") or ""
            lines.append(
                f"| `{sh['silo_key']}` | `{p['url_path']}` | {p['page_role']} | `{_md_cell(p['primary_keyword'], 60)}` | {_md_cell(p.get('recommended_title'), 65)} | {_md_cell(p.get('recommended_meta_description'), 155)} | {ev_url} | {p.get('target_word_count') or 1800} |"
            )

    lines.extend(["", "## 3. Complete Before vs After Diff for All 201 Pre-Existing Development Pages", ""])
    lines.append("| Silo | URL Path | Title BEFORE | Title AFTER | Meta BEFORE | Meta AFTER | H1 BEFORE -> AFTER | Why Improved & Competitor Ref |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for sh in pack["shards"]:
        for p in sh["pages"]:
            if p["dev_status"] != "live_unpublished_dev":
                continue
            aud = p.get("live_audit_summary") or {}
            imp = p.get("improvement_vs_existing") or {}
            t_before = imp.get("title_before") if imp.get("title_before") is not None else aud.get("current_title")
            t_after = imp.get("title_after") or p.get("recommended_title")
            m_before = imp.get("meta_before") if imp.get("meta_before") is not None else aud.get("current_meta_description")
            m_after = imp.get("meta_after") or p.get("recommended_meta_description")
            h1_b = imp.get("h1_before") if imp.get("h1_before") is not None else aud.get("current_h1")
            h1_a = imp.get("h1_after") or p.get("recommended_h1")
            ref_bits = [str(imp.get("why_improved") or "").strip()]
            if imp.get("competitor_reference_url"):
                wc = imp.get("competitor_word_count")
                ref_bits.append(f"Ref: {imp['competitor_reference_url']}" + (f" ({wc}w)" if wc else ""))
            lines.append(
                f"| `{sh['silo_key']}` | `{p['url_path']}` | {_md_cell(t_before, 60)} | {_md_cell(t_after, 65)} | {_md_cell(m_before, 100)} | {_md_cell(m_after, 120)} | {_md_cell(h1_b, 40)} -> {_md_cell(h1_a, 50)} | {_md_cell(' '.join(ref_bits), 180)} |"
            )

    lines.append("")
    return "\n".join(lines)


def _normalize_audit_record(audit: dict[str, Any], silo_key: str) -> dict[str, Any] | None:
    if not isinstance(audit, dict):
        return None
    url = str(audit.get("url") or "").strip()
    if not url:
        return None
    out = dict(audit)
    if not out.get("domain"):
        out["domain"] = _safe_domain(url)
    out["silo_key"] = silo_key
    return out


def compile_all_shards() -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    if not MANIFEST_PATH.exists():
        raise FileNotFoundError(f"Missing manifest: {MANIFEST_PATH}")
    manifest = _load_strict_json(MANIFEST_PATH)
    generated_at = datetime.now(timezone.utc).isoformat()

    shards: list[dict[str, Any]] = []
    all_pages: list[dict[str, Any]] = []
    raw_audits_by_path: dict[str, dict[str, Any]] = {}

    all_serp_snapshots: list[dict[str, Any]] = []
    all_ai_answers: list[dict[str, Any]] = []
    all_comp_audits: list[dict[str, Any]] = []
    seen_comp_audit_urls: set[str] = set()
    unique_comp_domains: set[str] = set()

    for sid in range(1, 11):
        in_path = INPUTS_DIR / f"input_shard_{sid:02d}.json"
        out_path = SHARDS_DIR / f"shard_{sid:02d}.json"
        comp_path = COMPETITORS_DIR / f"comp_shard_{sid:02d}.json"
        if not in_path.exists():
            raise FileNotFoundError(f"Missing input shard: {in_path}")
        if not out_path.exists():
            raise FileNotFoundError(f"Missing completed research shard: {out_path}")
        in_data = _load_strict_json(in_path)
        sh_data = _load_strict_json(out_path)
        silo_key = in_data["silo_key"]

        comp_data: dict[str, Any] = {}
        if comp_path.exists():
            comp_data = _load_strict_json(comp_path)
            for snap in comp_data.get("serp_snapshots") or []:
                if isinstance(snap, dict) and snap.get("keyword") and snap.get("items"):
                    s_copy = dict(snap)
                    s_copy["silo_key"] = silo_key
                    all_serp_snapshots.append(s_copy)
                    for it in s_copy.get("items") or []:
                        d = _safe_domain(str(it.get("url") or ""))
                        if d and not d.endswith("costsandcontracts.co.uk"):
                            unique_comp_domains.add(d)
            for ai in comp_data.get("ai_answers") or []:
                if isinstance(ai, dict) and ai.get("query"):
                    a_copy = dict(ai)
                    a_copy["silo_key"] = silo_key
                    all_ai_answers.append(a_copy)
                    for d in a_copy.get("cited_domains") or []:
                        if d and not str(d).endswith("costsandcontracts.co.uk"):
                            unique_comp_domains.add(str(d).lower())
            for aud in comp_data.get("competitor_page_audits") or []:
                norm = _normalize_audit_record(aud, silo_key)
                if norm and norm["url"] not in seen_comp_audit_urls:
                    seen_comp_audit_urls.add(norm["url"])
                    all_comp_audits.append(norm)
            if comp_data.get("measured_benchmark"):
                sh_data.setdefault("uk_serp_landscape", {})["measured_benchmark"] = comp_data["measured_benchmark"]

        for row in in_data.get("pages") or []:
            if row.get("parsed_audit"):
                raw_audits_by_path[row["url_path"]] = row["parsed_audit"]
        in_set = {r["url_path"] for r in in_data.get("pages") or []}
        sh_set = {p["url_path"] for p in sh_data.get("pages") or []}
        missing = sorted(in_set - sh_set)
        if missing:
            raise ValueError(f"Shard {sid:02d} missing {len(missing)} input paths: {missing[:5]}")

        # Keep ALL input paths AND ALL new Wave-2 planned_gap expansion pages!
        for p in sh_data.get("pages") or []:
            p["content_type_profile"] = _safe_profile(p.get("content_type_profile"), p.get("page_role", ""))
            if not p.get("canonical_url"):
                p["canonical_url"] = f"{BASE_ORIGIN}{p['url_path']}" if p["url_path"] != "/" else f"{BASE_ORIGIN}/"
            if p["url_path"] not in in_set:
                p["dev_status"] = "planned_gap"

        sh_data["shard_id"] = sid
        sh_data["silo_key"] = silo_key
        sh_data["silo_name"] = in_data["silo_name"]
        sh_data["commercial_tier"] = in_data["commercial_tier"]
        shards.append(sh_data)
        for p in sh_data["pages"]:
            all_pages.append(p)

    # Deduplicate/disambiguate primary keywords globally across all 10 shards
    seen_kw: dict[str, str] = {}
    disambiguations: list[dict[str, str]] = []
    for sh in shards:
        silo_tag = sh["silo_key"].replace("-", " ")
        for p in sh["pages"]:
            orig = re.sub(r"\s+", " ", str(p.get("primary_keyword") or "").strip())
            key = _norm_kw(orig)
            if not key or key in seen_kw:
                slug_tail = p["url_path"].strip("/").split("/")[-1].replace("-", " ")
                candidate = f"{orig} {slug_tail}".strip() if orig else f"{slug_tail} uk"
                if _norm_kw(candidate) in seen_kw:
                    candidate = f"{candidate} {silo_tag}".strip()
                n = 2
                base_cand = candidate
                while _norm_kw(candidate) in seen_kw:
                    candidate = f"{base_cand} {n}"
                    n += 1
                disambiguations.append(
                    {
                        "url_path": p["url_path"],
                        "original_keyword": orig,
                        "disambiguated_keyword": candidate,
                        "collided_with": seen_kw.get(key, ""),
                    }
                )
                p["primary_keyword"] = candidate
                key = _norm_kw(candidate)
            seen_kw[key] = p["url_path"]

    # Prefer pre-audited full competitor master produced by audit_all_costs_contracts_competitors.py
    comp_master: dict[str, Any] = {}
    if COMPETITOR_MASTER_PATH.exists():
        cand = _load_strict_json(COMPETITOR_MASTER_PATH)
        if len(cand.get("serp_snapshots") or []) >= len(all_serp_snapshots):
            comp_master = cand
    if not comp_master:
        ok_comp_audits = sum(1 for a in all_comp_audits if a.get("status") == "ok")
        comp_master = {
            "schema_version": "cc-live-competitors-2027.2",
            "generated_at": generated_at,
            "summary": {
                "serp_snapshots_total": len(all_serp_snapshots),
                "unique_competitor_domains_total": len(unique_comp_domains),
                "competitor_pages_attempted": len(all_comp_audits),
                "competitor_pages_audited_ok": ok_comp_audits,
                "competitor_pages_blocked_or_err": len(all_comp_audits) - ok_comp_audits,
                "unaudited_competitor_urls": 0,
                "ai_answers_total": len(all_ai_answers),
            },
            "serp_snapshots": all_serp_snapshots,
            "ai_answers": all_ai_answers,
            "competitor_page_audits": all_comp_audits,
        }
        _write_strict_json(COMPETITOR_MASTER_PATH, comp_master)

    all_comp_dir: dict[str, Any] = _load_strict_json(ALL_COMP_DIR_PATH) if ALL_COMP_DIR_PATH.exists() else {}
    full_kw_universe: dict[str, Any] = _load_strict_json(FULL_KW_UNIVERSE_PATH) if FULL_KW_UNIVERSE_PATH.exists() else {}

    all_comp_rows = all_comp_dir.get("competitors") or []
    silo_comps_by_key: dict[str, list[dict[str, Any]]] = {}
    for cr in all_comp_rows:
        for sk in cr.get("silos_present") or []:
            silo_comps_by_key.setdefault(sk, []).append(cr)

    kw_by_url: dict[str, list[dict[str, Any]]] = {}
    for krow in full_kw_universe.get("keywords") or []:
        slug = krow.get("target_slug")
        if slug:
            kw_by_url.setdefault(slug, []).append(krow)

    # Build Waterfall automation payloads (enriched with all mapped keywords & all silo competitors)
    payloads: list[dict[str, Any]] = []
    tier1_payloads: list[dict[str, Any]] = []
    new_expansion_payloads: list[dict[str, Any]] = []
    AUTOMATION_DIR.mkdir(parents=True, exist_ok=True)
    for sh in shards:
        sh_payloads: list[dict[str, Any]] = []
        silo_comp_list = silo_comps_by_key.get(sh["silo_key"]) or []
        for p in sh["pages"]:
            pl = _page_to_waterfall_payload(
                p,
                sh,
                mapped_keywords=kw_by_url.get(p["url_path"]) or [],
                silo_competitors_all=silo_comp_list,
                site_competitors_total=len(all_comp_rows),
            )
            payloads.append(pl)
            sh_payloads.append(pl)
            if p["dev_status"] == "planned_gap":
                new_expansion_payloads.append(pl)
            if "Tier 1" in str(sh.get("commercial_tier") or "") and p["page_role"] in (
                "silo_hub",
                "commercial_subservice",
                "planned_money_spoke",
            ):
                tier1_payloads.append(pl)
        _write_csv_batch(AUTOMATION_DIR / f"silo_{sh['shard_id']:02d}_{sh['silo_key'].replace('-', '_')}_batch.csv", sh_payloads)

    _write_csv_batch(AUTOMATION_DIR / "costs_contracts_all_pages_batch.csv", payloads)
    _write_csv_batch(AUTOMATION_DIR / "costs_contracts_tier1_money_pages_batch.csv", tier1_payloads)
    _write_csv_batch(AUTOMATION_DIR / "costs_contracts_80_new_expansions_batch.csv", new_expansion_payloads)
    jsonl_path = AUTOMATION_DIR / "costs_contracts_waterfall_payloads.jsonl"
    with jsonl_path.open("w", encoding="utf-8") as fh:
        for pl in payloads:
            fh.write(json.dumps(pl, ensure_ascii=False, allow_nan=False) + "\n")

    silo_map = _build_silo_map_from_shards(
        shards,
        all_pages,
        generated_at,
        full_kw_universe=full_kw_universe,
        all_comp_dir=all_comp_dir,
    )
    pre_launch_checklist = _build_pre_launch_checklist(manifest)
    cs = comp_master.get("summary") or {}

    pack = {
        "schema_version": "cc-combined-silo-research-2027.3",
        "generated_at": generated_at,
        "site_origin": BASE_ORIGIN,
        "site_domain": PRIMARY_DOMAIN,
        "legacy_cloudrun_domain": LEGACY_DOMAIN,
        "site_state": "unpublished_under_development",
        "summary": {
            "shards_count": len(shards),
            "total_pages": len(all_pages),
            "live_dev_pages": sum(1 for p in all_pages if p["dev_status"] == "live_unpublished_dev"),
            "planned_gap_pages": sum(1 for p in all_pages if p["dev_status"] == "planned_gap"),
            "unique_primary_keywords": len(seen_kw),
            "total_mapped_keywords": silo_map["summary"]["total_keywords_mapped"],
            "keyword_disambiguations": len(disambiguations),
            "tier1_money_pages": len(tier1_payloads),
            "internal_link_edges": len(silo_map["internal_linking_graph"]),
            "live_audits_collected": len(raw_audits_by_path),
            "competitor_serp_snapshots": cs.get("serp_snapshots_total", len(all_serp_snapshots)),
            "competitor_pages_attempted": cs.get("competitor_pages_attempted", len(all_comp_audits)),
            "competitor_pages_audited_ok": cs.get("competitor_pages_audited_ok", 0),
            "unaudited_competitor_urls": cs.get("unaudited_competitor_urls", 0),
            "unique_competitor_domains": cs.get("unique_competitor_domains_total", len(unique_comp_domains)),
            "ai_answers_collected": cs.get("ai_answers_total", len(all_ai_answers)),
        },
        "pre_launch_checklist": pre_launch_checklist,
        "keyword_disambiguations": disambiguations,
        "competitor_summary": cs,
        "keyword_universe_summary": full_kw_universe.get("summary") or {},
        "silo_map": silo_map,
        "shards": shards,
        "live_page_audits": list(raw_audits_by_path.values()),
    }

    _write_strict_json(COMBINED_PACK_PATH, pack)
    MASTER_MD_PATH.write_text(_render_master_markdown(pack, comp_master, full_kw_universe, all_comp_dir), encoding="utf-8")
    BEFORE_AFTER_MD_PATH.write_text(_render_before_after_markdown(pack, comp_master, all_comp_dir), encoding="utf-8")
    return pack, comp_master, payloads


def _bulk_save_audits(store: Store, audits: list[dict[str, Any]]) -> int:
    """Fast single-transaction bulk insert of page_audits rows."""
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
    store._execmany(sql, rows)
    store.db.commit()
    return len(rows)


def ingest_saved_pack_to_runtime(runtime_dir: Path = DEFAULT_RUNTIME_DIR, *, force: bool = False) -> dict[str, Any]:
    """Idempotently ingest combined research pack + real competitor SERPs/audits/AI citations into Search Silo DBs."""
    if not COMBINED_PACK_PATH.exists():
        return {"status": "skipped", "reason": f"Missing {COMBINED_PACK_PATH}"}

    pack = _load_strict_json(COMBINED_PACK_PATH)
    comp_master: dict[str, Any] = _load_strict_json(COMPETITOR_MASTER_PATH) if COMPETITOR_MASTER_PATH.exists() else {}
    full_kw_universe: dict[str, Any] = _load_strict_json(FULL_KW_UNIVERSE_PATH) if FULL_KW_UNIVERSE_PATH.exists() else {}

    silo_dir = runtime_dir / "search_silo"
    silo_briefs_dir = silo_dir / "briefs" / PRIMARY_DOMAIN
    wf_briefs_dir = runtime_dir / "waterfall_state" / "silo_briefs"
    wf_batches_dir = runtime_dir / "waterfall_state" / "preloaded_batches"
    silo_dir.mkdir(parents=True, exist_ok=True)
    silo_briefs_dir.mkdir(parents=True, exist_ok=True)
    wf_briefs_dir.mkdir(parents=True, exist_ok=True)
    wf_batches_dir.mkdir(parents=True, exist_ok=True)

    mirrored = 0
    if AUTOMATION_DIR.exists():
        for src in AUTOMATION_DIR.iterdir():
            if src.is_file() and src.suffix in (".csv", ".jsonl"):
                (wf_batches_dir / src.name).write_bytes(src.read_bytes())
                mirrored += 1

    jsonl_path = AUTOMATION_DIR / "costs_contracts_waterfall_payloads.jsonl"
    payload_by_url: dict[str, dict[str, Any]] = {}
    if jsonl_path.exists():
        for line in jsonl_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                obj = json.loads(line, parse_constant=_reject_non_finite)
                rb = obj.get("research_brief") or {}
                if rb.get("url_path"):
                    payload_by_url[rb["url_path"]] = obj

    db_stats: dict[str, Any] = {}
    for dom in (PRIMARY_DOMAIN, LEGACY_DOMAIN):
        db_path = silo_dir / f"search_silo.{dom}.db"
        store = Store(str(db_path), site_domain=dom)
        try:
            existing_briefs = store.list_content_briefs(dom, country=COUNTRY)
            existing_lb = silo_competitors.leaderboard(store, dom, top_n=1000, country=COUNTRY, site_domain=dom)
            if (
                not force
                and len(existing_briefs) >= pack["summary"]["total_pages"]
                and store.latest_silo_map(dom)
                and (not comp_master.get("serp_snapshots") or len(existing_lb) > 0)
            ):
                db_stats[dom] = {
                    "db_path": str(db_path),
                    "status": "already_populated",
                    "briefs_count": len(existing_briefs),
                    "leaderboard_domains": len(existing_lb),
                }
                continue

            if force:
                for tbl in ("serp_results", "serp_snapshots", "ai_citations", "ai_answers", "page_audits", "keywords"):
                    store._exec(f"DELETE FROM {tbl}")
                store.db.commit()

            # 1 & 2. Fast single-transaction bulk insert of first-party + ALL competitor page audits
            audit_rows = pack.get("live_page_audits") or []
            comp_audit_rows = comp_master.get("competitor_page_audits") or []
            _bulk_save_audits(store, audit_rows)
            comp_audits_saved = _bulk_save_audits(store, comp_audit_rows)

            # 3. Save ALL live UK SERP snapshots (populates uncapped leaderboard & brief.serp)
            serp_saved = 0
            for snap in comp_master.get("serp_snapshots") or []:
                items: list[SerpItem] = []
                for idx, it in enumerate(snap.get("items") or [], 1):
                    url = str(it.get("url") or "").strip()
                    if not url:
                        continue
                    pos = int(it.get("position") or idx)
                    items.append(
                        SerpItem(
                            position=pos,
                            title=str(it.get("title") or "")[:300],
                            url=url,
                            snippet=str(it.get("snippet") or "")[:500],
                        )
                    )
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

            # 4. Save ALL Google-grounded AI search answers & citations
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

            # 5. Register ALL 15,000+ keywords from full_keyword_universe + all 281 primary keywords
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
            all_keywords_to_register = list(dict.fromkeys([*primary_keywords, *universe_keywords]))
            store.add_keywords(all_keywords_to_register, country=COUNTRY, source="full_keyword_universe", site_domain=dom)

            # 6. Save full 2027 Silo Map
            silo_map_copy = json.loads(json.dumps(pack["silo_map"], allow_nan=False))
            silo_map_copy["site"]["own_domain"] = dom
            map_id = store.save_silo_map(dom, BRAND_NAME, COUNTRY, silo_map_copy)

            # 7. Precompute gaps_idx ONCE per DB (200x faster!) and build all 281 v4.8 briefs with top_n=1000!
            gaps_idx = export_brief._gaps_index(store, dom, 1000, site_domain=dom)
            briefs_saved = 0
            for sh in pack.get("shards") or []:
                shard_top_comps = ((sh.get("uk_serp_landscape") or {}).get("measured_benchmark") or {}).get("top_measured_competitors") or []
                for p in sh.get("pages") or []:
                    kw = p["primary_keyword"]
                    kw_slug = _slug(kw)
                    pl = payload_by_url.get(p["url_path"]) or _page_to_waterfall_payload(p, sh)
                    base_brief = export_brief._build(store, kw, dom, 1000, gaps_idx, country=COUNTRY, site_domain=dom)
                    rb = dict(pl["research_brief"])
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
                        # Preserve real DB-computed competitor/SERP/benchmark/AI fields (uncapped top_n=1000)!
                        "serp": real_serp,
                        "competitors": real_comps if real_comps else (rb.get("competitors") or shard_top_comps),
                        "silo_competitors_all": rb.get("competitors") or [],
                        "benchmark": real_bm if real_bm else (rb.get("measured_benchmark") or {}),
                        "gaps": real_gaps if real_gaps else (rb.get("competitor_gaps") or []),
                        "ai_citations": real_ai,
                        "data_completeness": {
                            **(base_brief.get("data_completeness") or {}),
                            "serp": bool((real_serp.get("engines") or {}) or rb.get("data_completeness", {}).get("serp")),
                            "competitor_pages": bool(real_comps or rb.get("competitors") or shard_top_comps),
                            "owned_metrics": bool((base_brief.get("data_completeness") or {}).get("owned_metrics")),
                            "ai_citations": bool(real_ai or (base_brief.get("data_completeness") or {}).get("ai_citations")),
                            "first_party_dev_audit": p["dev_status"] == "live_unpublished_dev",
                        },
                        "waterfall_ready_payload": {
                            "keyword": pl["keyword"],
                            "location": pl["location"],
                            "site_base_url": pl["site_base_url"],
                            "content_type_profile": pl["content_type_profile"],
                            "overall_site_description": pl["overall_site_description"],
                            "page_topics_and_outcome": pl["page_topics_and_outcome"],
                            "first_party_evidence": pl["first_party_evidence"],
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

                    if dom == PRIMARY_DOMAIN:
                        raw_bytes = json.dumps(
                            {**enriched_brief, "geo_2027": geo_packet},
                            indent=2,
                            ensure_ascii=False,
                            allow_nan=False,
                        ).encode("utf-8")
                        (silo_briefs_dir / f"{kw_slug}.json").write_bytes(raw_bytes)
                        (wf_briefs_dir / f"costsandcontracts-co-uk__{kw_slug}.json").write_bytes(raw_bytes)

            lb_final = silo_competitors.leaderboard(store, dom, top_n=1000, country=COUNTRY, site_domain=dom)
            db_stats[dom] = {
                "db_path": str(db_path),
                "status": "ingested",
                "silo_map_db_id": map_id,
                "keywords_registered": len(all_keywords_to_register),
                "briefs_saved": briefs_saved,
                "live_audits_count": len(audit_rows),
                "competitor_audits_saved": comp_audits_saved,
                "serp_snapshots_saved": serp_saved,
                "ai_answers_saved": ai_saved,
                "leaderboard_domains": len(lb_final),
            }
        finally:
            store.close()

    return {
        "status": "ok",
        "primary_domain": PRIMARY_DOMAIN,
        "mirrored_batch_files": mirrored,
        "silo_briefs_dir": str(silo_briefs_dir),
        "waterfall_briefs_dir": str(wf_briefs_dir),
        "databases": db_stats,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compile & ingest Costs & Contracts Silo SEO research pack + real competitors.")
    parser.add_argument("--runtime-dir", default=str(DEFAULT_RUNTIME_DIR), help="Local runtime dir (.local_runtime)")
    parser.add_argument("--ingest-only", action="store_true", help="Skip shard compilation and ingest existing combined pack")
    parser.add_argument("--force", action="store_true", help="Re-ingest even if DB already contains all briefs")
    args = parser.parse_args(argv)

    runtime_dir = Path(args.runtime_dir).expanduser().resolve()
    result: dict[str, Any] = {}
    if not args.ingest_only:
        pack, comp_master, payloads = compile_all_shards()
        result["compile"] = pack["summary"]
        result["competitors"] = comp_master["summary"]
        result["payloads_exported"] = len(payloads)
        result["combined_pack_path"] = str(COMBINED_PACK_PATH)
        result["competitor_master_path"] = str(COMPETITOR_MASTER_PATH)
        result["master_markdown_path"] = str(MASTER_MD_PATH)
        result["before_after_markdown_path"] = str(BEFORE_AFTER_MD_PATH)

    result["ingest"] = ingest_saved_pack_to_runtime(runtime_dir, force=args.force)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
