#!/usr/bin/env python3
"""Prepare Costs & Contracts Silo SEO audit manifest and 10 shard input packets.

Fetches first-party unpublished development HTML from https://www.costsandcontracts.co.uk
(explicitly owned staging site with intentional Disallow: / and noindex, nofollow),
parses each live page with search_silo.page_audit.parse_html(), computes intra-silo vs
cross-silo internal links, adds AI Mode query fan-out seeds, and writes:
  - docs/costs_contracts_silo_research/live_url_manifest.json
  - docs/costs_contracts_silo_research/inputs/input_shard_01.json .. input_shard_10.json

Never prints secrets or touches third-party robots.txt-blocked hosts.
"""

from __future__ import annotations

import concurrent.futures
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SEARCH_SILO_DIR = REPO_ROOT / "search-silo"
if str(SEARCH_SILO_DIR) not in sys.path:
    sys.path.insert(0, str(SEARCH_SILO_DIR))

from search_silo.ai_visibility import expand_fanout_queries  # noqa: E402
from search_silo.page_audit import parse_html  # noqa: E402

BASE_ORIGIN = "https://www.costsandcontracts.co.uk"
OVERVIEW_URL = f"{BASE_ORIGIN}/overview"
OUTPUT_DIR = REPO_ROOT / "docs" / "costs_contracts_silo_research"
INPUTS_DIR = OUTPUT_DIR / "inputs"
SHARDS_DIR = OUTPUT_DIR / "shards"
REQUEST_TIMEOUT = 20
MAX_WORKERS = 6
USER_AGENT = "CostsAndContracts-FirstPartyDevAudit/1.0"

PLANNED_PAGES_BY_SHARD: dict[int, list[dict[str, str]]] = {
    1: [
        {
            "url_path": "/services/dispute-resolution/defending-a-notice-of-adjudication",
            "anchor_label": "Defending a Notice of Adjudication",
            "page_role": "planned_money_spoke",
            "seed_topic": "defend notice of adjudication uk",
        },
        {
            "url_path": "/services/dispute-resolution/payment-notices-and-pay-less-notices",
            "anchor_label": "Payment Notices and Pay Less Notices",
            "page_role": "planned_money_spoke",
            "seed_topic": "pay less notice construction act uk",
        },
        {
            "url_path": "/services/dispute-resolution/smash-and-grab-adjudication",
            "anchor_label": "Smash and Grab Adjudication",
            "page_role": "planned_money_spoke",
            "seed_topic": "smash and grab adjudication consultant uk",
        },
        {
            "url_path": "/services/dispute-resolution/true-value-adjudication",
            "anchor_label": "True Value Adjudication",
            "page_role": "planned_money_spoke",
            "seed_topic": "true value adjudication uk",
        },
        {
            "url_path": "/services/dispute-resolution/adjudication-enforcement",
            "anchor_label": "Adjudication Enforcement (TCC)",
            "page_role": "planned_money_spoke",
            "seed_topic": "adjudication enforcement tcc uk",
        },
        {
            "url_path": "/services/dispute-resolution/construction-adjudication-costs",
            "anchor_label": "Construction Adjudication Costs",
            "page_role": "planned_money_spoke",
            "seed_topic": "construction adjudication costs uk",
        },
    ],
    2: [
        {
            "url_path": "/services/contract-management/jct-2024-contract-advisory",
            "anchor_label": "JCT 2024 Contract Advisory",
            "page_role": "planned_money_spoke",
            "seed_topic": "jct 2024 contract advisory uk",
        },
        {
            "url_path": "/services/contract-management/nec4-contract-management-and-compensation-events",
            "anchor_label": "NEC4 Contract Management and Compensation Events",
            "page_role": "planned_money_spoke",
            "seed_topic": "nec4 compensation event consultant uk",
        },
        {
            "url_path": "/services/contract-management/extension-of-time-and-loss-and-expense-claims",
            "anchor_label": "Extension of Time and Loss and Expense Claims",
            "page_role": "planned_money_spoke",
            "seed_topic": "extension of time claim consultant uk",
        },
        {
            "url_path": "/services/contract-management/contract-termination-and-insolvency-advisory",
            "anchor_label": "Contract Termination and Insolvency Advisory",
            "page_role": "planned_money_spoke",
            "seed_topic": "construction contract termination advice uk",
        },
    ],
    3: [
        {
            "url_path": "/services/quantity-surveying/retention-release-and-defects-valuation",
            "anchor_label": "Retention Release and Defects Valuation",
            "page_role": "planned_money_spoke",
            "seed_topic": "construction retention release claim uk",
        },
        {
            "url_path": "/services/quantity-surveying/quantum-expert-witness-services",
            "anchor_label": "Quantum Expert Witness Services",
            "page_role": "planned_money_spoke",
            "seed_topic": "quantum expert witness construction uk",
        },
    ],
    10: [
        {
            "url_path": "/about",
            "anchor_label": "About Costs & Contracts",
            "page_role": "core_trust",
            "seed_topic": "about costs and contracts uk construction consultants",
        },
        {
            "url_path": "/case-studies",
            "anchor_label": "Construction Dispute & Commercial Case Studies",
            "page_role": "core_trust",
            "seed_topic": "construction adjudication final account case studies uk",
        },
        {
            "url_path": "/guides/pay-less-notice-template-and-deadlines",
            "anchor_label": "Pay Less Notice Template and Deadlines",
            "page_role": "guide",
            "seed_topic": "pay less notice template deadlines uk",
        },
        {
            "url_path": "/guides/jct-2024-vs-jct-2016-key-changes",
            "anchor_label": "JCT 2024 vs JCT 2016 Key Changes",
            "page_role": "guide",
            "seed_topic": "jct 2024 vs jct 2016 key changes",
        },
        {
            "url_path": "/guides/nec4-clause-61-3-time-bar-explained",
            "anchor_label": "NEC4 Clause 61.3 Time Bar Explained",
            "page_role": "guide",
            "seed_topic": "nec4 clause 61.3 time bar explained",
        },
        {
            "url_path": "/guides/building-safety-act-2022-commercial-impact",
            "anchor_label": "Building Safety Act 2022 Commercial Impact",
            "page_role": "guide",
            "seed_topic": "building safety act 2022 commercial impact construction",
        },
        {
            "url_path": "/guides/construction-contra-charges-and-set-off",
            "anchor_label": "Construction Contra Charges and Set-Off",
            "page_role": "guide",
            "seed_topic": "construction contra charges and set off uk",
        },
        {
            "url_path": "/guides/quantum-and-delay-evidence-checklist",
            "anchor_label": "Quantum and Delay Evidence Checklist",
            "page_role": "guide",
            "seed_topic": "construction quantum and delay evidence checklist",
        },
    ],
}

