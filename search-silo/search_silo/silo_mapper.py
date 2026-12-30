"""Universal Reusable Silo Map Schema Builder (2027 SEO/GEO).

Given ANY business's service or set of services (plus optional domain, country,
audience, and brand), generates a complete, reusable JSON Silo Map Schema:
  - Pillar & Topic / Subtopic hierarchical tree (URL slugs, parent/child links)
  - Keyword clusters with intent, competitiveness score (0-100), difficulty band,
    and AI Mode query fan-out sub-questions
  - Live search-silo enrichment (Brave SERP competitors, passage extractability
    benchmark, Gemini AI citation share) when providers are configured
  - Reusable 2027 JSON-LD schema templates (Organization, Service, WebPage,
    BreadcrumbList, Article, Person/ProfilePage, HowTo — zero deprecated types)
  - Content blueprint (BLUF targets, passage chunk budget, information-gain hooks,
    internal linking matrix, Core Web Vitals & AI crawler checklists)
"""
from __future__ import annotations

import json
import math
import os
import re
import urllib.parse
import urllib.request
from typing import Any

from . import auth, fastapi_llm, http
from .ai_visibility import expand_fanout_queries
from .geo_2027 import geo_2027_brief
from .models import SerpResponse, utcnow
from .page_audit import domain_of
from .registry import Registry
from .store import Store

_SLUG_RE = re.compile(r"[^a-z0-9]+")

_PLACEHOLDER_ORIGIN_HOSTS = ("example.com", "example.org", "example.net")


def _slug(text: str) -> str:
    return _SLUG_RE.sub("-", (text or "").strip().lower()).strip("-")[:72] or "topic"


def _safe_urlsplit(url: Any) -> urllib.parse.SplitResult | None:
    if not isinstance(url, str):
        return None
    s = url.strip()
    if not s:
        return None
    try:
        parts = urllib.parse.urlsplit(s)
        _ = parts.hostname
        _ = parts.port
        return parts
    except ValueError:
        return None


