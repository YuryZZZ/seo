"""HANDOFF.md-compliant export & validation built strictly from Store rows.

Produces per-page ``page-<id>.json`` case payloads (``_meta``, ``user_input``,
``research_brief``) and lightweight ``handoff-map`` summaries using only
persisted database tables (SQLite or Cloud SQL PostgreSQL). Performs zero local
filesystem reads, zero outbound network calls, and zero paid API calls.
"""
from __future__ import annotations

import io
import json
import math
import re
import statistics
import urllib.parse
import zipfile
from collections import Counter
from typing import Any

from . import export_brief
from .competitors import COMPARE, _safe_metric, _safe_str_list
from .models import utcnow
from .page_audit import domain_of
from .store import Store

PRIORITIES = ("high", "medium", "low")
PRIORITY_RANK = {"high": 0, "medium": 1, "low": 2}
OWNER_SOURCE = "entered by the site owner in Search Silo"
PLACEHOLDER_RE = re.compile(r"\b(todo|tbd|lorem)\b", re.IGNORECASE)
TOPICS_RE = re.compile(r"Topics: (.+?)\.(?=\s+[A-Z]|\s*$)")
MAIN_KEYWORD_RE = re.compile(r"Main keyword:(.*?)\.(?=\s|$)")
TYPE_NAMES = {str: "text", bool: "true or false", list: "a list", dict: "an object"}
SHAPE: dict[str, Any] = {
    "_meta": {"label": str, "created_at": str, "map_page": str, "priority": str, "synthetic": bool},
    "user_input": {"raw_brief": str, "first_party_evidence": list},
    "research_brief": {
        "keyword": str,
        "own_domain": str,
        "country": str,
        "generated_at": str,
        "data_completeness": dict,
        "serp": dict,
        "own": dict,
        "competitors": list,
        "benchmark": dict,
        "gaps": list,
        "ai_citations": dict,
        "missing_data": list,
    },
}

COUNTRY_NAMES = {
    "gb": "United Kingdom",
    "uk": "United Kingdom",
    "us": "United States",
    "ie": "Ireland",
    "es": "Spain",
    "au": "Australia",
    "ca": "Canada",
    "de": "Germany",
    "fr": "France",
}
_PAGE_ID_MAX = 80
_TOP_N = 10


# ---------------------------------------------------------------- contract checker


def check_handoff_case(page: dict) -> list[str]:
    """Standalone HANDOFF.md contract check. Empty list means the case is valid."""
    problems = _shape(page, SHAPE, "")
    if not isinstance(page, dict):
        return problems
    meta = _dict(page, "_meta")
    ui = _dict(page, "user_input")
    rb = _dict(page, "research_brief")
    if isinstance(meta.get("priority"), str) and meta["priority"] not in PRIORITIES:
        problems.append(f"_meta.priority is '{meta['priority']}', but it must be high, medium or low.")
    problems += _keyword_problems(ui, rb)
    problems += _section_problems(ui)
    problems += _url_problems(ui, rb)
    problems += _evidence_problems(ui)
    problems += _placeholder_problems(page, "")
    problems += _statistic_problems(rb)
    return problems


def _dict(obj: Any, key: str) -> dict[str, Any]:
    val = obj.get(key) if isinstance(obj, dict) else None
    return val if isinstance(val, dict) else {}


def _list(obj: Any, key: str) -> list[Any]:
    val = obj.get(key) if isinstance(obj, dict) else None
    return val if isinstance(val, list) else []


def _value(obj: Any, key: str) -> Any:
    return obj.get(key) if isinstance(obj, dict) else None


def _shape(obj: Any, spec: dict[str, Any], where: str) -> list[str]:
    if not isinstance(obj, dict):
        return [f"{where or 'The case'} should be an object."]
    out: list[str] = []
    for key, want in spec.items():
        name = f"{where}.{key}" if where else key
        if key not in obj:
            out.append(f"{name} is missing.")
        elif isinstance(want, dict):
            out += _shape(obj[key], want, name)
        elif want is bool and not isinstance(obj[key], bool):
            out.append(f"{name} should be {TYPE_NAMES[want]}, found {type(obj[key]).__name__}.")
        elif want is not bool and (not isinstance(obj[key], want) or isinstance(obj[key], bool)):
            out.append(f"{name} should be {TYPE_NAMES[want]}, found {type(obj[key]).__name__}.")
    return out


def _keyword_problems(ui: dict[str, Any], rb: dict[str, Any]) -> list[str]:
    out: list[str] = []
    kw = rb.get("keyword")
    if isinstance(kw, str) and not kw.strip():
        out.append("The primary keyword (research_brief.keyword) is empty.")
    raw = ui.get("raw_brief")
    if isinstance(raw, str):
        main = MAIN_KEYWORD_RE.search(raw)
        if main is None:
            out.append("The brief has no 'Main keyword' sentence.")
        elif not main.group(1).strip():
            out.append("The 'Main keyword' in the brief is empty.")
    return out


def _sections(raw: str) -> list[str]:
    found = TOPICS_RE.search(raw)
    return [s.strip() for s in found.group(1).split(";") if s.strip()] if found else []


def _section_problems(ui: dict[str, Any]) -> list[str]:
    raw = ui.get("raw_brief")
    if not isinstance(raw, str):
        return []
    names = _sections(raw)
    if not names:
        return ["The brief has no Topics list, so there are no section names to check."]
    counts = Counter(n.lower() for n in names)
    return [
        f'Section name "{d}" appears more than once in Topics (case does not matter).'
        for d in sorted(k for k, n in counts.items() if n > 1)
    ]


def _urls(ui: dict[str, Any], rb: dict[str, Any]) -> list[tuple[str, Any]]:
    found: list[tuple[str, Any]] = []
    engines = _dict(rb, "serp").get("engines")
    for engine, rows in (engines if isinstance(engines, dict) else {}).items():
        for i, row in enumerate(rows if isinstance(rows, list) else []):
            found.append((f"research_brief.serp.engines.{engine}[{i}].url", _value(row, "url")))
    for i, comp in enumerate(_list(rb, "competitors")):
        found.append((f"research_brief.competitors[{i}].url", _value(comp, "url")))
    ranking = _dict(rb, "own").get("ranking_url")
    if ranking is not None:
        found.append(("research_brief.own.ranking_url", ranking))
    if "site_url" in ui:
        found.append(("user_input.site_url", ui["site_url"]))
    return found


