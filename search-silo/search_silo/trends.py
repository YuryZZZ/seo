"""Change over time. Every run stores a new dated snapshot; this module compares them so a
site owner can see whether they are gaining or losing. A change is only reported when a
previous snapshot exists to compare against. Nothing here invents data."""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Iterable

from .page_audit import domain_of
from .store import Store

CHUNK = 500
SUMMARY_KEYS = ["up", "down", "same", "new", "lost", "not_ranking", "no_previous_snapshot"]
NOTE = ("Search results and AI answers vary between runs, so a change between two snapshots can be noise. "
        "Read a movement as a trend only after several snapshots show the same direction.")


def _safe_domain_of(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    raw = value.strip()
    if not raw:
        return ""
    try:
        return domain_of(raw)
    except (ValueError, TypeError):
        return ""


def _safe_top_n(value: Any, default: int = 10) -> int:
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, float) and not math.isfinite(value):
        return default
    try:
        n = int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return n if n >= 1 else default


def _chunks(values: list[int], size: int = CHUNK) -> Iterable[list[int]]:
    # SQLite caps the number of bound parameters, so long id lists are queried in parts.
    for i in range(0, len(values), size):
        yield values[i:i + size]


def _latest_two_ok(store: Store) -> dict[tuple[str, str, str], list[dict[str, Any]]]:
    """Per (keyword, country, engine): the latest and the previous status='ok' snapshot, newest first.
    Ids increase with time, so ordering by id is ordering by run."""
    sdom = store.scope_domain()
    if sdom:
        rows = store.query(
            "SELECT id, keyword, country, engine, provider, fetched_at FROM serp_snapshots "
            "WHERE status='ok' AND site_domain=? ORDER BY id DESC",
            (sdom,),
        )
    else:
        rows = store.query(
            "SELECT id, keyword, country, engine, provider, fetched_at FROM serp_snapshots "
            "WHERE status='ok' ORDER BY id DESC"
        )
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        group = groups[(r["keyword"], r["country"], r["engine"])]
        if len(group) < 2:
            group.append(r)
    return dict(groups)