def _safe_domain_of(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        return ""
    try:
        return domain_of(value.strip())
    except (ValueError, TypeError):
        return ""


def _origin_domain(domain: str) -> str:
    """Host that may be used to build publishable absolute URLs, or '' when none is safe.

    A missing host or an RFC 2606 placeholder host (example.com / example.org / example.net
    and their subdomains) must never become a canonical/schema origin; callers omit the
    URL-bearing fields instead of fabricating one.
    """
    host = (domain or "").strip().strip(".").lower()
    if host.startswith("www."):
        host = host[4:]
    if not host:
        return ""
    for placeholder in _PLACEHOLDER_ORIGIN_HOSTS:
        if host == placeholder or host.endswith("." + placeholder):
            return ""
    return host


def _competitiveness_score(serp_domains: list[str], avg_word_count: float | None,
                           has_ai_citations: bool) -> dict[str, Any]:
    """Transparent 0-100 keyword competitiveness score from measured SERP signals."""
    if not serp_domains:
        return {"score": None, "band": "unmeasured", "basis": "no live SERP snapshot yet"}
    big_domains = {
        "gov.uk", "wikipedia.org", "forbes.com", "bbc.co.uk", "citizensadvice.org.uk",
        "rics.org", "ice.org.uk", "pinsentmasons.com", "fenwickelliott.com", "lexisnexis.co.uk",
        "gov.us", "investopedia.com", "hubspot.com", "shopify.com", "stripe.com",
    }
    authority_hits = sum(1 for d in serp_domains[:10] if any(d == b or d.endswith("." + b) for b in big_domains))
    unique_domains = len(set(serp_domains[:10]))
    score = 35
    score += min(35, authority_hits * 10)
    if avg_word_count:
        score += min(20, int(avg_word_count / 120))
    if has_ai_citations:
        score += 10
    score = max(10, min(98, score))
    band = "low" if score < 40 else "medium" if score < 65 else "high" if score < 82 else "very_high"
    return {
        "score": score,
        "band": band,
        "authority_domains_in_top10": authority_hits,
        "unique_domains_in_top10": unique_domains,
        "basis": "live SERP authority density + competitor depth + AI citation competition",
    }


def _default_subtopics(service: str, country: str) -> list[dict[str, Any]]:
    """Universal 2027 pillar-spoke subtopic blueprint for any service."""
    loc = "UK" if country.lower() == "gb" else country.upper()
    s = service.strip()
    return [
        {
            "title": f"{s} Costs, Pricing & Fee Breakdown ({loc})",
            "intent": "commercial",
            "page_type": "pricing_guide",
            "primary_keyword": f"{s.lower()} cost {loc.lower()}",
            "secondary_keywords": [f"{s.lower()} pricing", f"{s.lower()} fees {loc.lower()}", f"how much does {s.lower()} cost"],
            "schema_types": ["Service", "WebPage", "BreadcrumbList", "Article"],
            "information_gain_hooks": ["Transparent fee table", "Real project range examples", "Hidden cost checklist"],
        },
        {
            "title": f"How {s} Works: Step-by-Step Process & Timeline",
            "intent": "informational",
            "page_type": "process_guide",
            "primary_keyword": f"{s.lower()} process {loc.lower()}",
            "secondary_keywords": [f"how {s.lower()} works", f"{s.lower()} timeline", f"{s.lower()} checklist"],
            "schema_types": ["HowTo", "Article", "BreadcrumbList"],
            "information_gain_hooks": ["Stage-by-stage timeline table", "Required documents list", "Decision checkpoints"],
        },
        {
            "title": f"{s} vs Alternatives: Comparison & When to Choose",
            "intent": "commercial",
            "page_type": "comparison",
            "primary_keyword": f"{s.lower()} vs alternatives",
            "secondary_keywords": [f"best {s.lower()} options", f"{s.lower()} comparison", f"when to use {s.lower()}"],
            "schema_types": ["Article", "WebPage", "BreadcrumbList"],
            "information_gain_hooks": ["Side-by-side matrix", "Pros/cons by scenario", "Decision tree"],
        },
        {
            "title": f"Common {s} Mistakes, Risks & Compliance Pitfalls ({loc})",
            "intent": "informational",
            "page_type": "risk_guide",
            "primary_keyword": f"{s.lower()} mistakes {loc.lower()}",
            "secondary_keywords": [f"{s.lower()} risks", f"{s.lower()} compliance {loc.lower()}", f"avoid {s.lower()} errors"],
            "schema_types": ["Article", "BreadcrumbList"],
            "information_gain_hooks": ["Failure case patterns", "Statutory/regulatory references", "Pre-flight audit table"],
        },
        {
            "title": f"{s} Case Studies, Results & ROI Evidence",
            "intent": "transactional",
            "page_type": "case_study_hub",
            "primary_keyword": f"{s.lower()} case studies {loc.lower()}",
            "secondary_keywords": [f"{s.lower()} examples", f"{s.lower()} results", f"hire {s.lower()} specialist"],
            "schema_types": ["CollectionPage", "Service", "BreadcrumbList"],
            "information_gain_hooks": ["First-party outcomes", "Verified timelines and budgets", "Named expert commentary"],
        },
    ]


def _schema_jsonld_templates(brand: str, domain: str, service: str, pillar_slug: str,
                             subtopics: list[dict[str, Any]]) -> dict[str, Any]:
    """Reusable 2027-compliant JSON-LD templates (zero deprecated rich-result types).

    Absolute URL keys are emitted only when a publishable origin is supplied; without one
    they are omitted rather than pointing at a placeholder host.
    """
    base_url = f"https://{domain}" if domain else ""
    pillar_url = f"{base_url}{pillar_slug}" if base_url else ""
    organization: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": brand or domain or "Your Brand",
        "sameAs": ["https://www.wikidata.org/wiki/REPLACE_ID", "https://www.linkedin.com/company/REPLACE"],
    }
    if base_url:
        organization["@id"] = f"{base_url}/#organization"
        organization["url"] = base_url
    service_pillar: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "Service",
        "name": service,
    }
    if pillar_url:
        service_pillar["@id"] = f"{pillar_url}#service"
        service_pillar["url"] = pillar_url
    if base_url:
        service_pillar["provider"] = {"@id": f"{base_url}/#organization"}
    offers: list[dict[str, Any]] = []
    for st in subtopics:
        item_offered: dict[str, Any] = {"@type": "Service", "name": st["title"]}
        if base_url and st.get("slug"):
            item_offered["url"] = f"{base_url}{st['slug']}"
        offers.append({"@type": "Offer", "itemOffered": item_offered})
    service_pillar["hasOfferCatalog"] = {
        "@type": "OfferCatalog",
        "name": f"{service} Sub-Services & Guides",
        "itemListElement": offers,
    }
    author_entity: dict[str, Any] = {
        "@type": "Person",
        "name": "REPLACE_EXPERT_AUTHOR",
        "jobTitle": f"Lead {service} Specialist",
        "sameAs": ["https://www.linkedin.com/in/REPLACE"],
    }
    if base_url:
        author_entity["worksFor"] = {"@id": f"{base_url}/#organization"}
    crumbs = [
        {"@type": "ListItem", "position": 1, "name": "Home"},
        {"@type": "ListItem", "position": 2, "name": service},
    ]
    if base_url:
        crumbs[0]["item"] = base_url
        crumbs[1]["item"] = pillar_url
    return {
        "organization": organization,
        "service_pillar": service_pillar,
        "author_profile": {
            "@context": "https://schema.org",
            "@type": "ProfilePage",
            "mainEntity": author_entity,
        },
        "breadcrumb_template": {
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": crumbs,
        },
        "deprecated_types_excluded": [
            "FAQPage (SERP rich result retired)", "ClaimReview", "CourseInfo",
            "EstimatedSalary", "LearningVideo", "PracticeProblems", "SpecialAnnouncement", "VehicleListing",
        ],
    }


