"""2027 SEO/GEO Intelligence module:
- Query fan-out lattice generation (AI Mode / AI Overviews sub-intent coverage)
- Competitor information-gain delta (headings, factual density, passage extractability)
- Entity & deprecated-schema audit summary
- Core Web Vitals (INP < 200ms, LCP < 2500ms, CLS < 0.1) evaluation from stored page_speed rows
"""
from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

from .ai_visibility import brand_mentioned, expand_fanout_queries
from .competitors import _latest_audit
from .page_audit import DEPRECATED_SCHEMA_TYPES, ENTITY_ANCHOR_TYPES, domain_of
from .store import Store

_STOP = {
    "the", "and", "for", "with", "that", "this", "from", "your", "what", "when", "where",
    "how", "why", "are", "you", "can", "will", "not", "but", "into", "about", "more", "than",
    "have", "has", "was", "were", "does", "should", "could", "would", "guide", "overview",
}
_TOK = re.compile(r"[a-z0-9]{3,}")


def _heading_tokens(headings: list[str]) -> set[str]:
    out: set[str] = set()
    for h in headings:
        for tok in _TOK.findall(h.lower()):
            if tok not in _STOP:
                out.add(tok)
    return out


def cwv_status(store: Store, url: str | None) -> dict[str, Any]:
    """Evaluate stored Core Web Vitals (2027 thresholds: INP <= 200ms, LCP <= 2500ms, CLS <= 0.1).
    Emits PRE_PUBLISH_NO_FIELD_RUM when 28-day CrUX field p75 data is absent."""
    if not url:
        return {"available": False, "status": "PRE_PUBLISH_NO_FIELD_RUM", "url": None,
                "inp_ms": None, "lcp_ms": None, "cls": None, "passing": None}
    rows = store.query(
        "SELECT lab_performance_score, field_data_available, field_p75_json, fetched_at "
        "FROM page_speed WHERE url=? ORDER BY id DESC LIMIT 1", (url,))
    if not rows:
        return {"available": False, "status": "PRE_PUBLISH_NO_FIELD_RUM", "url": url,
                "inp_ms": None, "lcp_ms": None, "cls": None, "passing": None}
    row = rows[0]
    p75 = json.loads(row.get("field_p75_json") or "{}")
    inp = p75.get("INTERACTION_TO_NEXT_PAINT")
    lcp = p75.get("LARGEST_CONTENTFUL_PAINT_MS")
    cls_raw = p75.get("CUMULATIVE_LAYOUT_SHIFT_SCORE")
    cls_val = (cls_raw / 100.0) if isinstance(cls_raw, (int, float)) and cls_raw > 1 else cls_raw
    field_avail = bool(row.get("field_data_available")) and any(v is not None for v in (inp, lcp, cls_val))
    checks = []
    if inp is not None:
        checks.append(inp <= 200)
    if lcp is not None:
        checks.append(lcp <= 2500)
    if cls_val is not None:
        checks.append(cls_val <= 0.1)
    return {
        "available": True,
        "status": "FIELD_P75_OK" if field_avail else "PRE_PUBLISH_NO_FIELD_RUM",
        "url": url,
        "lab_performance_score": row.get("lab_performance_score"),
        "field_data_available": field_avail,
        "inp_ms": inp,
        "lcp_ms": lcp,
        "cls": cls_val,
        "passing": all(checks) if checks else None,
        "fetched_at": row.get("fetched_at"),
    }