def _previous_same_provider(snaps: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The previous snapshot, but only when it came from the same provider as the latest one.
    Providers return slightly different result sets, so a cross-provider change is not a change."""
    if len(snaps) < 2 or snaps[1]["provider"] != snaps[0]["provider"]:
        return None
    return snaps[1]


def _own_best_positions(store: Store, snapshot_ids: list[int], own: str, top_n: int) -> dict[int, int]:
    """snapshot id -> best (lowest) position held by the own domain, counting only positions <= top_n."""
    found: dict[int, int] = {}
    for part in _chunks(sorted(set(snapshot_ids))):
        marks = ",".join("?" * len(part))
        rows = store.query(
            f"SELECT snapshot_id, MIN(position) AS best FROM serp_results "
            f"WHERE snapshot_id IN ({marks}) AND domain=? AND position<=? GROUP BY snapshot_id",
            (*part, own, top_n))
        found.update({r["snapshot_id"]: r["best"] for r in rows})
    return found


def _top_domains(store: Store, snapshot_ids: list[int], top_n: int) -> dict[int, set[str]]:
    """snapshot id -> set of domains that appear within the top_n positions."""
    domains: dict[int, set[str]] = defaultdict(set)
    for part in _chunks(sorted(set(snapshot_ids))):
        marks = ",".join("?" * len(part))
        rows = store.query(
            f"SELECT snapshot_id, domain FROM serp_results WHERE snapshot_id IN ({marks}) AND position<=?",
            (*part, top_n))
        for r in rows:
            if r["domain"]:
                domains[r["snapshot_id"]].add(r["domain"])
    return domains


def rank_changes(store: Store, own_domain: str, top_n: int = 10) -> dict[str, Any]:
    """Own position now versus the previous ok snapshot from the same provider, for every
    keyword, country and engine. A previous snapshot from another provider is not compared
    and the row reads no_previous_snapshot."""
    own = _safe_domain_of(own_domain)
    top_n = _safe_top_n(top_n, 10)
    groups = _latest_two_ok(store)
    ids = [s["id"] for snaps in groups.values() for s in snaps]
    best = _own_best_positions(store, ids, own, top_n)
    rows: list[dict[str, Any]] = []
    for (keyword, country, engine), snaps in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][2], kv[0][1])):
        cur = snaps[0]
        prev = _previous_same_provider(snaps)
        cur_pos = best.get(cur["id"])
        row: dict[str, Any] = {"keyword": keyword, "engine": engine, "country": country,
                               "provider": cur["provider"],
                               "current_position": cur_pos, "previous_position": None, "change": None,
                               "status": None, "current_at": cur["fetched_at"], "previous_at": None}
        if prev is None:
            row["status"] = "no_previous_snapshot"
        else:
            prev_pos = best.get(prev["id"])
            row["previous_position"] = prev_pos
            row["previous_at"] = prev["fetched_at"]
            if cur_pos is None and prev_pos is None:
                row["status"] = "not_ranking"
            elif cur_pos is None:
                row["status"] = "lost"
            elif prev_pos is None:
                row["status"] = "new"
            else:
                row["change"] = prev_pos - cur_pos
                row["status"] = "up" if row["change"] > 0 else "down" if row["change"] < 0 else "same"
        rows.append(row)
    summary = {k: 0 for k in SUMMARY_KEYS}
    for row in rows:
        summary[row["status"]] += 1
    return {"own_domain": own, "top_n": top_n, "rows": rows, "summary": summary}


def competitor_movement(store: Store, own_domain: str, top_n: int = 10) -> dict[str, Any]:
    """Domains that entered or left the top_n between the previous and latest ok snapshot from the
    same provider. The own domain is left out: this report is about competitors. Only pairs with a
    previous snapshot from the same provider count."""
    own = _safe_domain_of(own_domain)
    top_n = _safe_top_n(top_n, 10)
    pairs = {}
    for key, snaps in _latest_two_ok(store).items():
        prev = _previous_same_provider(snaps)
        if prev is not None:
            pairs[key] = (snaps[0], prev)
    ids = [s["id"] for snaps in pairs.values() for s in snaps]
    domains = _top_domains(store, ids, top_n)
    entered: dict[str, set[str]] = defaultdict(set)
    dropped: dict[str, set[str]] = defaultdict(set)
    for (keyword, _country, _engine), (cur, prev) in pairs.items():
        now_set, before_set = domains.get(cur["id"], set()), domains.get(prev["id"], set())
        for d in now_set - before_set:
            if d != own:
                entered[d].add(keyword)
        for d in before_set - now_set:
            if d != own:
                dropped[d].add(keyword)

    def ranked(table: dict[str, set[str]]) -> list[dict[str, Any]]:
        out = [{"domain": d, "keywords": len(kws)} for d, kws in table.items()]
        return sorted(out, key=lambda x: (-x["keywords"], x["domain"]))

    return {"own_domain": own, "top_n": top_n, "entered": ranked(entered), "dropped": ranked(dropped),
            "pairs_compared": len(pairs)}


def ai_citation_trend(store: Store, own_domain: str) -> dict[str, Any]:
    """Per engine and calendar day: queries answered, and queries whose citations include the own domain.
    Own citation is recomputed from the domain column, not the stored is_own flag."""
    own = _safe_domain_of(own_domain)
    sdom = store.scope_domain()
    if sdom:
        rows = store.query(
            "SELECT a.query, a.engine, substr(a.fetched_at, 1, 10) AS day, c.domain "
            "FROM ai_answers a LEFT JOIN ai_citations c ON c.answer_id = a.id "
            "WHERE a.status='ok' AND a.site_domain=?",
            (sdom,),
        )
    else:
        rows = store.query(
            "SELECT a.query, a.engine, substr(a.fetched_at, 1, 10) AS day, c.domain "
            "FROM ai_answers a LEFT JOIN ai_citations c ON c.answer_id = a.id WHERE a.status='ok'")
    queries: dict[tuple[str, str], set[str]] = defaultdict(set)
    own_cited: dict[tuple[str, str], set[str]] = defaultdict(set)
    for r in rows:
        key = (r["engine"], r["day"])
        queries[key].add(r["query"])   # LEFT JOIN: an answer with no citations still counts
        if own and r["domain"] and _safe_domain_of(r["domain"]) == own:
            own_cited[key].add(r["query"])
    by_engine: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for engine, day in sorted(queries):
        n = len(queries[(engine, day)])
        k = len(own_cited.get((engine, day), set()))
        by_engine[engine].append({"date": day, "queries": n, "own_cited_in": k, "share": round(k / n, 3)})
    return {"own_domain": own, "engines": {e: by_engine[e] for e in sorted(by_engine)}}


def ai_overview_trend(store: Store, own_domain: str | None = None) -> list[dict[str, Any]]:
    """Per calendar day from serp_features. own_domain is accepted so every trend takes the same
    arguments; own_cited comes from the own_cited_in_ai_overview flag set when each row was saved."""
    sdom = store.scope_domain()
    if sdom:
        return store.query(
            "SELECT substr(fetched_at, 1, 10) AS date, COUNT(DISTINCT keyword) AS keywords_checked, "
            "COUNT(DISTINCT CASE WHEN ai_overview_present = 1 THEN keyword END) AS with_ai_overview, "
            "SUM(CASE WHEN own_cited_in_ai_overview = 1 THEN 1 ELSE 0 END) AS own_cited "
            "FROM serp_features WHERE site_domain=? GROUP BY date ORDER BY date",
            (sdom,),
        )
    return store.query(
        "SELECT substr(fetched_at, 1, 10) AS date, COUNT(DISTINCT keyword) AS keywords_checked, "
        "COUNT(DISTINCT CASE WHEN ai_overview_present = 1 THEN keyword END) AS with_ai_overview, "
        "SUM(CASE WHEN own_cited_in_ai_overview = 1 THEN 1 ELSE 0 END) AS own_cited "
        "FROM serp_features GROUP BY date ORDER BY date")


def full_trends(store: Store, own_domain: str, top_n: int = 10) -> dict[str, Any]:
    own = _safe_domain_of(own_domain)
    top_n = _safe_top_n(top_n, 10)
    return {"own_domain": own, "top_n": top_n,
            "rank_changes": rank_changes(store, own, top_n),
            "competitor_movement": competitor_movement(store, own, top_n),
            "ai_citation_trend": ai_citation_trend(store, own),
            "ai_overview_trend": ai_overview_trend(store, own),
            "note": NOTE}