SHARD_META: dict[int, dict[str, str]] = {
    1: {
        "silo_key": "dispute-resolution",
        "silo_name": "Dispute Resolution, Adjudication & Payment Notices",
        "commercial_tier": "Tier 1 — Core Money Silo",
        "silo_prefix": "/services/dispute-resolution",
    },
    2: {
        "silo_key": "contract-management",
        "silo_name": "Contract Management, JCT 2024 & NEC4 Advisory",
        "commercial_tier": "Tier 1 — Core Money Silo",
        "silo_prefix": "/services/contract-management",
    },
    3: {
        "silo_key": "quantity-surveying",
        "silo_name": "Quantity Surveying, Valuations & Final Accounts",
        "commercial_tier": "Tier 1 — Core Money Silo",
        "silo_prefix": "/services/quantity-surveying",
    },
    4: {
        "silo_key": "cost-advice",
        "silo_name": "Cost Advice, Pre-Contract Planning & Procurement Act 2023",
        "commercial_tier": "Tier 2 — Pre-Contract Commercial",
        "silo_prefix": "/services/cost-advice",
    },
    5: {
        "silo_key": "project-management",
        "silo_name": "Project Management, Employer's Agent & Forensic Planning",
        "commercial_tier": "Tier 2 — Client/Employer Delivery",
        "silo_prefix": "/services/project-management",
    },
    6: {
        "silo_key": "project-management-for-builders",
        "silo_name": "Project Management for Builders & Subcontractors UK",
        "commercial_tier": "Tier 2 — Persona Silo (SME Builders & Subcontractors)",
        "silo_prefix": "/services/project-management-for-builders",
    },
    7: {
        "silo_key": "quality-control",
        "silo_name": "Quality Control, Building Safety Act 2022 & Defects",
        "commercial_tier": "Tier 3 — Supporting / Technical Compliance",
        "silo_prefix": "/services/quality-control",
    },
    8: {
        "silo_key": "risk-management",
        "silo_name": "Risk Management, QRA, Insurance & NEC4 Early Warnings",
        "commercial_tier": "Tier 3 — Supporting / Commercial Risk",
        "silo_prefix": "/services/risk-management",
    },
    9: {
        "silo_key": "health-and-safety-management",
        "silo_name": "Health & Safety Management, CDM 2015 & HSE Compliance",
        "commercial_tier": "Tier 3 — Supporting / Statutory Compliance",
        "silo_prefix": "/services/health-and-safety-management",
    },
    10: {
        "silo_key": "guides-tools-core",
        "silo_name": "Guides, Interactive UK Calculators & Core Trust Architecture",
        "commercial_tier": "Tier 1 — Funnel, Link-Magnet & E-E-A-T Trust Layer",
        "silo_prefix": "/guides + /tools + core",
    },
}