DEFAULT_BUDGET_CAPS: dict[str, int] = {
    "brave": 500,
    "serper": 500,
    "serpapi": 300,
    "gemini_vertex": 500,
    "fastapi_council": 500,
    "google_kg": 1000,
    "google_pagespeed": 200,
    "volume": 200,
    "open_pagerank": 500,
    "dataforseo_backlinks": 100,
}


def _budget_ok(store: Store | None, provider: str, own_domain: str) -> bool:
    if store is None:
        return True
    ok, _ = store.check_and_consume_budget(
        provider, calls=1, site_domain=own_domain,
        default_cap=DEFAULT_BUDGET_CAPS.get(provider, 300),
    )
    return ok


def _enrich_keyword_live(store: Store | None, reg: Registry | None, keyword: str,
                         country: str, own_domain: str, service_name: str = "") -> dict[str, Any]:
    """Pull live signals from EVERY configured enterprise SEO provider with budget guardrails."""
    out: dict[str, Any] = {
        "providers_used": [],
        "serp_by_engine": {},
        "serp_top_domains": [],
        "serp_top_urls": [],
        "ai_cited_domains": [],
        "ai_citations_by_model": {},
        "knowledge_graph_entities": [],
        "ddg_entity": None,
        "monthly_search_volume": None,
        "domain_authority": {},
        "competitiveness": _competitiveness_score([], None, False),
    }
    if reg is None:
        return out

    merged_domains: list[str] = []
    merged_urls: list[dict[str, Any]] = []

    def _record_serp(resp: SerpResponse) -> None:
        if resp.status != "ok" or not resp.items:
            return
        if store is not None:
            store.save_serp(resp, country, site_domain=own_domain)
        out["providers_used"].append(resp.provider)
        out["serp_by_engine"][resp.engine] = [
            {"position": it.position, "url": it.url, "domain": _safe_domain_of(it.url), "title": it.title}
            for it in resp.items[:10] if it.url
        ]
        for it in resp.items[:10]:
            if it.url:
                d = _safe_domain_of(it.url)
                merged_domains.append(d)
                if len(merged_urls) < 10 and not any(u["url"] == it.url for u in merged_urls):
                    merged_urls.append({"position": it.position, "url": it.url, "domain": d,
                                        "title": it.title, "engine": resp.engine})

    # 1. Google SERPs (Serper or SerpApi)
    try:
        if reg.serper.is_configured() and _budget_ok(store, "serper", own_domain):
            _record_serp(reg.serper.search(keyword, count=10, country=country))
        elif reg.serpapi.is_configured() and _budget_ok(store, "serpapi", own_domain):
            _record_serp(reg.serpapi.search(keyword, "google", count=10, country=country))
    except Exception as exc:
        out["google_serp_error"] = str(exc)[:180]

    # 2. Bing SERPs (via SerpApi when configured)
    try:
        if reg.serpapi.is_configured() and _budget_ok(store, "serpapi", own_domain):
            _record_serp(reg.serpapi.search(keyword, "bing", count=10, country=country))
    except Exception as exc:
        out["bing_serp_error"] = str(exc)[:180]

    # 3. Brave Independent Index SERPs
    try:
        if reg.brave.is_configured() and _budget_ok(store, "brave", own_domain):
            _record_serp(reg.brave.search(keyword, country=country, count=10))
    except Exception as exc:
        out["serp_error"] = str(exc)[:180]

    out["serp_top_domains"] = list(dict.fromkeys(merged_domains))[:12]
    out["serp_top_urls"] = merged_urls[:10]

    # 5. Google Knowledge Graph Entities + DuckDuckGo Instant Answer Entity
    entity_q = service_name or keyword
    try:
        if reg.kg.is_configured() and _budget_ok(store, "google_kg", own_domain):
            ents = reg.kg.search(entity_q, limit=5)
            out["knowledge_graph_entities"] = ents
            out["providers_used"].append("google_knowledge_graph")
    except Exception as exc:
        out["kg_error"] = str(exc)[:180]

    try:
        ddg_ans = reg.ddg.answer(entity_q)
        if ddg_ans.get("heading") or ddg_ans.get("abstract"):
            out["ddg_entity"] = {
                "heading": ddg_ans.get("heading"),
                "abstract": (ddg_ans.get("abstract") or "")[:300],
                "source_url": ddg_ans.get("abstract_url"),
            }
        out["providers_used"].append("duckduckgo_instant_answer")
    except Exception:
        pass

    # 6. Monthly Search Volumes (Google Ads Keyword Planner or DataForSEO)
    vol_prov = reg.volume_provider()
    try:
        if vol_prov is not None and _budget_ok(store, "volume", own_domain):
            vrows = vol_prov.volumes([keyword], country=country)
            if vrows:
                if store is not None:
                    store.save_volumes(vrows, country)
                out["monthly_search_volume"] = vrows[0].get("avg_monthly_searches")
                out["providers_used"].append(vol_prov.name)
    except Exception as exc:
        out["volume_error"] = str(exc)[:180]

    # 7. Domain Authority (Open PageRank / DataForSEO Backlinks)
    top_doms = out["serp_top_domains"][:10]
    try:
        if top_doms and reg.opr.is_configured() and _budget_ok(store, "open_pagerank", own_domain):
            ranks = reg.opr.ranks(top_doms)
            for r in ranks:
                out["domain_authority"][r["domain"]] = r.get("page_rank_decimal")
                if store is not None and r.get("page_rank_decimal") is not None:
                    try:
                        pr_val = float(r["page_rank_decimal"])
                    except (TypeError, ValueError, OverflowError):
                        pr_val = None
                    if pr_val is not None and math.isfinite(pr_val) and not isinstance(r["page_rank_decimal"], bool):
                        store.save_domain_metric(r["domain"], "open_pagerank", "page_rank_decimal", pr_val)
            out["providers_used"].append("open_pagerank")
    except Exception as exc:
        out["opr_error"] = str(exc)[:180]

    # 8. Keyless Vertex AI Gemini Grounded Citations (plus any other configured AI answer engines)
    try:
        if reg.gemini.is_configured() and _budget_ok(store, "gemini_vertex", own_domain):
            ans = reg.gemini.ask(f"What are the authoritative sources and key facts about {keyword}?")
            cits = ans.get("citations") or []
            titles = ans.get("citation_titles") or []
            doms = []
            for i, u in enumerate(cits):
                t = (titles[i] if i < len(titles) else "").strip().lower()
                d = _safe_domain_of(u)
                if "vertexaisearch.cloud.google.com" in d and "." in t:
                    d = t[4:] if t.startswith("www.") else t
                doms.append(d)
            out["ai_cited_domains"] = list(dict.fromkeys(doms))[:10]
            out["ai_citations_by_model"]["gemini-4-neon"] = list(dict.fromkeys(doms))[:8]
            out["providers_used"].append("vertex_ai_gemini_grounded")
            if store is not None:
                store.save_ai_answer(keyword, "gemini", "gemini_grounded", "ok",
                                     (ans.get("answer") or "")[:2000], cits, own_domain, doms)
    except Exception as exc:
        out["ai_error"] = str(exc)[:180]

    # 9. Multi-Vendor Frontier AI Ecosystem Citations via FastAPI Stateless Proxy (GPT-6.2, Claude 5.5, DeepSeek V4, Kimi K3.1)
    try:
        if fastapi_llm.is_configured() and _budget_ok(store, "fastapi_council", own_domain):
            panel = fastapi_llm.multi_model_citation_panel(keyword, country=country)
            combined_ai_doms = list(out["ai_cited_domains"])
            for row in panel:
                if row.get("status") != "ok":
                    continue
                mdl = row["model"]
                cits = row.get("citations") or []
                doms = [_safe_domain_of(u) for u in cits if u]
                if doms:
                    out["ai_citations_by_model"][mdl] = list(dict.fromkeys(doms))[:8]
                    combined_ai_doms.extend(doms)
                if store is not None:
                    store.save_ai_answer(keyword, mdl, "fastapi_llm_proxy", "ok",
                                         (row.get("answer") or "")[:2000], cits, own_domain, doms)
            out["ai_cited_domains"] = list(dict.fromkeys(combined_ai_doms))[:14]
            out["providers_used"].append("fastapi_frontier_llm_council")
    except Exception as exc:
        out["fastapi_ai_error"] = str(exc)[:180]

    out["providers_used"] = list(dict.fromkeys(out["providers_used"]))
    out["competitiveness"] = _competitiveness_score(
        out["serp_top_domains"], None, bool(out["ai_cited_domains"])
    )
    return out


