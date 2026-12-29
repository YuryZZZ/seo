#!/usr/bin/env python3
"""
Reusable CLI & Python Engine for the 2026 SEO, GEO & Web Sales Framework.

Examples:
    python docs/industry_updates_2025_2026/framework/runner.py --list
    python docs/industry_updates_2025_2026/framework/runner.py --pillar 02_geo_and_gsc_visibility
    python docs/industry_updates_2025_2026/framework/runner.py --date 2026-12-09
    python docs/industry_updates_2025_2026/framework/runner.py --audit docs/industry_updates_2025_2026/framework/sample_audit_input.json
    python docs/industry_updates_2025_2026/framework/runner.py --export-rules
"""

from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

FRAMEWORK_DIR = Path(__file__).resolve().parent
PILLARS_DIR = FRAMEWORK_DIR / "pillars"
CATALOG_PATH = FRAMEWORK_DIR.parent / "updates_catalog.json"


def list_pillars() -> list[str]:
    return sorted(p.stem for p in PILLARS_DIR.glob("*.json"))


def load_pillar(pillar_id: str) -> dict[str, Any]:
    path = PILLARS_DIR / f"{pillar_id}.json"
    if not path.exists():
        matches = [p for p in PILLARS_DIR.glob("*.json") if pillar_id.lower() in p.stem.lower()]
        if not matches:
            raise FileNotFoundError(f"Unknown pillar: {pillar_id}. Available: {list_pillars()}")
        path = matches[0]
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def load_catalog() -> dict[str, Any]:
    with CATALOG_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def matching_updates_for_date(
    target_date: str,
    window_days: int = 7,
    categories: set[str] | None = None,
) -> list[dict[str, Any]]:
    td = date.fromisoformat(target_date)
    pad = timedelta(days=window_days)
    matches: list[dict[str, Any]] = []
    for u in load_catalog().get("updates", []):
        if categories and u.get("category") not in categories:
            continue
        start_s = u.get("date_start")
        end_s = u.get("date_end") or start_s
        if not start_s:
            continue
        start = date.fromisoformat(start_s)
        end = date.fromisoformat(end_s)
        if (start - pad) <= td <= (end + pad):
            matches.append(u)
    return matches