SKIP_ASSET_EXTS = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".webp",
    ".ico",
    ".pdf",
    ".css",
    ".js",
    ".json",
    ".xml",
    ".txt",
)


class AnchorExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.anchors: list[tuple[str, str]] = []
        self._in_a = False
        self._href = ""
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "a":
            href = dict(attrs).get("href") or ""
            if href:
                self._in_a = True
                self._href = href
                self._buf = []

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "a" and self._in_a:
            text = " ".join("".join(self._buf).split())
            self.anchors.append((self._href, text))
            self._in_a = False
            self._href = ""
            self._buf = []

    def handle_data(self, data: str) -> None:
        if self._in_a:
            self._buf.append(data)


def normalize_path(raw_path: str) -> str:
    path = (raw_path or "").strip()
    if not path:
        return "/"
    if not path.startswith("/"):
        path = "/" + path
    if path != "/":
        path = path.rstrip("/")
    return path or "/"


def silo_group_of(path: str) -> str:
    parts = [p for p in normalize_path(path).split("/") if p]
    if not parts:
        return "root"
    if parts[0] == "services" and len(parts) >= 2:
        return f"services/{parts[1]}"
    return parts[0]


def assign_shard(path: str) -> int:
    norm = normalize_path(path)
    for sid in range(1, 10):
        prefix = SHARD_META[sid]["silo_prefix"]
        if norm == prefix or norm.startswith(prefix + "/"):
            return sid
    return 10


def infer_live_role(path: str) -> str:
    norm = normalize_path(path)
    if norm in ("/", "/overview", "/services", "/contact", "/about", "/case-studies"):
        return "core_trust"
    if norm == "/guides":
        return "silo_hub"
    if norm.startswith("/guides/"):
        return "guide"
    if norm == "/tools":
        return "silo_hub"
    if norm.startswith("/tools/"):
        return "calculator_tool"
    parts = [p for p in norm.split("/") if p]
    if len(parts) == 2 and parts[0] == "services":
        return "silo_hub"
    return "commercial_subservice"


def fetch_html(url: str) -> tuple[int, str, str]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        raw = resp.read()
        html = raw.decode(charset, errors="replace")
        return resp.status, html, resp.geturl()


def _safe_urlsplit(base_url: str, href: str) -> urllib.parse.SplitResult | None:
    """Resolve href against base_url and split it, returning None on malformed URLs."""
    try:
        abs_url = urllib.parse.urljoin(base_url, href).split("#", 1)[0]
        parts = urllib.parse.urlsplit(abs_url)
        _ = parts.hostname
        return parts
    except ValueError:
        return None


def extract_live_links(overview_html: str) -> list[dict[str, str]]:
    parser = AnchorExtractor()
    parser.feed(overview_html)
    by_path: dict[str, str] = {}
    for href, label in parser.anchors:
        if href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        parts = _safe_urlsplit(BASE_ORIGIN, href)
        if parts is None:
            continue
        host = (parts.hostname or "").lower()
        if not host.endswith("costsandcontracts.co.uk"):
            continue
        if parts.query:
            continue
        norm = normalize_path(parts.path)
        if norm == "/search":
            continue
        if any(norm.lower().endswith(ext) for ext in SKIP_ASSET_EXTS):
            continue
        clean_label = label.strip()
        if clean_label.lower() == "skip to content":
            continue
        existing = by_path.get(norm, "")
        if not existing or (existing.lower() == "costs & contracts" and clean_label):
            by_path[norm] = clean_label or existing

    # Ensure root "/" and "/overview" are always present
    by_path.setdefault("/", "Costs & Contracts")
    by_path.setdefault("/overview", "Overview")

    items = [
        {
            "url_path": p,
            "canonical_url": f"{BASE_ORIGIN}{p}" if p != "/" else f"{BASE_ORIGIN}/",
            "anchor_label": by_path[p],
            "page_role": infer_live_role(p),
            "dev_status": "live_unpublished_dev",
            "shard_id": assign_shard(p),
            "silo_group": silo_group_of(p),
        }
        for p in sorted(by_path.keys())
    ]
    return items