def build_silo_map(
    services: list[str],
    own_domain: str = "",
    brand_name: str = "",
    country: str = "gb",
    language: str = "en",
    audience: str = "",
    live_research: bool = False,
    store: Store | None = None,
    reg: Registry | None = None,
) -> dict[str, Any]:
    """Generate a complete, reusable 2027 SEO/GEO Silo Map Schema for any set of services."""
    clean_services = [s.strip() for s in services if s and s.strip()]
    if not clean_services:
        raise ValueError("Provide at least one service to build a silo map.")
    origin = _origin_domain(_safe_domain_of(own_domain) if own_domain else "")
    brand = brand_name.strip() or origin or "Brand"

    silos: list[dict[str, Any]] = []
    internal_links: list[dict[str, str]] = []
    all_keywords: list[dict[str, Any]] = []

    for idx, svc in enumerate(clean_services, 1):
        p_slug = f"/services/{_slug(svc)}/"
        pillar_kw = f"{svc.lower()} {('uk' if country.lower() == 'gb' else country.lower())}".strip()
        live = _enrich_keyword_live(store, reg, pillar_kw, country, origin, service_name=svc) if live_research else {
            "providers_used": [], "serp_by_engine": {}, "serp_top_domains": [], "serp_top_urls": [],
            "ai_cited_domains": [], "knowledge_graph_entities": [], "ddg_entity": None,
            "monthly_search_volume": None, "domain_authority": {},
            "competitiveness": _competitiveness_score([], None, False),
        }
        geo_packet = (
            geo_2027_brief(store, pillar_kw, origin, country=country)
            if store is not None and origin else None
        )

        subtopics: list[dict[str, Any]] = []
        for s_idx, st in enumerate(_default_subtopics(svc, country), 1):
            st_slug = f"{p_slug}{_slug(st['title'])}/"
            fanout = expand_fanout_queries(st["primary_keyword"], country)
            node = {
                "id": f"silo-{idx}-sub-{s_idx}",
                "title": st["title"],
                "slug": st_slug,
                "parent_slug": p_slug,
                "intent": st["intent"],
                "page_type": st["page_type"],
                "primary_keyword": st["primary_keyword"],
                "secondary_keywords": st["secondary_keywords"],
                "query_fanout": fanout,
                "schema_types": st["schema_types"],
                "content_spec": {
                    "target_words": 1600 if st["intent"] == "commercial" else 1400,
                    "rag_passage_size_words": "40-350 per H2/H3 section",
                    "bluf_answer_first": True,
                    "information_gain_hooks": st["information_gain_hooks"],
                },
            }
            subtopics.append(node)
            internal_links.append({"from": p_slug, "to": st_slug, "anchor": st["title"], "rel": "pillar_to_spoke"})
            internal_links.append({"from": st_slug, "to": p_slug, "anchor": svc, "rel": "spoke_to_pillar"})
            all_keywords.append({
                "service": svc,
                "keyword": st["primary_keyword"],
                "intent": st["intent"],
                "target_slug": st_slug,
                "competitiveness": live["competitiveness"],
            })

        # Cross-link adjacent spokes inside the silo
        for i in range(len(subtopics) - 1):
            internal_links.append({
                "from": subtopics[i]["slug"],
                "to": subtopics[i + 1]["slug"],
                "anchor": subtopics[i + 1]["title"],
                "rel": "spoke_to_sibling",
            })

        silo_node = {
            "id": f"silo-{idx}",
            "service": svc,
            "pillar": {
                "title": f"{svc} — Complete Guide & Specialist Services",
                "slug": p_slug,
                "primary_keyword": pillar_kw,
                "intent": "transactional_pillar",
                "query_fanout": expand_fanout_queries(pillar_kw, country),
                "target_words": 2400,
                "monthly_search_volume": live.get("monthly_search_volume"),
                "competitiveness": live["competitiveness"],
                "providers_used": live.get("providers_used", []),
                "serp_by_engine": live.get("serp_by_engine", {}),
                "live_serp_top_domains": live["serp_top_domains"],
                "live_serp_top_urls": live["serp_top_urls"],
                "live_ai_cited_domains": live["ai_cited_domains"],
                "ai_citations_by_model": live.get("ai_citations_by_model", {}),
                "knowledge_graph_entities": live.get("knowledge_graph_entities", []),
                "ddg_entity": live.get("ddg_entity"),
                "domain_authority": live.get("domain_authority", {}),
            },
            "subtopics": subtopics,
            "jsonld_templates": _schema_jsonld_templates(brand, origin, svc, p_slug, subtopics),
            "geo_2027_audit": geo_packet,
        }
        silos.append(silo_node)

    return {
        "schema_version": "silo-map-2027.1",
        "generated_at": utcnow(),
        "warnings": ([] if origin else [
            "site origin unavailable: JSON-LD URL fields and the GEO own-domain audit are omitted; "
            "supply a real own_domain to publish absolute schema URLs"
        ]),
        "site": {
            "brand": brand,
            "own_domain": origin or None,
            "country": country,
            "language": language,
            "audience": audience or None,
        },
        "summary": {
            "services_count": len(silos),
            "total_pages": sum(1 + len(s["subtopics"]) for s in silos),
            "total_keywords_mapped": len(all_keywords) + len(silos),
            "live_research_enabled": live_research,
        },
        "silos": silos,
        "keyword_competitiveness_matrix": all_keywords,
        "internal_linking_graph": internal_links,
        "technical_2027_requirements": {
            "core_web_vitals": {"INP_ms": "<= 200", "LCP_ms": "<= 2500", "CLS": "<= 0.1"},
            "ai_crawlers_allow": ["Googlebot", "Bingbot", "OAI-SearchBot", "Claude-SearchBot", "PerplexityBot", "DuckAssistBot"],
            "discovery_files": ["/robots.txt", "/sitemap.xml", "/llms.txt"],
            "provenance": "Embed C2PA Content Credentials on original hero images/charts where possible",
            "entity_graph": "Link Organization + Service + Author Person/ProfilePage via @id and sameAs",
        },
    }


