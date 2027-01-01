#!/usr/bin/env python3
"""Merge ALL depth-20 live UK Brave SERP snapshots + AI search answers across all 10
Costs & Contracts silos, audit 100.0% of EVERY unique third-party competitor URL
(respecting robots.txt via search_silo.page_audit.audit_url), and emit:
  - docs/costs_contracts_silo_research/live_competitor_serps_and_audits.json
  - docs/costs_contracts_silo_research/all_competitors_directory.json
  - docs/costs_contracts_silo_research/costs_contracts_all_competitors_matrix.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import socket
import statistics
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SEARCH_SILO_DIR = REPO_ROOT / "search-silo"
if str(SEARCH_SILO_DIR) not in sys.path:
    sys.path.insert(0, str(SEARCH_SILO_DIR))

from search_silo import page_audit  # noqa: E402
from search_silo.page_audit import domain_of  # noqa: E402

RESEARCH_DIR = REPO_ROOT / "docs" / "costs_contracts_silo_research"
SHARDS_DIR = RESEARCH_DIR / "shards"
COMPETITORS_DIR = RESEARCH_DIR / "competitors"
COMPETITOR_MASTER_PATH = RESEARCH_DIR / "live_competitor_serps_and_audits.json"
ALL_COMP_DIR_PATH = RESEARCH_DIR / "all_competitors_directory.json"
ALL_COMP_CSV_PATH = RESEARCH_DIR / "costs_contracts_all_competitors_matrix.csv"

OWN_DOMAINS = (
    "costsandcontracts.co.uk",
    "www.costsandcontracts.co.uk",
    "costs-and-contracts-30591337479.europe-west2.run.app",
)

BINARY_EXT_RE = re.compile(r"\.(?:pdf|docx?|xlsx?|pptx?|zip|gz|tar|png|jpe?g|gif|webp|svg|mp4|mp3|wav)(?:$|\?)", re.I)
GROUNDING_REDIRECT_HOST = "vertexaisearch.cloud.google.com"
_ROBOTS_LOCK = threading.Lock()


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_NO_REDIR_OPENER = urllib.request.build_opener(_NoRedirectHandler)


def _resolve_grounding_url(url: str, timeout_s: float = 8.0) -> str:
    """Resolve Google grounding redirect URLs to their real destination UK competitor URL."""
    u = str(url or "").strip()
    if GROUNDING_REDIRECT_HOST not in u:
        return u
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(u, method=method, headers={"User-Agent": page_audit.USER_AGENT})
        try:
            with _NO_REDIR_OPENER.open(req, timeout=timeout_s) as resp:
                loc = resp.headers.get("Location")
                if loc and _is_valid_http_url(loc):
                    return loc.strip()
                final = resp.geturl()
                if final and GROUNDING_REDIRECT_HOST not in final and _is_valid_http_url(final):
                    return final.strip()
        except urllib.error.HTTPError as exc:
            loc = exc.headers.get("Location") if exc.headers else None
            if loc and _is_valid_http_url(loc):
                return loc.strip()
        except Exception:
            continue
    return ""


def _resolve_all_grounding_redirects(
    serp_by_key: dict[tuple[str, str], dict[str, Any]],
    ai_by_key: dict[tuple[str, str], dict[str, Any]],
    *,
    workers: int = 32,
    timeout_s: float = 8.0,
) -> dict[str, str]:
    """Resolve every vertexaisearch grounding redirect URL in parallel and rewrite snapshots & AI answers."""
    to_resolve: set[str] = set()
    for snap in serp_by_key.values():
        for it in snap.get("items") or []:
            u = str(it.get("url") or "").strip()
            if GROUNDING_REDIRECT_HOST in u:
                to_resolve.add(u)
    for ai in ai_by_key.values():
        for u in ai.get("citations") or []:
            if GROUNDING_REDIRECT_HOST in str(u):
                to_resolve.add(str(u).strip())
    if not to_resolve:
        return {}

    t0 = time.time()
    print(f"[audit-all] Resolving {len(to_resolve)} Google grounding redirect URLs to real competitor URLs...", flush=True)
    resolved_map: dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futs = {pool.submit(_resolve_grounding_url, u, timeout_s): u for u in sorted(to_resolve)}
        done = 0
        for fut in as_completed(futs):
            orig = futs[fut]
            resolved_map[orig] = fut.result()
            done += 1
            if done % 500 == 0 or done == len(to_resolve):
                ok_n = sum(1 for v in resolved_map.values() if v)
                print(f"[audit-all] Resolved {done}/{len(to_resolve)} redirects ({ok_n} valid destinations, {time.time() - t0:.1f}s)", flush=True)

    # Rewrite SERP snapshots with resolved destination URLs (drop unresolved redirects)
    for snap in serp_by_key.values():
        new_items: list[dict[str, Any]] = []
        seen_urls: set[str] = set()
        for it in snap.get("items") or []:
            u = str(it.get("url") or "").strip()
            if GROUNDING_REDIRECT_HOST in u:
                u = resolved_map.get(u, "")
            if not u or not _is_valid_http_url(u) or GROUNDING_REDIRECT_HOST in u or u in seen_urls:
                continue
            seen_urls.add(u)
            new_items.append(
                {
                    "position": len(new_items) + 1,
                    "title": it.get("title") or _safe_domain(u),
                    "url": u,
                    "snippet": it.get("snippet") or "",
                }
            )
        snap["items"] = new_items

    # Rewrite AI answers with resolved destination URLs & real domains
    for ai in ai_by_key.values():
        new_cits: list[str] = []
        new_doms: list[str] = []
        for u in ai.get("citations") or []:
            u_str = str(u).strip()
            if GROUNDING_REDIRECT_HOST in u_str:
                u_str = resolved_map.get(u_str, "")
            if not u_str or not _is_valid_http_url(u_str) or GROUNDING_REDIRECT_HOST in u_str:
                continue
            d = _safe_domain(u_str)
            if d and not _is_own_domain(d):
                new_cits.append(u_str)
                new_doms.append(d)
        ai["citations"] = new_cits
        if new_doms:
            ai["cited_domains"] = list(dict.fromkeys(new_doms))
        else:
            ai["cited_domains"] = [
                d for d in (ai.get("cited_domains") or [])
                if d and GROUNDING_REDIRECT_HOST not in str(d) and not _is_own_domain(str(d))
            ]
    return resolved_map


def _reject_non_finite(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant rejected: {token!r}")


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"), parse_constant=_reject_non_finite)


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def _safe_domain(url: str) -> str:
    try:
        d = domain_of(url).strip().lower()
        return d[4:] if d.startswith("www.") else d
    except Exception:
        try:
            host = (urllib.parse.urlsplit(url).hostname or "").strip().lower()
            return host[4:] if host.startswith("www.") else host
        except Exception:
            return ""


def _is_own_domain(dom: str) -> bool:
    d = (dom or "").strip().lower()
    if d.startswith("www."):
        d = d[4:]
    return any(d == o or d.endswith("." + o) for o in ("costsandcontracts.co.uk", "costs-and-contracts-30591337479.europe-west2.run.app"))


def _is_valid_http_url(url: str) -> bool:
    if not isinstance(url, str):
        return False
    u = url.strip()
    if not u or not (u.startswith("http://") or u.startswith("https://")):
        return False
    try:
        parts = urllib.parse.urlsplit(u)
        return bool(parts.hostname)
    except ValueError:
        return False


def _make_threadsafe_fetch(timeout_s: float):
    def _fetch(url: str) -> tuple[int, str, str]:
        page_audit.validate_public_url(url)
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": page_audit.USER_AGENT,
                "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.1",
            },
        )
        try:
            with page_audit._OPENER.open(req, timeout=timeout_s) as resp:
                ctype = (resp.headers.get_content_type() or "").lower()
                final = resp.geturl()
                with _ROBOTS_LOCK:
                    page_audit.X_ROBOTS[final] = resp.headers.get("X-Robots-Tag", "") or ""
                if ctype and ctype not in ("text/html", "application/xhtml+xml", "text/plain"):
                    # Do not feed binary PDF/image/office bytes into HTMLParser
                    return resp.status, "", final
                raw = resp.read(2_500_000)
                charset = resp.headers.get_content_charset() or "utf-8"
                return resp.status, raw.decode(charset, "replace"), final
        except urllib.error.HTTPError as exc:
            return exc.code, "", url

    return _fetch


def _install_threadsafe_robots_and_fetch(timeout_s: float) -> None:
    socket.setdefaulttimeout(timeout_s)
    page_audit.FETCH = _make_threadsafe_fetch(timeout_s)
    host_locks: dict[str, threading.Lock] = {}
    orig_allowed = page_audit.allowed_by_robots

    def _per_host_allowed(url: str) -> bool:
        try:
            host = (urllib.parse.urlsplit(url).netloc or "").lower()
        except Exception:
            host = ""
        with _ROBOTS_LOCK:
            lk = host_locks.get(host)
            if lk is None:
                lk = threading.Lock()
                host_locks[host] = lk
        # Only serialize robots.txt fetches for the SAME host; 48 distinct hosts run concurrently!
        with lk:
            return orig_allowed(url)

    page_audit.allowed_by_robots = _per_host_allowed


def _audit_domain_batch(domain: str, urls: list[str], delay_s: float) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for idx, url in enumerate(urls):
        if idx > 0 and delay_s > 0:
            time.sleep(delay_s)
        if BINARY_EXT_RE.search(url):
            # Still honour robots.txt check cleanly and record non_html without downloading huge binary files
            try:
                allowed = page_audit.allowed_by_robots(url)
                status = "non_html_binary" if allowed else "blocked_by_robots"
            except Exception as exc:
                status = "fetch_error"
                results.append({"url": url, "domain": domain, "status": status, "error": str(exc)[:200]})
                continue
            results.append({"url": url, "domain": domain, "status": status, "status_code": None})
            continue
        try:
            aud = page_audit.audit_url(url)
            if not aud.get("domain"):
                aud["domain"] = domain
            # Annotate empty HTML response from non-HTML Content-Type honestly
            if aud.get("status") == "http_error" and aud.get("status_code") and 200 <= int(aud["status_code"]) < 300:
                aud["status"] = "non_html_or_empty"
            results.append(aud)
        except Exception as exc:
            results.append({"url": url, "domain": domain, "status": "fetch_error", "error": str(exc)[:200]})
    return results


def _merge_inputs() -> tuple[dict[tuple[str, str], dict[str, Any]], dict[tuple[str, str], dict[str, Any]], dict[str, dict[str, Any]], dict[str, str]]:
    """Merge all shard SERP files, AI answers, cached page audits, and keyword->silo map."""
    kw_to_silo: dict[str, str] = {}
    for sid in range(1, 11):
        sp = SHARDS_DIR / f"shard_{sid:02d}.json"
        if not sp.exists():
            continue
        sd = _load_json(sp)
        skey = str(sd.get("silo_key") or f"shard-{sid:02d}")
        for p in sd.get("pages") or []:
            pk = re.sub(r"\s+", " ", str(p.get("primary_keyword") or "").strip().lower())
            if pk:
                kw_to_silo[pk] = skey

    serp_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    ai_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    cached_audits: dict[str, dict[str, Any]] = {}

    def _ingest_serp(snap: dict[str, Any], default_silo: str) -> None:
        if not isinstance(snap, dict):
            return
        kw_raw = str(snap.get("keyword") or snap.get("query") or "").strip()
        items = [it for it in (snap.get("items") or []) if isinstance(it, dict) and _is_valid_http_url(str(it.get("url") or ""))]
        if not kw_raw or not items:
            return
        engine = str(snap.get("engine") or "brave").strip().lower()
        kw_norm = re.sub(r"\s+", " ", kw_raw.lower())
        key = (kw_norm, engine)
        existing = serp_by_key.get(key)
        if existing is not None and len(existing.get("items") or []) >= len(items):
            return
        # Normalise 1-based positions if missing
        norm_items: list[dict[str, Any]] = []
        seen_pos: set[int] = set()
        for idx, it in enumerate(items, 1):
            u = str(it.get("url") or "").strip()
            pos = int(it.get("position") or idx)
            if pos <= 0 or pos in seen_pos:
                pos = max(seen_pos, default=0) + 1
            seen_pos.add(pos)
            norm_items.append(
                {
                    "position": pos,
                    "title": str(it.get("title") or "")[:300],
                    "url": u,
                    "snippet": str(it.get("snippet") or it.get("content") or "")[:500],
                }
            )
        norm_items.sort(key=lambda x: x["position"])
        silo_key = str(snap.get("silo_key") or kw_to_silo.get(kw_norm) or default_silo)
        serp_by_key[key] = {
            "keyword": kw_raw,
            "country": str(snap.get("country") or "gb").strip().lower(),
            "engine": engine,
            "provider": str(snap.get("provider") or "brave_web_search"),
            "status": "ok",
            "silo_key": silo_key,
            "items": norm_items,
            "people_also_ask": snap.get("people_also_ask") or [],
            "related_searches": snap.get("related_searches") or [],
        }

    def _ingest_ai(ai: dict[str, Any], default_silo: str) -> None:
        if not isinstance(ai, dict):
            return
        q_raw = str(ai.get("query") or "").strip()
        if not q_raw:
            return
        engine = str(ai.get("engine") or "google_ai_search").strip().lower()
        q_norm = re.sub(r"\s+", " ", q_raw.lower())
        key = (q_norm, engine)
        cits = [str(u).strip() for u in (ai.get("citations") or []) if _is_valid_http_url(str(u).strip())]
        doms = [
            str(d).strip().lower()
            for d in (ai.get("cited_domains") or [])
            if str(d).strip() and not _is_own_domain(str(d))
        ]
        if not doms:
            doms = list(dict.fromkeys(_safe_domain(u) for u in cits if _safe_domain(u) and not _is_own_domain(_safe_domain(u))))
        existing = ai_by_key.get(key)
        if existing is not None and len(existing.get("citations") or []) >= len(cits):
            return
        ai_by_key[key] = {
            "query": q_raw,
            "engine": engine,
            "provider": str(ai.get("provider") or "search_web"),
            "status": str(ai.get("status") or "ok"),
            "silo_key": str(ai.get("silo_key") or kw_to_silo.get(q_norm) or default_silo),
            "answer": str(ai.get("answer") or "")[:4000],
            "citations": cits,
            "cited_domains": doms,
        }

    def _ingest_audit(aud: dict[str, Any], default_silo: str) -> None:
        if not isinstance(aud, dict):
            return
        u = str(aud.get("url") or "").strip()
        if not _is_valid_http_url(u):
            return
        dom = str(aud.get("domain") or _safe_domain(u)).strip().lower()
        if not dom or _is_own_domain(dom):
            return
        copy = dict(aud)
        copy["domain"] = dom
        copy.setdefault("silo_key", default_silo)
        existing = cached_audits.get(u)
        if existing is None or (existing.get("status") != "ok" and copy.get("status") == "ok"):
            cached_audits[u] = copy

    # 1. Existing master cache
    if COMPETITOR_MASTER_PATH.exists():
        prev = _load_json(COMPETITOR_MASTER_PATH)
        for s in prev.get("serp_snapshots") or []:
            _ingest_serp(s, str(s.get("silo_key") or "guides-tools-core"))
        for a in prev.get("ai_answers") or []:
            _ingest_ai(a, str(a.get("silo_key") or "guides-tools-core"))
        for au in prev.get("competitor_page_audits") or []:
            _ingest_audit(au, str(au.get("silo_key") or "guides-tools-core"))

    # 2. All Wave-2 & Wave-3 shard competitor files
    for sid in range(1, 11):
        silo_default = f"shard-{sid:02d}"
        sp = SHARDS_DIR / f"shard_{sid:02d}.json"
        if sp.exists():
            silo_default = str(_load_json(sp).get("silo_key") or silo_default)
        for fname in (
            f"brave_serps_shard_{sid:02d}.json",
            f"comp_shard_{sid:02d}.json",
            f"full_brave_serps_shard_{sid:02d}.json",
            f"full_google_serps_shard_{sid:02d}.json",
        ):
            fp = COMPETITORS_DIR / fname
            if not fp.exists():
                continue
            data = _load_json(fp)
            if isinstance(data, list):
                for s in data:
                    _ingest_serp(s, silo_default)
                continue
            if not isinstance(data, dict):
                continue
            sk = str(data.get("silo_key") or silo_default)
            for s in data.get("serp_snapshots") or []:
                _ingest_serp(s, sk)
            for a in data.get("ai_answers") or []:
                _ingest_ai(a, sk)
            for au in data.get("competitor_page_audits") or []:
                _ingest_audit(au, sk)

    return serp_by_key, ai_by_key, cached_audits, kw_to_silo


def _build_all_competitors_directory(
    serp_snapshots: list[dict[str, Any]],
    ai_answers: list[dict[str, Any]],
    audits_by_url: dict[str, dict[str, Any]],
    url_silos: dict[str, set[str]],
) -> list[dict[str, Any]]:
    dom_stats: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "keywords": set(),
            "positions": [],
            "silos": set(),
            "urls": set(),
            "ai_queries": set(),
            "best_url": "",
            "best_pos": 999999,
        }
    )

    for snap in serp_snapshots:
        kw = str(snap.get("keyword") or "").strip().lower()
        skey = str(snap.get("silo_key") or "")
        for it in snap.get("items") or []:
            u = str(it.get("url") or "").strip()
            d = _safe_domain(u)
            if not d or _is_own_domain(d):
                continue
            pos = int(it.get("position") or 0)
            st = dom_stats[d]
            st["keywords"].add(kw)
            if pos > 0:
                st["positions"].append(pos)
                if pos < st["best_pos"]:
                    st["best_pos"] = pos
                    st["best_url"] = u
            if skey:
                st["silos"].add(skey)
            st["urls"].add(u)

    for ai in ai_answers:
        q = str(ai.get("query") or "").strip().lower()
        skey = str(ai.get("silo_key") or "")
        for u in ai.get("citations") or []:
            d = _safe_domain(u)
            if not d or _is_own_domain(d):
                continue
            st = dom_stats[d]
            st["ai_queries"].add(q)
            st["urls"].add(u)
            if skey:
                st["silos"].add(skey)
            if not st["best_url"]:
                st["best_url"] = u
        for d_raw in ai.get("cited_domains") or []:
            d = str(d_raw).strip().lower()
            if d.startswith("www."):
                d = d[4:]
            if not d or _is_own_domain(d):
                continue
            st = dom_stats[d]
            st["ai_queries"].add(q)
            if skey:
                st["silos"].add(skey)

    rows: list[dict[str, Any]] = []
    for dom, st in dom_stats.items():
        pos_list = st["positions"]
        vis = round(sum(1.0 / p for p in pos_list if p > 0), 3)
        avg_pos = round(statistics.mean(pos_list), 2) if pos_list else None
        best_pos = min(pos_list) if pos_list else None
        urls = sorted(st["urls"])
        aud_list = [audits_by_url[u] for u in urls if u in audits_by_url]
        ok_auds = [a for a in aud_list if a.get("status") == "ok"]
        wc_vals = [int(a.get("word_count") or 0) for a in ok_auds if (a.get("word_count") or 0) > 0]
        h2_vals = [int(a.get("h2_count") or 0) for a in ok_auds if (a.get("word_count") or 0) > 0]
        schemas = sorted({t for a in ok_auds for t in (a.get("schema_types") or []) if isinstance(t, str)})
        rows.append(
            {
                "domain": dom,
                "keywords_ranked": len(st["keywords"]),
                "appearances": len(pos_list),
                "top3": sum(1 for p in pos_list if p <= 3),
                "top10": sum(1 for p in pos_list if p <= 10),
                "top20": sum(1 for p in pos_list if p <= 20),
                "best_position": best_pos,
                "avg_position": avg_pos,
                "visibility": vis,
                "ai_citations_count": len(st["ai_queries"]),
                "silos_present": sorted(st["silos"]),
                "urls_discovered": len(urls),
                "urls_audited_attempted": len(aud_list),
                "urls_audited_ok": len(ok_auds),
                "urls_blocked_or_error": len(aud_list) - len(ok_auds),
                "median_word_count": round(statistics.median(wc_vals), 1) if wc_vals else None,
                "max_word_count": max(wc_vals) if wc_vals else None,
                "median_h2_count": round(statistics.median(h2_vals), 1) if h2_vals else None,
                "pages_with_tables": sum(1 for a in ok_auds if (a.get("tables") or 0) > 0),
                "schema_types": schemas,
                "sample_top_url": st["best_url"],
            }
        )

    rows.sort(key=lambda r: (-r["visibility"], -r["ai_citations_count"], -r["keywords_ranked"], r["domain"]))
    for idx, r in enumerate(rows, 1):
        r["rank"] = idx
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit 100% of every discovered UK competitor URL across all 10 silos.")
    parser.add_argument("--workers", type=int, default=32, help="Parallel distinct-domain workers (default: 32)")
    parser.add_argument("--timeout", type=float, default=8.0, help="Per-request HTTP timeout in seconds (default: 8.0)")
    parser.add_argument("--domain-delay", type=float, default=0.35, help="Polite delay between same-domain requests")
    parser.add_argument("--skip-fetch", action="store_true", help="Only merge existing cached audits without live fetching")
    args = parser.parse_args(argv)

    serp_by_key, ai_by_key, audits_by_url, _ = _merge_inputs()
    _resolve_all_grounding_redirects(serp_by_key, ai_by_key, workers=args.workers, timeout_s=args.timeout)
    serp_snapshots = sorted(
        (s for s in serp_by_key.values() if s.get("items")),
        key=lambda s: (s["silo_key"], s["keyword"].lower(), s["engine"]),
    )
    ai_answers = sorted(ai_by_key.values(), key=lambda a: (a["silo_key"], a["query"].lower()))

    url_silos: dict[str, set[str]] = defaultdict(set)
    for snap in serp_snapshots:
        sk = snap.get("silo_key") or ""
        for it in snap.get("items") or []:
            u = str(it.get("url") or "").strip()
            d = _safe_domain(u)
            if _is_valid_http_url(u) and d and not _is_own_domain(d):
                url_silos[u].add(sk)
    for ai in ai_answers:
        sk = ai.get("silo_key") or ""
        for u in ai.get("citations") or []:
            u = str(u).strip()
            d = _safe_domain(u)
            if _is_valid_http_url(u) and d and not _is_own_domain(d):
                url_silos[u].add(sk)

    all_urls = sorted(url_silos.keys())
    uncached_by_domain: dict[str, list[str]] = defaultdict(list)
    for u in all_urls:
        if u not in audits_by_url:
            uncached_by_domain[_safe_domain(u)].append(u)

    uncached_total = sum(len(v) for v in uncached_by_domain.values())
    print(
        f"[audit-all] Merged SERPs={len(serp_snapshots)}, AI answers={len(ai_answers)}, "
        f"unique competitor URLs={len(all_urls)}, cached={len(all_urls) - uncached_total}, "
        f"to_audit={uncached_total} across {len(uncached_by_domain)} domains",
        flush=True,
    )

    if uncached_total > 0 and not args.skip_fetch:
        _install_threadsafe_robots_and_fetch(timeout_s=args.timeout)
        done_urls = 0
        done_doms = 0
        t0 = time.time()
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futs = {
                pool.submit(_audit_domain_batch, dom, urls, args.domain_delay): dom
                for dom, urls in uncached_by_domain.items()
            }
            for fut in as_completed(futs):
                dom = futs[fut]
                batch_res = fut.result()
                for aud in batch_res:
                    u = aud["url"]
                    silos = sorted(s for s in url_silos.get(u, set()) if s)
                    if silos:
                        aud["silo_key"] = silos[0]
                    audits_by_url[u] = aud
                done_urls += len(batch_res)
                done_doms += 1
                if done_doms % 100 == 0 or done_doms == len(uncached_by_domain):
                    elapsed = time.time() - t0
                    print(
                        f"[audit-all] Progress: {done_doms}/{len(uncached_by_domain)} domains, "
                        f"{done_urls}/{uncached_total} URLs ({elapsed:.1f}s)",
                        flush=True,
                    )

    # Retain audits strictly for all discovered competitor URLs (plus preserve silo_key)
    final_audits: list[dict[str, Any]] = []
    for u in all_urls:
        if u in audits_by_url:
            rec = dict(audits_by_url[u])
            silos = sorted(s for s in url_silos.get(u, set()) if s)
            if silos and not rec.get("silo_key"):
                rec["silo_key"] = silos[0]
            final_audits.append(rec)

    unaudited = [u for u in all_urls if u not in audits_by_url]
    ok_count = sum(1 for a in final_audits if a.get("status") == "ok")
    blocked_robots = sum(1 for a in final_audits if a.get("status") == "blocked_by_robots")
    non_html = sum(1 for a in final_audits if a.get("status") in ("non_html_binary", "non_html_or_empty"))
    http_err = sum(1 for a in final_audits if a.get("status") == "http_error")
    fetch_err = sum(1 for a in final_audits if a.get("status") in ("fetch_error", "blocked_unsafe_url"))

    directory = _build_all_competitors_directory(serp_snapshots, ai_answers, audits_by_url, url_silos)
    generated_at = datetime.now(timezone.utc).isoformat()

    comp_master = {
        "schema_version": "cc-live-competitors-2027.2",
        "generated_at": generated_at,
        "summary": {
            "serp_snapshots_total": len(serp_snapshots),
            "serp_result_rows_total": sum(len(s.get("items") or []) for s in serp_snapshots),
            "unique_competitor_urls_discovered": len(all_urls),
            "unique_competitor_domains_total": len(directory),
            "competitor_pages_attempted": len(final_audits),
            "competitor_pages_audited_ok": ok_count,
            "competitor_pages_blocked_by_robots": blocked_robots,
            "competitor_pages_non_html": non_html,
            "competitor_pages_http_error": http_err,
            "competitor_pages_fetch_error": fetch_err,
            "competitor_pages_blocked_or_err": len(final_audits) - ok_count,
            "unaudited_competitor_urls": len(unaudited),
            "ai_answers_total": len(ai_answers),
        },
        "serp_snapshots": serp_snapshots,
        "ai_answers": ai_answers,
        "competitor_page_audits": final_audits,
    }
    _write_json(COMPETITOR_MASTER_PATH, comp_master)

    dir_payload = {
        "schema_version": "cc-all-competitors-directory-2027.1",
        "generated_at": generated_at,
        "summary": {
            "total_competitor_domains": len(directory),
            "domains_with_ok_audit": sum(1 for r in directory if r["urls_audited_ok"] > 0),
            "domains_in_serps": sum(1 for r in directory if r["appearances"] > 0),
            "domains_in_ai_citations": sum(1 for r in directory if r["ai_citations_count"] > 0),
            "total_competitor_urls_discovered": len(all_urls),
            "total_competitor_urls_attempted": len(final_audits),
            "total_competitor_urls_ok": ok_count,
            "unaudited_competitor_urls": len(unaudited),
        },
        "competitors": directory,
    }
    _write_json(ALL_COMP_DIR_PATH, dir_payload)

    csv_cols = [
        "rank",
        "domain",
        "keywords_ranked",
        "appearances",
        "top3",
        "top10",
        "top20",
        "best_position",
        "avg_position",
        "visibility",
        "ai_citations_count",
        "silos_present",
        "urls_discovered",
        "urls_audited_attempted",
        "urls_audited_ok",
        "urls_blocked_or_error",
        "median_word_count",
        "max_word_count",
        "median_h2_count",
        "pages_with_tables",
        "schema_types",
        "sample_top_url",
    ]
    with ALL_COMP_CSV_PATH.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(csv_cols)
        for r in directory:
            writer.writerow(
                [
                    "|".join(v) if isinstance((v := r.get(c)), list) else ("" if v is None else v)
                    for c in csv_cols
                ]
            )

    print(json.dumps(comp_master["summary"], indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