def _url_problems(ui: dict[str, Any], rb: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for where, url in _urls(ui, rb):
        if not (isinstance(url, str) and url.startswith(("http://", "https://"))):
            out.append(f"{where} is not a web address starting with http:// or https://: {url!r}.")
    return out


def _evidence_problems(ui: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for i, item in enumerate(_list(ui, "first_party_evidence")):
        where = f"user_input.first_party_evidence[{i}]"
        if not isinstance(item, dict) or item.get("type") != "owner_statement":
            out.append(f"{where} is not an owner statement.")
        elif not isinstance(item.get("statement"), str) or not item["statement"].strip():
            out.append(f"{where} has no statement text.")
        elif item.get("source") != OWNER_SOURCE:
            out.append(f"{where} does not say it was entered by the site owner.")
    return out


def _placeholder_problems(value: Any, where: str) -> list[str]:
    if isinstance(value, dict):
        return [p for k, v in value.items() for p in _placeholder_problems(v, f"{where}.{k}" if where else k)]
    if isinstance(value, list):
        return [p for i, v in enumerate(value) for p in _placeholder_problems(v, f"{where}[{i}]")]
    if isinstance(value, str):
        found = PLACEHOLDER_RE.search(value)
        if found:
            return [f"{where or 'The case'} contains placeholder text '{found.group(0)}'."]
    return []


def _same(a: Any, b: Any) -> bool:
    numbers = (int, float)
    if isinstance(a, bool) or isinstance(b, bool) or not isinstance(a, numbers) or not isinstance(b, numbers):
        return a == b
    return abs(a - b) < 1e-6


def _statistic_problems(rb: dict[str, Any]) -> list[str]:
    comps = [c for c in _list(rb, "competitors") if isinstance(c, dict)]
    measured = [c for c in comps if c.get("word_count") is not None]
    bench = _dict(rb, "benchmark")
    return _gap_problems(rb, bench) + _own_problems(rb) + _completeness_problems(rb, measured)


def _gap_problems(rb: dict[str, Any], bench: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for i, gap in enumerate(_list(rb, "gaps")):
        if not isinstance(gap, dict):
            continue
        where = f"research_brief.gaps[{i}]"
        issue = gap.get("issue")
        if "competitor_median" in gap and isinstance(issue, str) and issue in bench:
            if not _same(gap["competitor_median"], bench[issue]):
                out.append(
                    f"{where} gives a competitor median of {gap['competitor_median']}, "
                    f"but the benchmark for {issue} is {bench[issue]}."
                )
    return out


def _safe_domain_of(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        return ""
    try:
        return domain_of(value.strip())
    except (ValueError, TypeError):
        return ""


def _own_problems(rb: dict[str, Any]) -> list[str]:
    out: list[str] = []
    own = _dict(rb, "own")
    own_domain = _safe_domain_of(rb.get("own_domain") or "")
    engines = _dict(rb, "serp").get("engines")
    engines = engines if isinstance(engines, dict) else {}
    for engine, pos in _dict(own, "positions").items():
        rows = engines.get(engine) if isinstance(engines.get(engine), list) else []
        if not any(
            isinstance(r, dict)
            and r.get("position") == pos
            and _safe_domain_of(r.get("domain") or r.get("url") or "") == own_domain
            for r in rows
        ):
            out.append(
                f"own.positions.{engine} is {pos}, but the SERP list in the file has no own-domain result there."
            )
    for engine, entry in _dict(rb, "ai_citations").items():
        if isinstance(entry, dict):
            domains = entry.get("cited_domains") or []
            expected = any(_safe_domain_of(d) == own_domain for d in domains if isinstance(d, str))
            if entry.get("own_cited") != expected:
                out.append(f"ai_citations.{engine}.own_cited does not match its cited_domains.")
    return out


def _completeness_problems(rb: dict[str, Any], measured: list[dict[str, Any]]) -> list[str]:
    own = _dict(rb, "own")
    engines = _dict(rb, "serp").get("engines")
    has_serp = isinstance(engines, dict) and any(isinstance(rows, list) and rows for rows in engines.values())
    expected = {
        "serp": has_serp,
        "competitor_pages": bool(measured),
        "owned_metrics": own.get("search_console") is not None,
        "ai_citations": bool(_dict(rb, "ai_citations")),
    }
    dc = _dict(rb, "data_completeness")
    out: list[str] = []
    for flag, want in expected.items():
        have = dc.get(flag)
        if not isinstance(have, bool):
            out.append(f"data_completeness.{flag} is missing or not true/false.")
        elif have != want:
            out.append(f"data_completeness.{flag} is {have}, but the rest of the file says {want}.")
    return out


# ---------------------------------------------------------------- helpers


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


def _is_valid_http_url(url: Any) -> bool:
    if not isinstance(url, str):
        return False
    s = url.strip()
    if not s.startswith(("http://", "https://")):
        return False
    if any(ch.isspace() or ch in "<>\x00" for ch in s):
        return False
    parts = _safe_urlsplit(s)
    return parts is not None and parts.scheme in ("http", "https") and bool(parts.netloc) and bool(parts.hostname)


def _has_placeholder(text: Any) -> bool:
    return isinstance(text, str) and bool(PLACEHOLDER_RE.search(text))


def _scrub_placeholders(text: Any) -> str:
    if not isinstance(text, str):
        return ""
    cleaned = PLACEHOLDER_RE.sub("", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _clean_sentence_text(text: Any) -> str:
    if not isinstance(text, str):
        return ""
    cleaned = text.replace("<", "").replace(">", "")
    cleaned = _scrub_placeholders(cleaned)
    return cleaned.strip()


def _clean_topic_item(text: Any) -> str:
    s = _clean_sentence_text(text)
    if not s:
        return ""
    # Prevent Topics: regex `.+?\. (?=[A-Z]|$)` from splitting mid-topic
    s = s.replace(";", ",")
    s = re.sub(r"\(\s*\)", "", s)
    s = re.sub(r"\.(?=\s+[A-Z]|\s*$)", "", s)
    return re.sub(r"\s+", " ", s).strip(" .;,:")


def _clean_keyword_item(text: Any) -> str:
    s = _clean_sentence_text(text)
    return re.sub(r"\s+", " ", s).strip(" .;")


def _slugify_id(raw: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", (raw or "").strip().lower()).strip("-")[:_PAGE_ID_MAX].strip("-")
    return base or "page"


def _derive_base_page_id(row: dict[str, Any], brief: dict[str, Any], silo_node: dict[str, Any] | None) -> str:
    url_path = ""
    for candidate in (
        brief.get("url_path"),
        (silo_node or {}).get("slug"),
    ):
        if isinstance(candidate, str) and candidate.strip():
            url_path = candidate.strip()
            break
    if not url_path:
        for url_cand in (brief.get("canonical_url"), (silo_node or {}).get("canonical_url")):
            if not _is_valid_http_url(url_cand):
                continue
            parts = _safe_urlsplit(url_cand)
            if parts is not None and parts.path:
                url_path = parts.path
                break
    if url_path:
        stripped = url_path.strip("/")
        if not stripped:
            return "home"
        return _slugify_id(stripped)
    if isinstance(row.get("slug"), str) and row["slug"].strip():
        return _slugify_id(row["slug"])
    return _slugify_id(str(row.get("keyword") or brief.get("keyword") or "page"))


def _dedup_page_id(base: str, used: set[str]) -> str:
    pid = base
    n = 1
    while pid in used:
        n += 1
        suffix = f"-{n}"
        pid = base[: _PAGE_ID_MAX - len(suffix)].rstrip("-") + suffix
    used.add(pid)
    return pid


def _resolve_priority(brief: dict[str, Any], silo_node: dict[str, Any] | None, silo_meta: dict[str, Any] | None) -> str:
    role = str(brief.get("page_role") or (silo_node or {}).get("page_role") or "").strip().lower()
    tier = str(brief.get("commercial_tier") or (silo_meta or {}).get("commercial_tier") or "").strip().lower()
    intent = str(brief.get("search_intent") or (silo_node or {}).get("intent") or "").strip().lower()
    if role in ("guide", "calculator_tool") or (
        "supporting" in tier and role not in ("silo_hub", "planned_money_spoke")
    ):
        return "low"
    if role in ("silo_hub", "planned_money_spoke") or "tier 1" in tier or intent == "transactional_pillar":
        return "high"
    if role in ("commercial_subservice", "core_trust") or intent in (
        "commercial",
        "commercial_investigation",
        "transactional",
        "urgent_dispute",
        "local",
    ):
        return "medium"
    return "low"


def _sanitize_json_value(val: Any) -> Any:
    if isinstance(val, float):
        return val if math.isfinite(val) else None
    if isinstance(val, dict):
        return {k: _sanitize_json_value(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_sanitize_json_value(v) for v in val]
    return val


def _nonneg_metric(val: Any) -> int | float:
    m = _safe_metric(val)
    if isinstance(m, bool) or not isinstance(m, (int, float)):
        return 0
    try:
        if not math.isfinite(float(m)):
            return 0
    except OverflowError:
        return 0
    return m if m >= 0 else 0


def _finite_nonneg(val: Any) -> int | float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return 0
    try:
        if not math.isfinite(float(val)):
            return 0
    except OverflowError:
        return 0
    return val if val >= 0 else 0


def _parse_json_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return _sanitize_json_value(raw)
    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return _sanitize_json_value(parsed) if isinstance(parsed, dict) else {}


def _load_silo_index(silo_map: dict[str, Any] | None) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Return (by_keyword, by_slug, silo_by_slug) from stored site_silo_maps."""
    by_kw: dict[str, dict[str, Any]] = {}
    by_slug: dict[str, dict[str, Any]] = {}
    silo_by_slug: dict[str, dict[str, Any]] = {}
    if not isinstance(silo_map, dict):
        return by_kw, by_slug, silo_by_slug
    for silo in silo_map.get("silos") or []:
        if not isinstance(silo, dict):
            continue
        pillar = silo.get("pillar")
        if isinstance(pillar, dict):
            p_node = dict(pillar)
            p_node.setdefault("page_role", "silo_hub")
            pk = str(p_node.get("primary_keyword") or "").strip().lower()
            pslug = str(p_node.get("slug") or "").strip()
            if pk and pk not in by_kw:
                by_kw[pk] = p_node
            if pslug:
                by_slug[pslug] = p_node
                silo_by_slug[pslug] = silo
        for sub in silo.get("subtopics") or []:
            if not isinstance(sub, dict):
                continue
            sk = str(sub.get("primary_keyword") or "").strip().lower()
            sslug = str(sub.get("slug") or "").strip()
            if sk and sk not in by_kw:
                by_kw[sk] = sub
            if sslug:
                by_slug[sslug] = sub
                silo_by_slug[sslug] = silo
    return by_kw, by_slug, silo_by_slug


# ---------------------------------------------------------------- bulk Store loaders


def _load_serp_data(
    store: Store, own: str, *, country: str | None = None
) -> tuple[
    dict[tuple[str, str], dict[str, dict[str, Any]]],
    dict[tuple[str, str], dict[str, str]],
    dict[int, list[dict[str, Any]]],
    dict[str, list[str]],
]:
    """Load latest ok snapshots, failed engine statuses, SERP results, and countries per keyword."""
    scoped = bool(store.site_domain)
    sdom = store.site_domain or own

    def _query_snaps(only_ok: bool) -> list[dict[str, Any]]:
        status_sql = " AND status='ok'" if only_ok else ""
        ctry_sql = " AND country=?" if country else ""
        base_params: tuple[Any, ...] = (country,) if country else ()
        if scoped:
            sub = (
                f"SELECT MAX(id) AS mid FROM serp_snapshots "
                f"WHERE site_domain=?{ctry_sql}{status_sql} GROUP BY keyword, country, engine"
            )
            params: tuple[Any, ...] = (sdom, *base_params)
        else:
            sub = (
                f"SELECT MAX(id) AS mid FROM serp_snapshots "
                f"WHERE site_domain IN (?, ''){ctry_sql}{status_sql} GROUP BY keyword, country, engine"
            )
            params = (own, *base_params)
        cols = "s.id, s.keyword, s.country, s.engine, s.extras_json" if only_ok else "s.keyword, s.country, s.engine, s.status"
        return store.query(
            f"SELECT {cols} FROM serp_snapshots s JOIN ({sub}) m ON s.id = m.mid",
            params,
        )

    ok_rows = _query_snaps(True)
    last_rows = _query_snaps(False)

    ok_by_kc: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
    countries_by_kw: dict[str, list[str]] = {}
    snap_ids: list[int] = []
    for r in ok_rows:
        kw = str(r.get("keyword") or "").strip().lower()
        ctry = str(r.get("country") or "").strip().lower()
        eng = str(r.get("engine") or "").strip()
        if not kw or not ctry or not eng:
            continue
        ok_by_kc.setdefault((kw, ctry), {})[eng] = r
        if ctry not in countries_by_kw.setdefault(kw, []):
            countries_by_kw[kw].append(ctry)
        if r.get("id") is not None:
            snap_ids.append(int(r["id"]))

    failed_by_kc: dict[tuple[str, str], dict[str, str]] = {}
    for r in last_rows:
        kw = str(r.get("keyword") or "").strip().lower()
        ctry = str(r.get("country") or "").strip().lower()
        eng = str(r.get("engine") or "").strip()
        if not kw or not ctry or not eng:
            continue
        if eng not in ok_by_kc.get((kw, ctry), {}):
            failed_by_kc.setdefault((kw, ctry), {})[eng] = str(r.get("status") or "error")

    results_by_sid: dict[int, list[dict[str, Any]]] = {}
    for i in range(0, len(snap_ids), 400):
        chunk = snap_ids[i : i + 400]
        marks = ",".join("?" * len(chunk))
        res_rows = store.query(
            f"SELECT snapshot_id, position, url, domain, title FROM serp_results "
            f"WHERE snapshot_id IN ({marks}) ORDER BY position, snapshot_id",
            tuple(chunk),
        )
        for rr in res_rows:
            results_by_sid.setdefault(int(rr["snapshot_id"]), []).append(rr)

    return ok_by_kc, failed_by_kc, results_by_sid, countries_by_kw


def _load_audits_by_url(store: Store, urls: list[str]) -> dict[str, dict[str, Any]]:
    """Load latest status='ok' page_audits data_json keyed by url (batched for SQLite & Postgres)."""
    out: dict[str, dict[str, Any]] = {}
    uniq = list(dict.fromkeys(u for u in urls if isinstance(u, str) and u.strip()))
    for i in range(0, len(uniq), 400):
        chunk = uniq[i : i + 400]
        marks = ",".join("?" * len(chunk))
        rows = store.query(
            f"SELECT id, url, data_json FROM page_audits WHERE status='ok' AND url IN ({marks}) ORDER BY id DESC",
            tuple(chunk),
        )
        for r in rows:
            u = r.get("url")
            if not u or u in out:
                continue
            parsed = _parse_json_dict(r.get("data_json"))
            if parsed:
                out[u] = parsed
    return out


def _load_ai_citations(store: Store, own: str) -> dict[str, dict[str, dict[str, Any]]]:
    """Load latest ok AI answer citations per (query_lower -> engine -> {own_cited, cited_domains})."""
    scoped = bool(store.site_domain)
    sdom = store.site_domain or own
    if scoped:
        answers = store.query(
            "SELECT a.id, lower(a.query) AS q_lower, a.engine FROM ai_answers a JOIN "
            "(SELECT MAX(id) AS mid FROM ai_answers WHERE site_domain=? AND status='ok' "
            "GROUP BY lower(query), engine) m ON a.id = m.mid ORDER BY a.engine",
            (sdom,),
        )
    else:
        answers = store.query(
            "SELECT a.id, lower(a.query) AS q_lower, a.engine FROM ai_answers a JOIN "
            "(SELECT MAX(id) AS mid FROM ai_answers WHERE site_domain IN (?, '') AND status='ok' "
            "GROUP BY lower(query), engine) m ON a.id = m.mid ORDER BY a.engine",
            (own,),
        )
    if not answers:
        return {}
    aid_to_meta = {int(a["id"]): (str(a["q_lower"] or "").strip(), str(a["engine"] or "").strip()) for a in answers}
    cits_by_aid: dict[int, list[str]] = {}
    aids = list(aid_to_meta)
    for i in range(0, len(aids), 400):
        chunk = aids[i : i + 400]
        marks = ",".join("?" * len(chunk))
        rows = store.query(
            f"SELECT answer_id, domain FROM ai_citations WHERE answer_id IN ({marks}) ORDER BY position",
            tuple(chunk),
        )
        for r in rows:
            d = r.get("domain")
            if isinstance(d, str) and d.strip() and not _has_placeholder(d):
                cits_by_aid.setdefault(int(r["answer_id"]), []).append(d.strip())

    out: dict[str, dict[str, dict[str, Any]]] = {}
    for aid, (kw, engine) in aid_to_meta.items():
        if not kw or not engine:
            continue
        domains = list(dict.fromkeys(cits_by_aid.get(aid, [])))
        out.setdefault(kw, {})[engine] = {
            "own_cited": any(_safe_domain_of(d) == own for d in domains),
            "cited_domains": domains,
        }
    return out


def _load_owned_metrics(store: Store, own: str) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    """Load latest window GSC rows by query and latest window GSC AI rows for own_domain."""
    scoped = bool(store.site_domain)
    sdom = store.site_domain or own
    if scoped:
        raw_gsc = store.query(
            "SELECT id, site, start_date, end_date, query, page, clicks, impressions, position "
            "FROM owned_metrics WHERE source='gsc' AND site_domain=? ORDER BY id",
            (sdom,),
        )
        raw_ai = store.query(
            "SELECT id, site, start_date, end_date, query, page, clicks "
            "FROM owned_metrics WHERE source='gsc_ai' AND site_domain=? ORDER BY id",
            (sdom,),
        )
    else:
        raw_gsc = store.query(
            "SELECT id, site, start_date, end_date, query, page, clicks, impressions, position "
            "FROM owned_metrics WHERE source='gsc' AND site_domain IN (?, '') ORDER BY id",
            (own,),
        )
        raw_ai = store.query(
            "SELECT id, site, start_date, end_date, query, page, clicks "
            "FROM owned_metrics WHERE source='gsc_ai' AND site_domain IN (?, '') ORDER BY id",
            (own,),
        )

    gsc_own = [r for r in raw_gsc if export_brief._site_domain(r.get("site") or "") == own]
    gsc_by_kw: dict[str, list[dict[str, Any]]] = {}
    for r in gsc_own:
        q = str(r.get("query") or "").strip().lower()
        if q:
            gsc_by_kw.setdefault(q, []).append(r)
    for q in list(gsc_by_kw):
        gsc_by_kw[q] = export_brief._latest_window_rows(gsc_by_kw[q])

    ai_own = export_brief._latest_window_rows(
        [r for r in raw_ai if export_brief._site_domain(r.get("site") or "") == own]
    )
    return gsc_by_kw, ai_own


# ---------------------------------------------------------------- case assembly


def _build_raw_brief(
    *,
    own: str,
    kw: str,
    label: str,
    used_country: str,
    language: str,
    brief: dict[str, Any],
    silo_node: dict[str, Any] | None,
    silo_map: dict[str, Any] | None,
    by_slug: dict[str, dict[str, Any]],
    paa: list[str],
    related: list[str],
    gaps: list[dict[str, Any]],
) -> str:
    site_obj = (silo_map or {}).get("site") if isinstance((silo_map or {}).get("site"), dict) else {}
    wrp = brief.get("waterfall_ready_payload") if isinstance(brief.get("waterfall_ready_payload"), dict) else {}

    wrp_desc = _clean_sentence_text(wrp.get("overall_site_description"))
    if wrp_desc:
        site_desc = wrp_desc
    else:
        fallback_desc = (
            f"{site_obj.get('brand')} ({own})"
            if site_obj.get("brand")
            else f"{own} website"
        )
        site_desc = _clean_sentence_text(fallback_desc) or f"{own} website"
        if site_obj.get("audience"):
            aud = _clean_sentence_text(site_obj["audience"])
            if aud:
                site_desc = f"{site_desc} serving {aud}"

    page_type = "main_service_page"
    for pt_cand in (
        wrp.get("content_type_profile"),
        (silo_node or {}).get("page_type"),
        brief.get("page_role"),
    ):
        cleaned_pt = _clean_keyword_item(pt_cand)
        if cleaned_pt:
            page_type = cleaned_pt
            break

    clean_kw = _clean_keyword_item(kw) or kw.strip().lower()

    # Topics: case-insensitive deduplicated section names (never empty)
    topic_candidates: list[str] = []
    content_spec = (silo_node or {}).get("content_spec") if isinstance((silo_node or {}).get("content_spec"), dict) else {}
    for src in (
        brief.get("information_gain_hooks"),
        content_spec.get("information_gain_hooks"),
        brief.get("uk_statutory_and_contract_anchors"),
        (silo_node or {}).get("uk_statutory_and_contract_anchors"),
    ):
        if isinstance(src, list):
            topic_candidates.extend(str(x) for x in src if isinstance(x, str))

    seen_topics: set[str] = set()
    topics: list[str] = []
    for raw_t in topic_candidates:
        t = _clean_topic_item(raw_t)
        if t and t.lower() not in seen_topics:
            seen_topics.add(t.lower())
            topics.append(t)
        if len(topics) >= 14:
            break
    if not topics:
        for fallback in (label, clean_kw, f"{clean_kw} overview"):
            t = _clean_topic_item(fallback)
            if t and t.lower() not in seen_topics:
                seen_topics.add(t.lower())
                topics.append(t)

    # Gap topics: Cover what ranking pages miss
    gap_topics: list[str] = []
    seen_gaps: set[str] = set()
    raw_gap_sources: list[str] = []
    if isinstance(brief.get("competitor_gaps"), list):
        raw_gap_sources.extend(str(x) for x in brief["competitor_gaps"] if isinstance(x, str))
    for g in gaps:
        if isinstance(g, dict) and g.get("issue") == "schema_types_missing" and isinstance(g.get("detail"), list):
            raw_gap_sources.append("structured data: " + ", ".join(str(x) for x in g["detail"]))
    for raw_g in raw_gap_sources:
        gt = _clean_topic_item(raw_g)
        if gt and gt.lower() not in seen_gaps:
            seen_gaps.add(gt.lower())
            gap_topics.append(gt)
        if len(gap_topics) >= 5:
            break

    # Also answer these searches
    also_searches: list[str] = []
    seen_also: set[str] = {clean_kw.lower()}
    also_candidates: list[str] = []
    for src in (
        brief.get("secondary_keywords"),
        (silo_node or {}).get("secondary_keywords"),
        brief.get("google_uk_autocomplete_keywords"),
        related,
    ):
        if isinstance(src, list):
            also_candidates.extend(str(x) for x in src if isinstance(x, str))
    for raw_a in also_candidates:
        a = _clean_keyword_item(raw_a)
        if a and a.lower() not in seen_also:
            seen_also.add(a.lower())
            also_searches.append(a)
        if len(also_searches) >= 12:
            break

    # Questions people search
    questions: list[str] = []
    seen_q: set[str] = set()
    q_candidates: list[str] = []
    for src in (
        brief.get("ai_query_fanout"),
        (silo_node or {}).get("query_fanout"),
        paa,
    ):
        if isinstance(src, list):
            q_candidates.extend(str(x) for x in src if isinstance(x, str))
    for raw_q in q_candidates:
        q = _clean_topic_item(raw_q)
        if q and q.lower() not in seen_q:
            seen_q.add(q.lower())
            questions.append(q)
        if len(questions) >= 10:
            break

    # Link to these pages of the same site
    links: list[str] = []
    seen_links: set[str] = set()
    linking = brief.get("internal_linking") if isinstance(brief.get("internal_linking"), dict) else {}
    link_slugs: list[str] = []
    if isinstance(linking.get("parent_hub"), str) and linking["parent_hub"].strip():
        link_slugs.append(linking["parent_hub"].strip())
    for key in ("sibling_spokes", "bound_guides", "bound_tools", "cross_silo_escalation"):
        vals = linking.get(key)
        if isinstance(vals, list):
            link_slugs.extend(str(v).strip() for v in vals if isinstance(v, str) and v.strip())
    if not link_slugs and silo_node and isinstance(silo_map, dict):
        own_slug = str(silo_node.get("slug") or "").strip()
        for edge in silo_map.get("internal_linking_graph") or []:
            if isinstance(edge, dict) and edge.get("from") == own_slug and isinstance(edge.get("to"), str):
                link_slugs.append(edge["to"].strip())

    current_slug = str(brief.get("url_path") or (silo_node or {}).get("slug") or "").strip()
    for lslug in link_slugs:
        if lslug == current_slug:
            continue
        target_node = by_slug.get(lslug)
        target_name = ""
        if isinstance(target_node, dict):
            target_name = str(target_node.get("title") or target_node.get("primary_keyword") or "")
        if not target_name:
            target_name = lslug.strip("/").rsplit("/", 1)[-1].replace("-", " ")
        cleaned_name = _clean_topic_item(target_name)
        if cleaned_name and cleaned_name.lower() not in seen_links:
            seen_links.add(cleaned_name.lower())
            links.append(cleaned_name)
        if len(links) >= 6:
            break

    outcome = _clean_sentence_text(site_obj.get("audience") or "")
    market_country = COUNTRY_NAMES.get(used_country.lower(), used_country.upper())
    market_lang = _clean_keyword_item(language or site_obj.get("language") or "en") or "en"

    parts = [
        f"Site: {site_desc}.",
        f"Page type: {page_type}.",
        f"Main keyword: {clean_kw}.",
        f"Topics: {'; '.join(topics)}.",
    ]
    if gap_topics:
        parts.append(f"Cover what ranking pages miss: {'; '.join(gap_topics)}.")
    if also_searches:
        parts.append(f"Also answer these searches: {'; '.join(also_searches)}.")
    if questions:
        parts.append(f"Questions people search: {'; '.join(questions)}.")
    if links:
        parts.append(f"Link to these pages of the same site: {'; '.join(links)}.")
    if outcome:
        parts.append(f"Target outcome: {outcome}.")
    parts.append(f"Market: {market_country}, {market_lang}.")

    raw_brief = re.sub(r"\.\.(?=\s|$)", ".", " ".join(parts))
    raw_brief = raw_brief.replace("<", "").replace(">", "")
    raw_brief = _scrub_placeholders(raw_brief)
    return raw_brief


def _build_one_case(
    *,
    store: Store,
    own: str,
    page_id: str,
    row: dict[str, Any],
    silo_node: dict[str, Any] | None,
    silo_meta: dict[str, Any] | None,
    silo_map: dict[str, Any] | None,
    by_slug: dict[str, dict[str, Any]],
    ok_by_kc: dict[tuple[str, str], dict[str, dict[str, Any]]],
    failed_by_kc: dict[tuple[str, str], dict[str, str]],
    results_by_sid: dict[int, list[dict[str, Any]]],
    countries_by_kw: dict[str, list[str]],
    audits_by_url: dict[str, dict[str, Any]],
    ai_by_kw: dict[str, dict[str, dict[str, Any]]],
    gsc_by_kw: dict[str, list[dict[str, Any]]],
    ai_own_rows: list[dict[str, Any]],
    country_arg: str | None,
) -> dict[str, Any]:
    brief = row.get("brief") if isinstance(row.get("brief"), dict) else {}
    kw = str(row.get("keyword") or brief.get("keyword") or "").strip().lower()
    row_country = str(row.get("country") or brief.get("country") or "").strip().lower()
    present_countries = countries_by_kw.get(kw, [])

    if country_arg is not None:
        used_country = country_arg
    elif row_country and (row_country in present_countries or not present_countries):
        used_country = row_country
    elif present_countries:
        used_country = present_countries[0]
    else:
        used_country = row_country or "gb"

    missing: list[str] = []
    if country_arg is None and len(present_countries) > 1:
        missing.append(
            f"keyword has snapshots for several countries ({', '.join(present_countries)}); this brief uses {used_country}"
        )

    ok_snaps = ok_by_kc.get((kw, used_country), {})
    failed_snaps = failed_by_kc.get((kw, used_country), {})

    # SERP engines (prefer real serp_snapshots/serp_results rows; fallback to stored brief.serp if snapshot rows absent)
    engines: dict[str, list[dict[str, Any]]] = {}
    kept_rows: list[dict[str, Any]] = []
    for engine in sorted(ok_snaps):
        snap = ok_snaps[engine]
        s_rows = results_by_sid.get(int(snap["id"]), [])
        eng_items: list[dict[str, Any]] = []
        for r in s_rows:
            pos = r.get("position")
            url = str(r.get("url") or "").strip()
            if isinstance(pos, bool) or not isinstance(pos, int) or pos < 1 or pos > _TOP_N:
                continue
            if not _is_valid_http_url(url) or _has_placeholder(url):
                continue
            dom = _safe_domain_of(r.get("domain") or url) or _safe_domain_of(url)
            if not dom or _has_placeholder(dom):
                continue
            title = _scrub_placeholders(str(r.get("title") or "")) or dom
            item = {"position": pos, "url": url, "domain": dom, "title": title}
            eng_items.append(item)
            kept_rows.append({**item, "engine": engine})
            if len(eng_items) >= _TOP_N:
                break
        if eng_items:
            engines[engine] = eng_items

    if not engines and isinstance(brief.get("serp"), dict):
        stored_engines = brief["serp"].get("engines")
        if isinstance(stored_engines, dict):
            for engine in sorted(stored_engines):
                raw_items = stored_engines.get(engine)
                if not isinstance(raw_items, list):
                    continue
                eng_items = []
                for r in raw_items:
                    if not isinstance(r, dict):
                        continue
                    pos = r.get("position")
                    url = str(r.get("url") or "").strip()
                    if isinstance(pos, bool) or not isinstance(pos, int) or pos < 1 or pos > _TOP_N:
                        continue
                    if not _is_valid_http_url(url) or _has_placeholder(url):
                        continue
                    dom = _safe_domain_of(r.get("domain") or url) or _safe_domain_of(url)
                    if not dom or _has_placeholder(dom):
                        continue
                    title = _scrub_placeholders(str(r.get("title") or "")) or dom
                    item = {"position": pos, "url": url, "domain": dom, "title": title}
                    eng_items.append(item)
                    kept_rows.append({**item, "engine": engine})
                    if len(eng_items) >= _TOP_N:
                        break
                if eng_items:
                    engines[engine] = eng_items

    serp_present = any(engines.values())
    if not serp_present:
        missing.append("no successful SERP snapshot for this keyword")
    for engine in sorted(failed_snaps):
        missing.append(f"SERP for {engine} unavailable (last status: {failed_snaps[engine]})")

    paa: list[str] = []
    related: list[str] = []
    if serp_present:
        if ok_snaps:
            paa = [_scrub_placeholders(x) for x in export_brief._merge_extras(ok_snaps, "people_also_ask") if _scrub_placeholders(x)]
            related = [_scrub_placeholders(x) for x in export_brief._merge_extras(ok_snaps, "related_searches") if _scrub_placeholders(x)]
        else:
            stored_serp = brief.get("serp") if isinstance(brief.get("serp"), dict) else {}
            paa = [_scrub_placeholders(x) for x in (stored_serp.get("people_also_ask") or []) if isinstance(x, str) and _scrub_placeholders(x)]
            related = [_scrub_placeholders(x) for x in (stored_serp.get("related_searches") or []) if isinstance(x, str) and _scrub_placeholders(x)]
        if not paa:
            missing.append("no People Also Ask stored for this keyword")
        if not related:
            missing.append("no related searches stored for this keyword")

    # Own site positions & ranking_url (strictly from kept SERP rows)
    own_rows = [r for r in kept_rows if _safe_domain_of(r.get("domain") or r.get("url") or "") == own]
    positions: dict[str, int] = {}
    for r in own_rows:
        eng = r["engine"]
        if eng not in positions or r["position"] < positions[eng]:
            positions[eng] = r["position"]
    ranking_url: str | None = min(own_rows, key=lambda r: r["position"])["url"] if own_rows else None

    # Competitors: best position per competing domain within top_n, joined with real page_audits
    best_comp: dict[str, dict[str, Any]] = {}
    for r in kept_rows:
        dom = r["domain"]
        if dom == own or r["position"] > _TOP_N:
            continue
        cur = best_comp.get(dom)
        if cur is None or r["position"] < cur["best_position"]:
            best_comp[dom] = {"domain": dom, "best_position": r["position"], "url": r["url"]}

    competitors: list[dict[str, Any]] = []
    measured_audits: list[dict[str, Any]] = []
    for c in sorted(best_comp.values(), key=lambda x: (x["best_position"], x["domain"])):
        a = audits_by_url.get(c["url"])
        if a is None:
            missing.append(f"competitor page not measured: {c['url']}")
            competitors.append(
                {
                    "domain": c["domain"],
                    "best_position": c["best_position"],
                    "url": c["url"],
                    "word_count": None,
                    "h2_count": None,
                    "schema_types": None,
                    "has_author": None,
                    "date_modified": None,
                }
            )
        else:
            wc = _nonneg_metric(a.get("word_count")) if a.get("word_count") is not None else 0
            h2 = _nonneg_metric(a.get("h2_count")) if a.get("h2_count") is not None else 0
            schemas = sorted(
                {
                    clean_t
                    for t in _safe_str_list(a.get("schema_types"))
                    if (clean_t := _scrub_placeholders(t))
                }
            )
            has_author = bool(a["has_author"]) if "has_author" in a and a["has_author"] is not None else None
            dm_raw = a.get("date_modified")
            date_mod = _scrub_placeholders(dm_raw) if isinstance(dm_raw, str) else None
            measured_audits.append(a)
            competitors.append(
                {
                    "domain": c["domain"],
                    "best_position": c["best_position"],
                    "url": c["url"],
                    "word_count": int(wc),
                    "h2_count": int(h2),
                    "schema_types": schemas,
                    "has_author": has_author,
                    "date_modified": date_mod,
                }
            )

    # Benchmark medians computed strictly from measured competitor pages
    benchmark: dict[str, Any] = {}
    if measured_audits:
        for m in COMPARE:
            med = statistics.median([_nonneg_metric(a.get(m)) for a in measured_audits])
            benchmark[m] = _finite_nonneg(med)
        schema_freq = Counter(
            clean_t
            for a in measured_audits
            for t in _safe_str_list(a.get("schema_types"))
            if (clean_t := _scrub_placeholders(t))
        )
        common_schema = sorted(t for t, n in schema_freq.items() if n / len(measured_audits) >= 0.5)
        benchmark["common_schema_types"] = common_schema
        benchmark["share_with_author"] = round(
            sum(1 for a in measured_audits if a.get("has_author")) / len(measured_audits), 2
        )
        benchmark["share_with_dates"] = round(
            sum(1 for a in measured_audits if a.get("date_modified") or a.get("date_published"))
            / len(measured_audits),
            2,
        )
    else:
        missing.append("benchmark unavailable: no competitor pages measured")

    # Gaps computed from own audit vs measured benchmark (only when benchmark exists)
    gaps: list[dict[str, Any]] = []
    if benchmark:
        if not own_rows:
            gaps.append(
                {
                    "issue": "not_ranking",
                    "detail": f"own site absent from top {_TOP_N} on every engine checked",
                }
            )
        own_audit = audits_by_url.get(ranking_url) if ranking_url else None
        if own_audit:
            for m in COMPARE:
                own_val = _nonneg_metric(own_audit.get(m))
                if benchmark[m] and own_val < 0.8 * benchmark[m]:
                    gaps.append({"issue": m, "own": own_val, "competitor_median": benchmark[m]})
            own_schemas = {
                clean_t
                for t in _safe_str_list(own_audit.get("schema_types"))
                if (clean_t := _scrub_placeholders(t))
            }
            missing_schemas = [t for t in benchmark["common_schema_types"] if t not in own_schemas]
            if missing_schemas:
                gaps.append({"issue": "schema_types_missing", "detail": missing_schemas})
            if benchmark["share_with_author"] >= 0.5 and not own_audit.get("has_author"):
                gaps.append({"issue": "no_author_markup"})

    # Search Console: owned_metrics
    gsc_rows = gsc_by_kw.get(kw, [])
    search_console: dict[str, Any] | None = None
    if gsc_rows:
        total_clicks = _finite_nonneg(sum(export_brief._safe_finite_num(r.get("clicks")) or 0 for r in gsc_rows))
        total_imp = _finite_nonneg(sum(export_brief._safe_finite_num(r.get("impressions")) or 0 for r in gsc_rows))
        with_pos = [
            (pos, export_brief._safe_finite_num(r.get("impressions")) or 0)
            for r in gsc_rows
            if (pos := export_brief._safe_finite_num(r.get("position"))) is not None
        ]
        pos_weight = _finite_nonneg(sum(imp for _pos, imp in with_pos))
        avg_pos_raw = round(sum(pos * imp for pos, imp in with_pos) / pos_weight, 2) if pos_weight else None
        avg_pos = _finite_nonneg(avg_pos_raw) if avg_pos_raw is not None and math.isfinite(avg_pos_raw) else None
        search_console = {"clicks": total_clicks, "impressions": total_imp, "avg_position": avg_pos}
    else:
        missing.append("no Search Console rows for this keyword")

    kw_pages = {
        k
        for k in (
            *(export_brief._page_key(r.get("page")) for r in gsc_rows),
            *(export_brief._page_key(r.get("url")) for r in own_rows),
        )
        if k is not None
    }
    ai_rows = [r for r in ai_own_rows if (r.get("query") or "").strip().lower() == kw]
    if not ai_rows and kw_pages:
        ai_rows = [
            r
            for r in ai_own_rows
            if not (r.get("query") or "").strip() and export_brief._page_key(r.get("page")) in kw_pages
        ]
    site_or_page_ai = [r for r in ai_own_rows if not (r.get("query") or "").strip()]
    has_page_dim = any(export_brief._page_key(r.get("page")) is not None for r in site_or_page_ai)
    if ai_rows:
        ai_feature_clicks: float | int | None = _finite_nonneg(
            sum(export_brief._safe_finite_num(r.get("clicks")) or 0 for r in ai_rows)
        )
        ai_rows_present = True
    elif site_or_page_ai and has_page_dim and kw_pages:
        ai_feature_clicks = 0
        ai_rows_present = True
    elif site_or_page_ai and not has_page_dim:
        ai_feature_clicks = _finite_nonneg(
            sum(export_brief._safe_finite_num(r.get("clicks")) or 0 for r in site_or_page_ai)
        )
        ai_rows_present = True
    else:
        ai_feature_clicks = None
        ai_rows_present = False
        missing.append("no AI-feature Search Console rows for this keyword")

    # AI citations (real stored ai_answers + ai_citations; fallback to stored brief.ai_citations only if DB absent)
    ai_citations: dict[str, dict[str, Any]] = {}
    raw_ai = ai_by_kw.get(kw)
    if not raw_ai and isinstance(brief.get("ai_citations"), dict):
        raw_ai = brief["ai_citations"]
    if isinstance(raw_ai, dict):
        for eng in sorted(raw_ai):
            entry = raw_ai.get(eng)
            if not isinstance(entry, dict):
                continue
            cited = entry.get("cited_domains") or []
            if not isinstance(cited, list):
                cited = []
            clean_cited = list(
                dict.fromkeys(
                    _scrub_placeholders(d)
                    for d in cited
                    if isinstance(d, str) and _scrub_placeholders(d)
                )
            )
            ai_citations[str(eng)] = {
                "own_cited": any(_safe_domain_of(d) == own for d in clean_cited),
                "cited_domains": clean_cited,
            }
    if not ai_citations:
        missing.append("no successful AI answer recorded for this keyword")

    # Metadata & user_input
    label = ""
    for label_cand in (
        brief.get("recommended_h1"),
        (silo_node or {}).get("title"),
        brief.get("recommended_title"),
        kw,
    ):
        cleaned_label = _clean_sentence_text(label_cand)
        if cleaned_label:
            label = cleaned_label
            break
    if not label:
        label = _clean_sentence_text(kw) or kw
    priority = _resolve_priority(brief, silo_node, silo_meta)
    language = str(((silo_map or {}).get("site") or {}).get("language") or "en").strip().lower() or "en"
    raw_brief = _build_raw_brief(
        own=own,
        kw=kw,
        label=label,
        used_country=used_country,
        language=language,
        brief=brief,
        silo_node=silo_node,
        silo_map=silo_map,
        by_slug=by_slug,
        paa=paa,
        related=related,
        gaps=gaps,
    )

    user_input: dict[str, Any] = {
        "raw_brief": raw_brief,
        "first_party_evidence": [],
    }
    site_url_candidate = ""
    for cand in (
        brief.get("canonical_url"),
        (silo_node or {}).get("canonical_url"),
    ):
        if isinstance(cand, str) and _is_valid_http_url(cand) and not _has_placeholder(cand):
            site_url_candidate = cand.strip()
            break
    if not site_url_candidate:
        url_path = str(brief.get("url_path") or (silo_node or {}).get("slug") or "").strip()
        if own and url_path.startswith("/"):
            cand = f"https://{own}{url_path}"
            if _is_valid_http_url(cand) and not _has_placeholder(cand):
                site_url_candidate = cand
    if site_url_candidate:
        user_input["site_url"] = site_url_candidate

    now_iso = utcnow()
    md_map = export_brief._missing_data_map(
        serp_present,
        failed_snaps,
        len(measured_audits),
        search_console,
        ai_rows_present,
        ai_citations,
    )

    research_brief = {
        "schema_version": "4.8",
        "keyword": kw,
        "own_domain": own,
        "country": used_country,
        "generated_at": now_iso,
        "data_completeness": {
            "serp": serp_present,
            "competitor_pages": len(measured_audits) > 0,
            "owned_metrics": search_console is not None,
            "ai_citations": bool(ai_citations),
        },
        "serp": {
            "engines": engines,
            "people_also_ask": paa,
            "related_searches": related,
        },
        "own": {
            "positions": positions,
            "ranking_url": ranking_url,
            "search_console": search_console,
            "ai_feature_clicks": ai_feature_clicks,
        },
        "competitors": competitors,
        "benchmark": benchmark,
        "gaps": gaps,
        "ai_citations": ai_citations,
        "missing_data": missing,
        "missing_data_map": md_map,
    }

    return {
        "_meta": {
            "label": label,
            "created_at": now_iso,
            "map_page": page_id,
            "priority": priority,
            "synthetic": False,
        },
        "user_input": user_input,
        "research_brief": research_brief,
    }


# ---------------------------------------------------------------- public API


def build_handoff_bundle(
    store: Store,
    own_domain: str,
    *,
    country: str | None = None,
) -> dict[str, Any]:
    """Build HANDOFF.md-compliant cases for every stored brief of `own_domain`."""
    own = domain_of(own_domain)
    if not own:
        raise ValueError("own_domain must be a valid domain name")
    norm_country = (country or "").strip().lower() or None

    brief_rows = store.list_content_briefs(own, country=norm_country)
    raw_silo_map = store.latest_silo_map(own)
    silo_map = _sanitize_json_value(raw_silo_map) if isinstance(raw_silo_map, dict) else None
    by_kw, by_slug, silo_by_slug = _load_silo_index(silo_map)

    if not brief_rows:
        return {
            "site_domain": own,
            "country": norm_country,
            "generated_at": utcnow(),
            "pages": [],
            "cases": {},
            "handoff_problems": {},
            "counts": {
                "total_pages": 0,
                "high": 0,
                "medium": 0,
                "low": 0,
                "valid_pages": 0,
                "handoff_problems_count": 0,
            },
        }

    ok_by_kc, failed_by_kc, results_by_sid, countries_by_kw = _load_serp_data(store, own, country=norm_country)
    all_serp_urls = [
        str(r["url"])
        for rows in results_by_sid.values()
        for r in rows
        if isinstance(r.get("url"), str) and r["url"].strip()
    ]
    audits_by_url = _load_audits_by_url(store, all_serp_urls)
    ai_by_kw = _load_ai_citations(store, own)
    gsc_by_kw, ai_own_rows = _load_owned_metrics(store, own)

    # Sort brief rows deterministically before assigning deduplicated page_ids
    def _sort_key(r: dict[str, Any]) -> tuple[str, str, str, str]:
        b = r.get("brief") if isinstance(r.get("brief"), dict) else {}
        return (
            str(b.get("url_path") or ""),
            str(r.get("keyword") or ""),
            str(r.get("country") or ""),
            str(r.get("slug") or ""),
        )

    ordered_rows = sorted(brief_rows, key=_sort_key)
    used_ids: set[str] = set()
    entries: list[tuple[str, dict[str, Any], list[str]]] = []
    handoff_problems: dict[str, list[str]] = {}

    for row in ordered_rows:
        raw_brief_obj = row.get("brief") if isinstance(row.get("brief"), dict) else {}
        brief = _sanitize_json_value(raw_brief_obj)
        if brief is not raw_brief_obj:
            row = {**row, "brief": brief}
        kw = str(row.get("keyword") or brief.get("keyword") or "").strip().lower()
        url_path = str(brief.get("url_path") or "").strip()
        silo_node = by_slug.get(url_path) or by_kw.get(kw)
        node_slug = str((silo_node or {}).get("slug") or url_path).strip()
        silo_meta = silo_by_slug.get(node_slug)

        base_pid = _derive_base_page_id(row, brief, silo_node)
        page_id = _dedup_page_id(base_pid, used_ids)

        case = _build_one_case(
            store=store,
            own=own,
            page_id=page_id,
            row=row,
            silo_node=silo_node,
            silo_meta=silo_meta,
            silo_map=silo_map,
            by_slug=by_slug,
            ok_by_kc=ok_by_kc,
            failed_by_kc=failed_by_kc,
            results_by_sid=results_by_sid,
            countries_by_kw=countries_by_kw,
            audits_by_url=audits_by_url,
            ai_by_kw=ai_by_kw,
            gsc_by_kw=gsc_by_kw,
            ai_own_rows=ai_own_rows,
            country_arg=norm_country,
        )
        problems = check_handoff_case(case)
        if problems:
            handoff_problems[f"page-{page_id}.json"] = problems
        entries.append((page_id, case, problems))

    entries.sort(key=lambda item: (PRIORITY_RANK.get(item[1]["_meta"]["priority"], 9), item[0]))

    pages_summary: list[dict[str, Any]] = []
    cases_by_id: dict[str, dict[str, Any]] = {}
    prio_counts = {"high": 0, "medium": 0, "low": 0}
    for page_id, case, problems in entries:
        meta = case["_meta"]
        ui = case["user_input"]
        rb = case["research_brief"]
        prio = meta["priority"]
        if prio in prio_counts:
            prio_counts[prio] += 1
        cases_by_id[page_id] = case
        pages_summary.append(
            {
                "page_id": page_id,
                "file": f"page-{page_id}.json",
                "label": meta["label"],
                "priority": prio,
                "keyword": rb["keyword"],
                "country": rb["country"],
                "site_url": ui.get("site_url"),
                "data_completeness": rb["data_completeness"],
                "serp_engines": sorted(rb["serp"]["engines"].keys()),
                "competitor_count": len(rb["competitors"]),
                "ai_citation_engines": sorted(rb["ai_citations"].keys()),
                "problems_count": len(problems),
                "valid": len(problems) == 0,
            }
        )

    total = len(pages_summary)
    bad = len(handoff_problems)
    return {
        "site_domain": own,
        "country": norm_country,
        "generated_at": utcnow(),
        "pages": pages_summary,
        "cases": cases_by_id,
        "handoff_problems": handoff_problems,
        "counts": {
            "total_pages": total,
            **prio_counts,
            "valid_pages": total - bad,
            "handoff_problems_count": bad,
        },
    }


def get_handoff_map(
    store: Store,
    own_domain: str,
    *,
    country: str | None = None,
) -> dict[str, Any]:
    """Return lightweight HANDOFF.md summary map ordered high -> medium -> low."""
    bundle = build_handoff_bundle(store, own_domain, country=country)
    return {
        "site_domain": bundle["site_domain"],
        "country": bundle["country"],
        "generated_at": bundle["generated_at"],
        "pages": bundle["pages"],
        "handoff_problems": bundle["handoff_problems"],
        "counts": bundle["counts"],
    }


def get_handoff_page(
    store: Store,
    own_domain: str,
    page_id: str,
    *,
    country: str | None = None,
) -> dict[str, Any] | None:
    """Return a single HANDOFF.md case by page_id, or None when not found."""
    clean_id = (page_id or "").strip()
    if not clean_id:
        return None
    bundle = build_handoff_bundle(store, own_domain, country=country)
    return bundle["cases"].get(clean_id)


_DETERMINISTIC_ZIP_DT = (2027, 1, 1, 0, 0, 0)


def _validate_safe_zip_filename(filename: str) -> str:
    """Ensure a ZIP entry filename has no path separators, traversal, or control chars."""
    if (
        not isinstance(filename, str)
        or not filename
        or "/" in filename
        or "\\" in filename
        or ".." in filename
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in filename)
    ):
        raise ValueError(f"Unsafe ZIP entry filename: {filename!r}")
    return filename


def _write_json_to_zip(zf: zipfile.ZipFile, filename: str, payload: Any) -> None:
    safe_name = _validate_safe_zip_filename(filename)
    info = zipfile.ZipInfo(filename=safe_name, date_time=_DETERMINISTIC_ZIP_DT)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    encoded = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    zf.writestr(info, encoded)


def build_handoff_zip_bytes(
    store: Store,
    own_domain: str,
    *,
    country: str | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Build deterministic in-memory ZIP with content_map.json and every page-<id>.json."""
    bundle = build_handoff_bundle(store, own_domain, country=country)
    cases = bundle.get("cases") if isinstance(bundle.get("cases"), dict) else {}
    content_map = {k: v for k, v in bundle.items() if k != "cases"}

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        _write_json_to_zip(zf, "content_map.json", content_map)
        files_count = 1
        page_entries: list[tuple[str, str]] = []
        for page_id in cases:
            if not isinstance(page_id, str) or not page_id.strip():
                raise ValueError(f"Invalid page_id for ZIP export: {page_id!r}")
            filename = _validate_safe_zip_filename(f"page-{page_id}.json")
            page_entries.append((filename, page_id))
        for filename, page_id in sorted(page_entries, key=lambda item: item[0]):
            _write_json_to_zip(zf, filename, cases[page_id])
            files_count += 1

    zip_bytes = buf.getvalue()
    counts = bundle.get("counts") if isinstance(bundle.get("counts"), dict) else {}
    meta = {
        "total_pages": int(counts.get("total_pages", len(cases))),
        "valid_pages": int(counts.get("valid_pages", 0)),
        "handoff_problems_count": int(counts.get("handoff_problems_count", 0)),
        "files_count": files_count,
        "zip_bytes": len(zip_bytes),
    }
    return zip_bytes, meta