def trigger_langflow(flow_id: str, input_value: str,
                     langflow_url: str | None = None,
                     api_key: str | None = None,
                     timeout: float = 260.0,
                     model: str | None = None) -> dict[str, Any]:
    """Run a Langflow v1.14+ flow via its /api/v1/run/{flow_id} endpoint, with optional FastAPI frontier model selection."""
    base = (langflow_url or os.getenv("LANGFLOW_URL") or "").strip().rstrip("/")
    if not base:
        raise ValueError("LANGFLOW_URL is not configured.")
    is_prod = bool(
        (os.getenv("K_SERVICE") or os.getenv("CLOUD_RUN_JOB") or "").strip()
        or (os.getenv("SEARCH_SILO_ENV") or "").strip().lower() == "production"
    )
    allowed_raw = ",".join(
        v
        for v in (
            os.getenv("ALLOWED_EGRESS_HOSTS") or "",
            os.getenv("LANGFLOW_ALLOWED_HOSTS") or "",
            os.getenv("TRUSTED_LANGFLOW_HOSTS") or "",
            os.getenv("TRUSTED_PROXY_HOSTS") or "",
            os.getenv("ALLOWED_CREDENTIAL_HOSTS") or "",
        )
        if v
    )
    allowed_hosts: set[str] = set()
    allowed_suffixes: list[str] = [".a.run.app", ".run.app"]
    if allowed_raw.strip():
        for part in allowed_raw.split(","):
            item = part.strip().lower().rstrip(".")
            if not item or item == "*" or any(c.isspace() for c in item) or "@" in item:
                continue
            if item.startswith("*.") and len(item) > 2:
                allowed_suffixes.append(item[1:])
                continue
            if item.startswith(".") and len(item) > 1:
                allowed_suffixes.append(item)
                continue
            if "://" in item:
                parts = _safe_urlsplit(item)
                if parts is None:
                    continue
                nl = parts.netloc.lower().rstrip(".")
            else:
                nl = item.split("/", 1)[0].strip().lower().rstrip(".")
                if nl and _safe_urlsplit("https://" + nl) is None:
                    continue
            if nl and nl != "*" and "@" not in nl:
                allowed_hosts.add(nl)
    base_parts = _safe_urlsplit(base)
    if base_parts is None:
        raise ValueError(f"Malformed LANGFLOW_URL: {base[:120]!r}")
    host = (base_parts.hostname or "").lower().rstrip(".")
    if host in ("run.app", "a.run.app"):
        raise ValueError(f"Untrusted bare suffix host rejected: '{host}'")
    base = http.validate_credential_endpoint_url(
        base,
        allowed_hosts=allowed_hosts,
        allow_host_suffixes=tuple(dict.fromkeys(allowed_suffixes)),
        allow_any_public_https=False,
        allow_localhost_http=(not is_prod),
    )
    key = api_key if api_key is not None else (os.getenv("LANGFLOW_API_KEY") or "")
    url = f"{base}/api/v1/run/{urllib.parse.quote(flow_id, safe='')}"
    body: dict[str, Any] = {"input_value": input_value, "output_type": "chat", "input_type": "chat"}
    if model and model.strip():
        body["tweaks"] = {"LanguageModelComponent-FLeYF": {"model_name": model.strip()}}
    payload = json.dumps(body, allow_nan=False).encode("utf-8")
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if key:
        headers["x-api-key"] = key
    origin = auth.cloud_run_origin(base)
    if origin:
        token = auth.google_identity_token(origin)
        if token:
            headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    with http.urlopen_no_redirect(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))
