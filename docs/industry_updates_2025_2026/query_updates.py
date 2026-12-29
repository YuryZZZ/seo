#!/usr/bin/env python3
"""
Quick CLI query tool for docs/industry_updates_2025_2026/updates_catalog.json.

Examples:
    python docs/industry_updates_2025_2026/query_updates.py --summary
    python docs/industry_updates_2025_2026/query_updates.py --date 2026-12-09
    python docs/industry_updates_2025_2026/query_updates.py --category core_update
    python docs/industry_updates_2025_2026/query_updates.py --module src/seo_analytics.py
    python docs/industry_updates_2025_2026/query_updates.py --severity high --json
"""

from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

CATALOG_PATH = Path(__file__).with_name("updates_catalog.json")


def load_catalog(path: Path = CATALOG_PATH) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def parse_iso(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def filter_updates(
    updates: list[dict[str, Any]],
    *,
    target_date: str | None = None,
    window_days: int = 7,
    category: str | None = None,
    severity: str | None = None,
    module: str | None = None,
) -> list[dict[str, Any]]:
    results = updates

    if category:
        cat_l = category.lower()
        results = [u for u in results if u.get("category", "").lower() == cat_l]

    if severity:
        sev_l = severity.lower()
        results = [u for u in results if u.get("severity", "").lower() == sev_l]

    if module:
        mod_l = module.lower()
        results = [
            u
            for u in results
            if any(mod_l in m.lower() for m in u.get("repo_modules", []))
        ]

    if target_date:
        td = date.fromisoformat(target_date)
        pad = timedelta(days=window_days)
        matched = []
        for u in results:
            start = parse_iso(u.get("date_start"))
            end = parse_iso(u.get("date_end")) or start
            if not start:
                continue
            if (start - pad) <= td <= (end + pad):
                matched.append(u)
        results = matched

    return results


def print_table(updates: list[dict[str, Any]]) -> None:
    if not updates:
        print("No matching updates found.")
        return

    for u in updates:
        end = u.get("date_end") or "ongoing"
        print(
            f"[{u.get('severity', '').upper():6}] {u.get('date_start')} -> {end:10} | "
            f"{u.get('category', ''):16} | {u.get('title')}"
        )
        print(f"         Summary: {u.get('summary')}")
        actions = u.get("action_items") or []
        if actions:
            print(f"         Actions: {'; '.join(actions)}")
        mods = u.get("repo_modules") or []
        if mods:
            print(f"         Modules: {', '.join(mods)}")
        print()


def print_summary(catalog: dict[str, Any]) -> None:
    meta = catalog.get("metadata", {})
    updates = catalog.get("updates", [])
    print(f"{meta.get('title')} ({meta.get('window_start')} -> {meta.get('window_end')})")
    print(f"Total entries: {len(updates)}")

    by_cat: dict[str, int] = {}
    for u in updates:
        c = u.get("category", "unknown")
        by_cat[c] = by_cat.get(c, 0) + 1

    print("\nBy category:")
    for cat, count in sorted(by_cat.items(), key=lambda x: (-x[1], x[0])):
        print(f"  - {cat}: {count}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Query 2025-2026 SEO & Web Sales updates catalog.")
    parser.add_argument("--date", help="Check updates overlapping YYYY-MM-DD (default ±7 days).")
    parser.add_argument("--window", type=int, default=7, help="Padding days around --date (default: 7).")
    parser.add_argument("--category", help="Filter by category (e.g., core_update, spam_update, gsc).")
    parser.add_argument("--severity", help="Filter by severity (high, medium, info).")
    parser.add_argument("--module", help="Filter by repo module substring (e.g., seo_analytics.py).")
    parser.add_argument("--summary", action="store_true", help="Print catalog summary counts.")
    parser.add_argument("--json", action="store_true", help="Output filtered results as JSON.")
    args = parser.parse_args()

    catalog = load_catalog()
    if args.summary:
        print_summary(catalog)
        return 0

    filtered = filter_updates(
        catalog.get("updates", []),
        target_date=args.date,
        window_days=args.window,
        category=args.category,
        severity=args.severity,
        module=args.module,
    )

    if args.json:
        print(json.dumps(filtered, indent=2))
    else:
        print_table(filtered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