def audit_single_live_page(entry: dict[str, Any]) -> dict[str, Any]:
    url = entry["canonical_url"]
    norm_path = entry["url_path"]
    cur_group = entry["silo_group"]
    try:
        status_code, html, final_url = fetch_html(url)
    except urllib.error.HTTPError as exc:
        return {
            **entry,
            "fetch_status": "http_error",
            "status_code": exc.code,
            "final_url": url,
            "parsed_audit": None,
            "same_silo_links": 0,
            "cross_silo_links": 0,
            "same_silo_targets": [],
            "cross_silo_targets": [],
            "ai_query_fanout_seed": expand_fanout_queries(entry["anchor_label"] + " UK", "gb")[:6],
            "audit_error": f"HTTP {exc.code}",
        }
    except Exception as exc:
        return {
            **entry,
            "fetch_status": "fetch_error",
            "status_code": None,
            "final_url": url,
            "parsed_audit": None,
            "same_silo_links": 0,
            "cross_silo_links": 0,
            "same_silo_targets": [],
            "cross_silo_targets": [],
            "ai_query_fanout_seed": expand_fanout_queries(entry["anchor_label"] + " UK", "gb")[:6],
            "audit_error": f"{type(exc).__name__}: {str(exc)[:180]}",
        }

    parsed = parse_html(final_url, html)
    anchor_parser = AnchorExtractor()
    anchor_parser.feed(html)
    same_silo: set[str] = set()
    cross_silo: set[str] = set()
    for href, _ in anchor_parser.anchors:
        if href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        parts = _safe_urlsplit(final_url, href)
        if parts is None:
            continue
        host = (parts.hostname or "").lower()
        if not host.endswith("costsandcontracts.co.uk"):
            continue
        target_path = normalize_path(parts.path)
        if target_path == norm_path or target_path == "/search":
            continue
        if any(target_path.lower().endswith(ext) for ext in SKIP_ASSET_EXTS):
            continue
        if silo_group_of(target_path) == cur_group:
            same_silo.add(target_path)
        else:
            cross_silo.add(target_path)

    # Compact parsed_audit suitable for both manifest and Search Silo store.save_audit
    audit_record = {
        "url": url,
        "final_url": final_url,
        "domain": "costsandcontracts.co.uk",
        "status": "ok" if 200 <= status_code < 300 else "http_error",
        "status_code": status_code,
        **parsed,
        "same_silo_links": len(same_silo),
        "cross_silo_links": len(cross_silo),
    }

    seed_kw = parsed.get("h1") or entry["anchor_label"] or norm_path.strip("/")
    return {
        **entry,
        "fetch_status": audit_record["status"],
        "status_code": status_code,
        "final_url": final_url,
        "parsed_audit": audit_record,
        "same_silo_links": len(same_silo),
        "cross_silo_links": len(cross_silo),
        "same_silo_targets": sorted(same_silo)[:30],
        "cross_silo_targets_sample": sorted(cross_silo)[:20],
        "ai_query_fanout_seed": expand_fanout_queries(f"{seed_kw} UK", "gb")[:6],
        "audit_error": None,
    }


def write_strict_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False)
    path.write_text(text + "\n", encoding="utf-8")