def evaluate_audit(payload: dict[str, Any]) -> dict[str, Any]:
    """Evaluate a site/campaign snapshot against the 2026 framework thresholds."""
    checks: list[dict[str, Any]] = []

    def add_check(rule_id: str, pillar: str, passed: bool, message: str) -> None:
        checks.append({
            "rule_id": rule_id,
            "pillar": pillar,
            "status": "PASS" if passed else "FAIL",
            "message": message,
        })

    # Pillar 01: Update window check (ranking rollouts only)
    if "anomaly_date" in payload:
        overlaps = matching_updates_for_date(
            payload["anomaly_date"],
            categories={"core_update", "spam_update", "discover"},
        )
        add_check(
            "ALG-01",
            "01_algorithm_and_recovery",
            len(overlaps) == 0,
            (
                f"No Google update overlap around {payload['anomaly_date']}."
                if not overlaps
                else f"Overlaps {len(overlaps)} update(s): {', '.join(u['title'] for u in overlaps)} — suppress reactive rewrites."
            ),
        )

    # Pillar 02: GEO & GSC
    if "llms_txt_weight" in payload:
        add_check(
            "GEO-05",
            "02_geo_and_gsc_visibility",
            float(payload["llms_txt_weight"]) == 0.0,
            f"llms_txt_weight={payload['llms_txt_weight']} (required: 0.0).",
        )
    if "fan_out_coverage" in payload:
        cov = float(payload["fan_out_coverage"])
        add_check(
            "GEO-03",
            "02_geo_and_gsc_visibility",
            cov >= 0.80,
            f"fan_out_coverage={cov:.2f} (required: >= 0.80).",
        )
    if "single_sentence_section_ratio" in payload:
        ratio = float(payload["single_sentence_section_ratio"])
        add_check(
            "GEO-04",
            "02_geo_and_gsc_visibility",
            ratio <= 0.20,
            f"single_sentence_section_ratio={ratio:.2f} (required: <= 0.20).",
        )

    # Pillar 03: Technical & Schema
    if "ssr_token_coverage" in payload:
        cov = float(payload["ssr_token_coverage"])
        add_check(
            "TECH-01",
            "03_technical_and_schema",
            cov >= 0.90,
            f"ssr_token_coverage={cov:.2f} (required: >= 0.90).",
        )
    if "inp_p75_ms" in payload:
        inp = float(payload["inp_p75_ms"])
        add_check(
            "TECH-02",
            "03_technical_and_schema",
            inp <= 200.0,
            f"inp_p75_ms={inp} (required: <= 200).",
        )
    if "lcp_p75_ms" in payload:
        lcp = float(payload["lcp_p75_ms"])
        add_check(
            "TECH-02",
            "03_technical_and_schema",
            lcp <= 2500.0,
            f"lcp_p75_ms={lcp} (required: <= 2500).",
        )
    if "cls_p75" in payload:
        cls = float(payload["cls_p75"])
        add_check(
            "TECH-02",
            "03_technical_and_schema",
            cls <= 0.10,
            f"cls_p75={cls} (required: <= 0.10).",
        )
    if "schema_types" in payload:
        retired = {"FAQPage", "HowTo"}
        found = sorted(set(payload["schema_types"]) & retired)
        add_check(
            "TECH-03",
            "03_technical_and_schema",
            len(found) == 0,
            "No retired schema types emitted." if not found else f"Retired schema types found: {', '.join(found)}.",
        )

    # Pillar 04: Agentic Commerce
    if "min_product_image_px" in payload:
        px = int(payload["min_product_image_px"])
        add_check(
            "COM-01",
            "04_agentic_commerce_feeds",
            px >= 500,
            f"min_product_image_px={px} (required: >= 500).",
        )

    # Pillar 05: Paid Media
    if "pmax_image_extraction_opted_out" in payload:
        opted_out = bool(payload["pmax_image_extraction_opted_out"])
        add_check(
            "PAID-01",
            "05_paid_media_governance",
            opted_out,
            "PMax GENERATE_IMAGE_EXTRACTION explicitly opted out." if opted_out else "PMax GENERATE_IMAGE_EXTRACTION still ON by default.",
        )

    # Pillar 06: CRO & Tracking
    if "tracking_variance_pct" in payload:
        var = float(payload["tracking_variance_pct"])
        add_check(
            "CRO-01",
            "06_cro_and_tracking",
            var < 2.0,
            f"tracking_variance_pct={var:.2f}% (required: < 2.0%).",
        )
    if "mobile_cvr_pct" in payload:
        mcvr = float(payload["mobile_cvr_pct"])
        add_check(
            "CRO-03",
            "06_cro_and_tracking",
            mcvr >= 2.0,
            f"mobile_cvr_pct={mcvr:.2f}% (2026 floor: 2.0%, target: >= 3.0%).",
        )

    passed = sum(1 for c in checks if c["status"] == "PASS")
    failed = sum(1 for c in checks if c["status"] == "FAIL")
    return {
        "total_checks": len(checks),
        "passed": passed,
        "failed": failed,
        "pass_rate": round(passed / len(checks), 4) if checks else 1.0,
        "checks": checks,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="2026 SEO, GEO & Web Sales Reusable Framework Runner")
    parser.add_argument("--list", action="store_true", help="List all 6 framework pillars.")
    parser.add_argument("--pillar", help="Print full JSON definition of a pillar.")
    parser.add_argument("--date", help="Check Google update window overlap for YYYY-MM-DD.")
    parser.add_argument("--audit", help="Path to JSON snapshot payload to evaluate against framework rules.")
    parser.add_argument("--export-rules", action="store_true", help="Print flat JSON array of all rules across all pillars.")
    args = parser.parse_args()

    if args.list:
        for pid in list_pillars():
            p = load_pillar(pid)
            print(f"{pid:32} | {p.get('priority', ''):2} | {len(p.get('rules', []))} rules | {p.get('title')}")
        return 0

    if args.pillar:
        print(json.dumps(load_pillar(args.pillar), indent=2))
        return 0

    if args.date:
        matches = matching_updates_for_date(args.date)
        print(json.dumps(matches, indent=2))
        return 0

    if args.audit:
        with open(args.audit, "r", encoding="utf-8") as f:
            payload = json.load(f)
        report = evaluate_audit(payload)
        print(json.dumps(report, indent=2))
        return 0 if report["failed"] == 0 else 1

    if args.export_rules:
        all_rules = []
        for pid in list_pillars():
            p = load_pillar(pid)
            for r in p.get("rules", []):
                entry = dict(r)
                entry["pillar_id"] = pid
                all_rules.append(entry)
        print(json.dumps(all_rules, indent=2))
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