def geo_2027_brief(store: Store, keyword: str, own_domain: str, country: str = "gb",
                   top_n: int = 10) -> dict[str, Any]:
    """Build a 2027 SEO/GEO intelligence packet for a keyword from stored silo rows."""
    kw = keyword.strip().lower()
    own = domain_of(own_domain)

    # Latest SERP results for keyword
    snaps = store.query(
        "SELECT MAX(id) AS id FROM serp_snapshots WHERE keyword=? AND country=? AND status='ok' GROUP BY engine",
        (kw, country),
    )
    sids = [r["id"] for r in snaps if r.get("id") is not None]
    serp_rows = []
    if sids:
        marks = ",".join("?" * len(sids))
        serp_rows = store.query(
            f"SELECT position, url, domain FROM serp_results WHERE snapshot_id IN ({marks}) "
            f"AND position <= ? ORDER BY position",
            (*sids, top_n),
        )

    own_url = next((r["url"] for r in serp_rows if r["domain"] == own), None)
    comp_urls = list(dict.fromkeys(r["url"] for r in serp_rows if r["domain"] != own))
    own_audit = _latest_audit(store, own_url) if own_url else None
    comp_audits = [a for a in (_latest_audit(store, u) for u in comp_urls) if a]

    # Passage extractability & information gain signals across competitors
    heading_counter: Counter[str] = Counter()
    schema_counter: Counter[str] = Counter()
    deprecated_seen: Counter[str] = Counter()
    extract_ratios: list[float] = []
    fact_counts: list[int] = []
    for a in comp_audits:
        p = a.get("passages") or {}
        if "extractability_ratio" in p:
            extract_ratios.append(float(p["extractability_ratio"]))
        if "fact_signals" in p:
            fact_counts.append(int(p["fact_signals"]))
        for h in p.get("headings") or []:
            h_clean = h.strip()
            if h_clean:
                heading_counter[h_clean] += 1
        for t in a.get("schema_types") or []:
            schema_counter[t] += 1
            if t in DEPRECATED_SCHEMA_TYPES:
                deprecated_seen[t] += 1

    own_headings = ((own_audit or {}).get("passages") or {}).get("headings") or []
    own_tokens = _heading_tokens(own_headings)
    competitor_topics_missing_on_own = [
        h for h, _ in heading_counter.most_common(20)
        if not (_heading_tokens([h]) & own_tokens)
    ][:10]

    # Mention vs citation gap from stored AI answers
    ai_rows = store.query(
        "SELECT a.id, a.engine, a.answer FROM ai_answers a JOIN "
        "(SELECT MAX(id) AS mid FROM ai_answers WHERE lower(query)=? AND status='ok' GROUP BY engine) m "
        "ON a.id = m.mid ORDER BY a.engine", (kw,))
    mention_citation: dict[str, Any] = {}
    for a in ai_rows:
        cits = store.query("SELECT domain FROM ai_citations WHERE answer_id=? ORDER BY position", (a["id"],))
        cited = any(domain_of(c["domain"]) == own for c in cits)
        mentioned = brand_mentioned(a.get("answer") or "", own)
        mention_citation[a["engine"]] = {
            "cited": cited,
            "mentioned": mentioned,
            "mention_without_citation": bool(mentioned and not cited),
        }

    return {
        "keyword": kw,
        "own_domain": own,
        "country": country,
        "standard": "SEO-GEO-2027",
        "query_fanout_lattice": expand_fanout_queries(kw, country),
        "passage_extractability": {
            "competitors_measured": len(comp_audits),
            "competitor_avg_extractability_ratio": round(sum(extract_ratios) / len(extract_ratios), 3) if extract_ratios else None,
            "competitor_avg_fact_signals": round(sum(fact_counts) / len(fact_counts), 1) if fact_counts else None,
            "own_extractability_ratio": ((own_audit or {}).get("passages") or {}).get("extractability_ratio"),
            "own_fact_signals": ((own_audit or {}).get("passages") or {}).get("fact_signals"),
        },
        "information_gain": {
            "competitor_subtopics_to_beat": competitor_topics_missing_on_own,
            "own_missing_entity_anchors": sorted(ENTITY_ANCHOR_TYPES - set((own_audit or {}).get("entity_anchor_types") or [])),
            "own_deprecated_schema": (own_audit or {}).get("deprecated_schema_types") or [],
            "own_has_c2pa_provenance": bool((own_audit or {}).get("has_c2pa_provenance")),
            "competitor_deprecated_schema_seen": dict(deprecated_seen),
        },
        "ai_mention_vs_citation": mention_citation,
        "core_web_vitals": cwv_status(store, own_url),
    }