def main() -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    INPUTS_DIR.mkdir(parents=True, exist_ok=True)
    SHARDS_DIR.mkdir(parents=True, exist_ok=True)

    print(f"Fetching overview: {OVERVIEW_URL}")
    status_code, overview_html, final_overview_url = fetch_html(OVERVIEW_URL)
    print(f"Overview HTTP {status_code} ({final_overview_url}, {len(overview_html)} chars)")
    if status_code != 200:
        print(f"ERROR: Unexpected overview HTTP {status_code}", file=sys.stderr)
        return 1

    live_entries = extract_live_links(overview_html)
    print(f"Discovered {len(live_entries)} unique live content URLs (excluding /search).")

    audited_live: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = [pool.submit(audit_single_live_page, entry) for entry in live_entries]
        for idx, fut in enumerate(concurrent.futures.as_completed(futures), 1):
            audited_live.append(fut.result())
            if idx % 25 == 0 or idx == len(live_entries):
                print(f"  Audited {idx}/{len(live_entries)} live pages...")

    audited_live.sort(key=lambda r: (r["shard_id"], r["url_path"]))
    ok_count = sum(1 for r in audited_live if r["fetch_status"] == "ok")
    err_pages = [r["url_path"] for r in audited_live if r["fetch_status"] != "ok"]

    # Check staging robots.txt & sitemap.xml & llms.txt & /about status once
    staging_checks: dict[str, Any] = {}
    for check_path in ("/robots.txt", "/sitemap.xml", "/llms.txt", "/about"):
        u = f"{BASE_ORIGIN}{check_path}"
        try:
            st, body, fu = fetch_html(u)
            staging_checks[check_path] = {
                "url": u,
                "final_url": fu,
                "status_code": st,
                "sample": body[:200].strip(),
            }
        except urllib.error.HTTPError as exc:
            staging_checks[check_path] = {"url": u, "status_code": exc.code, "sample": ""}
        except Exception as exc:
            staging_checks[check_path] = {"url": u, "status_code": None, "error": str(exc)[:120]}

    # Group into 10 shards and append planned gap pages
    by_shard: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in audited_live:
        by_shard[row["shard_id"]].append(row)

    live_paths_all = {r["url_path"] for r in audited_live}
    planned_total = 0
    shard_counts: dict[str, dict[str, int]] = {}

    for sid in range(1, 11):
        meta = SHARD_META[sid]
        live_rows = by_shard.get(sid, [])
        planned_rows: list[dict[str, Any]] = []
        for pp in PLANNED_PAGES_BY_SHARD.get(sid, []):
            norm_pp = normalize_path(pp["url_path"])
            if norm_pp in live_paths_all:
                continue
            planned_total += 1
            planned_rows.append(
                {
                    "url_path": norm_pp,
                    "canonical_url": f"{BASE_ORIGIN}{norm_pp}",
                    "anchor_label": pp["anchor_label"],
                    "page_role": pp["page_role"],
                    "dev_status": "planned_gap",
                    "shard_id": sid,
                    "silo_group": silo_group_of(norm_pp),
                    "fetch_status": "not_yet_built",
                    "status_code": None,
                    "final_url": None,
                    "parsed_audit": None,
                    "same_silo_links": 0,
                    "cross_silo_links": 0,
                    "same_silo_targets": [],
                    "cross_silo_targets_sample": [],
                    "ai_query_fanout_seed": expand_fanout_queries(pp["seed_topic"], "gb")[:6],
                    "audit_error": None,
                }
            )

        shard_packet = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "site_origin": BASE_ORIGIN,
            "site_domain": "costsandcontracts.co.uk",
            "site_state": "unpublished_under_development",
            "shard_id": sid,
            "silo_key": meta["silo_key"],
            "silo_name": meta["silo_name"],
            "commercial_tier": meta["commercial_tier"],
            "silo_prefix": meta["silo_prefix"],
            "counts": {
                "live_pages": len(live_rows),
                "planned_gap_pages": len(planned_rows),
                "total_pages": len(live_rows) + len(planned_rows),
            },
            "pages": live_rows + planned_rows,
        }
        shard_path = INPUTS_DIR / f"input_shard_{sid:02d}.json"
        write_strict_json(shard_path, shard_packet)
        shard_counts[f"shard_{sid:02d}"] = shard_packet["counts"]

    manifest = {
        "schema_version": "cc-silo-manifest-1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "site_origin": BASE_ORIGIN,
        "site_domain": "costsandcontracts.co.uk",
        "legacy_cloudrun_domain": "costs-and-contracts-30591337479.europe-west2.run.app",
        "site_state": "unpublished_under_development",
        "staging_gate_checks": staging_checks,
        "summary": {
            "live_pages_discovered": len(audited_live),
            "live_pages_http_200": ok_count,
            "live_pages_errors": len(err_pages),
            "live_error_paths": err_pages,
            "planned_gap_pages": planned_total,
            "total_target_pages": len(audited_live) + planned_total,
        },
        "shard_counts": shard_counts,
        "live_pages": [
            {
                "url_path": r["url_path"],
                "shard_id": r["shard_id"],
                "page_role": r["page_role"],
                "status_code": r["status_code"],
                "word_count": (r["parsed_audit"] or {}).get("word_count"),
                "same_silo_links": r["same_silo_links"],
                "cross_silo_links": r["cross_silo_links"],
                "title": (r["parsed_audit"] or {}).get("title"),
                "meta_description_length": (r["parsed_audit"] or {}).get("meta_description_length"),
                "h1": (r["parsed_audit"] or {}).get("h1"),
                "schema_types": (r["parsed_audit"] or {}).get("schema_types"),
            }
            for r in audited_live
        ],
    }
    write_strict_json(OUTPUT_DIR / "live_url_manifest.json", manifest)

    print("=== MANIFEST SUMMARY ===")
    print(json.dumps(manifest["summary"], indent=2))
    print("=== SHARD COUNTS ===")
    print(json.dumps(shard_counts, indent=2))
    print("=== STAGING CHECKS ===")
    print(json.dumps(staging_checks, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
