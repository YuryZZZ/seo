"""2027 SEO/GEO Intelligence module:
- Query fan-out lattice generation (AI Mode / AI Overviews sub-intent coverage)
- Competitor information-gain delta (headings, factual density, passage extractability)
- Entity & deprecated-schema audit summary
- Core Web Vitals (INP < 200ms, LCP < 2500ms, CLS < 0.1) evaluation from stored page_speed rows
"""
from __future__ import annotations

import json
import math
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


def _finite_number(val: Any, *, allow_negative: bool = False, parse_str: bool = False) -> int | float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        try:
            f = float(val)
        except (ValueError, OverflowError):
            return None
        if not math.isfinite(f) or (not allow_negative and f < 0):
            return None
        return val
    if parse_str and isinstance(val, str):
        s = val.strip()
        if not s:
            return None
        try:
            f = float(s)
        except (ValueError, OverflowError):
            return None
        if not math.isfinite(f) or (not allow_negative and f < 0):
            return None
        return f
    return None


def _parse_json_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, (str, bytes, bytearray)):
        return {}
    if isinstance(raw, str) and not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _safe_domain_of(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        return ""
    try:
        return domain_of(value.strip())
    except (ValueError, TypeError):
        return ""


def _safe_latest_audit(store: Store, url: str) -> dict[str, Any] | None:
    if not isinstance(url, str) or not url.strip():
        return None
    try:
        data = _latest_audit(store, url)
    except (json.JSONDecodeError, TypeError, ValueError, KeyError):
        return None
    return data if isinstance(data, dict) else None


def _safe_str_list(val: Any) -> list[str]:
    if not isinstance(val, (list, tuple, set)):
        return []
    return [x for x in val if isinstance(x, str)]


def _heading_tokens(headings: Any) -> set[str]:
    out: set[str] = set()
    for h in _safe_str_list(headings):
        for tok in _TOK.findall(h.lower()):
            if tok not in _STOP:
                out.add(tok)
    return out


def cwv_status(store: Store, url: str | None) -> dict[str, Any]:
    """Evaluate stored Core Web Vitals (2027 thresholds: INP <= 200ms, LCP <= 2500ms, CLS <= 0.1).
    Emits PRE_PUBLISH_NO_FIELD_RUM when 28-day CrUX field p75 data is absent."""
    if not isinstance(url, str) or not url.strip():
        return {"available": False, "status": "PRE_PUBLISH_NO_FIELD_RUM", "url": None,
                "inp_ms": None, "lcp_ms": None, "cls": None, "passing": None}
    rows = store.query(
        "SELECT lab_performance_score, field_data_available, field_p75_json, fetched_at "
        "FROM page_speed WHERE url=? ORDER BY id DESC LIMIT 1", (url,))
    if not rows or not isinstance(rows[0], dict):
        return {"available": False, "status": "PRE_PUBLISH_NO_FIELD_RUM", "url": url,
                "inp_ms": None, "lcp_ms": None, "cls": None, "passing": None}
    row = rows[0]
    p75 = _parse_json_dict(row.get("field_p75_json"))
    inp = _finite_number(p75.get("INTERACTION_TO_NEXT_PAINT"))
    lcp = _finite_number(p75.get("LARGEST_CONTENTFUL_PAINT_MS"))
    cls_raw = _finite_number(p75.get("CUMULATIVE_LAYOUT_SHIFT_SCORE"))
    cls_val: int | float | None = None
    if cls_raw is not None:
        cls_val = _finite_number((cls_raw / 100.0) if cls_raw > 1 else cls_raw)
    lab_score = _finite_number(row.get("lab_performance_score"))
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
        "lab_performance_score": lab_score,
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
    kw = (keyword if isinstance(keyword, str) else "").strip().lower()
    country_str = country if isinstance(country, str) else ""
    own = _safe_domain_of(own_domain)
    top_n_num = _finite_number(top_n)
    top_n_int = max(0, int(top_n_num)) if top_n_num is not None else 10

    # Latest SERP results for keyword
    snaps = store.query(
        "SELECT MAX(id) AS id FROM serp_snapshots WHERE keyword=? AND country=? AND status='ok' GROUP BY engine",
        (kw, country_str),
    )
    sids = [r["id"] for r in snaps if isinstance(r, dict) and r.get("id") is not None]
    serp_rows: list[dict[str, Any]] = []
    if sids:
        marks = ",".join("?" * len(sids))
        raw_serp_rows = store.query(
            f"SELECT position, url, domain FROM serp_results WHERE snapshot_id IN ({marks}) "
            f"AND position <= ? ORDER BY position",
            (*sids, top_n_int),
        )
        serp_rows = [
            r for r in raw_serp_rows
            if isinstance(r, dict) and isinstance(r.get("url"), str) and r["url"].strip()
        ]

    own_url = next(
        (r["url"] for r in serp_rows if own and _safe_domain_of(r.get("domain") or r["url"]) == own),
        None,
    )
    comp_urls = list(dict.fromkeys(
        r["url"] for r in serp_rows if not own or _safe_domain_of(r.get("domain") or r["url"]) != own
    ))
    own_audit = _safe_latest_audit(store, own_url) if own_url else None
    comp_audits = [a for a in (_safe_latest_audit(store, u) for u in comp_urls) if a]

    # Passage extractability & information gain signals across competitors
    heading_counter: Counter[str] = Counter()
    schema_counter: Counter[str] = Counter()
    deprecated_seen: Counter[str] = Counter()
    extract_ratios: list[float] = []
    fact_counts: list[int] = []
    for a in comp_audits:
        p = a.get("passages") if isinstance(a.get("passages"), dict) else {}
        er = _finite_number(p.get("extractability_ratio"), parse_str=True)
        if er is not None:
            extract_ratios.append(float(er))
        fs = _finite_number(p.get("fact_signals"), parse_str=True)
        if fs is not None:
            fact_counts.append(int(fs))
        for h in _safe_str_list(p.get("headings")):
            h_clean = h.strip()
            if h_clean:
                heading_counter[h_clean] += 1
        for t in _safe_str_list(a.get("schema_types")):
            t_clean = t.strip()
            if not t_clean:
                continue
            schema_counter[t_clean] += 1
            if t_clean in DEPRECATED_SCHEMA_TYPES:
                deprecated_seen[t_clean] += 1

    own_passages = own_audit.get("passages") if isinstance(own_audit, dict) and isinstance(own_audit.get("passages"), dict) else {}
    own_headings = _safe_str_list(own_passages.get("headings"))
    own_tokens = _heading_tokens(own_headings)
    own_extract = _finite_number(own_passages.get("extractability_ratio"), parse_str=True)
    own_facts = _finite_number(own_passages.get("fact_signals"), parse_str=True)
    own_entity_anchors = set(_safe_str_list((own_audit or {}).get("entity_anchor_types")))
    own_deprecated_schema = _safe_str_list((own_audit or {}).get("deprecated_schema_types"))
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
        if not isinstance(a, dict) or not isinstance(a.get("engine"), str) or not a["engine"].strip():
            continue
        cits = store.query("SELECT domain FROM ai_citations WHERE answer_id=? ORDER BY position", (a.get("id"),))
        cited = bool(own) and any(
            isinstance(c, dict) and _safe_domain_of(c.get("domain")) == own
            for c in cits
        )
        ans_text = a.get("answer") if isinstance(a.get("answer"), str) else ""
        mentioned = bool(own) and brand_mentioned(ans_text, own)
        mention_citation[a["engine"]] = {
            "cited": cited,
            "mentioned": mentioned,
            "mention_without_citation": bool(mentioned and not cited),
        }

    return {
        "keyword": kw,
        "own_domain": own,
        "country": country_str,
        "standard": "SEO-GEO-2027",
        "query_fanout_lattice": expand_fanout_queries(kw, country_str),
        "passage_extractability": {
            "competitors_measured": len(comp_audits),
            "competitor_avg_extractability_ratio": round(sum(extract_ratios) / len(extract_ratios), 3) if extract_ratios else None,
            "competitor_avg_fact_signals": round(sum(fact_counts) / len(fact_counts), 1) if fact_counts else None,
            "own_extractability_ratio": float(own_extract) if own_extract is not None else None,
            "own_fact_signals": int(own_facts) if own_facts is not None else None,
        },
        "information_gain": {
            "competitor_subtopics_to_beat": competitor_topics_missing_on_own,
            "own_missing_entity_anchors": sorted(ENTITY_ANCHOR_TYPES - own_entity_anchors),
            "own_deprecated_schema": own_deprecated_schema,
            "own_has_c2pa_provenance": bool((own_audit or {}).get("has_c2pa_provenance")),
            "competitor_deprecated_schema_seen": dict(deprecated_seen),
        },
        "ai_mention_vs_citation": mention_citation,
        "core_web_vitals": cwv_status(store, own_url),
    }
