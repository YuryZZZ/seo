"""Validate costs/contracts framework and full-scale output integrity."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any, Dict, List

import yaml


ROOT = Path(__file__).resolve().parents[1]


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _exists(path: Path) -> bool:
    return path.exists() and path.is_file()


def validate_outputs(
    framework_json: Path,
    full_scale_dir: Path,
    drafts_dir: Path,
    implementation_dir: Path | None = None,
    min_keywords: int = 300,
    min_topics: int = 12,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    required_files = [
        framework_json,
        full_scale_dir / "summary.json",
        full_scale_dir / "service_structure_map.json",
        full_scale_dir / "coverage_gap_report.json",
        full_scale_dir / "production_exports" / "site_map.json",
        full_scale_dir / "production_exports" / "service_topic_keyword_map.json",
        full_scale_dir / "production_exports" / "page_blueprints.json",
        drafts_dir / "_manifest.json",
    ]
    for path in required_files:
        if not _exists(path):
            errors.append(f"missing_required_file:{path}")

    if errors:
        return {
            "status": "error",
            "errors": errors,
            "warnings": warnings,
            "checks": {},
        }

    framework = _read_json(framework_json)
    summary = _read_json(full_scale_dir / "summary.json")
    service_map = _read_json(full_scale_dir / "service_structure_map.json")
    gap_report = _read_json(full_scale_dir / "coverage_gap_report.json")
    drafts_manifest = _read_json(drafts_dir / "_manifest.json")

    services_cfg = yaml.safe_load((ROOT / "services.yaml").read_text(encoding="utf-8")) or {}
    expected_services = set((services_cfg.get("services") or {}).keys())

    framework_keywords = len(framework.get("keyword_universe", []))
    framework_topics = len(framework.get("research_dossier", {}).get("topics", []))
    framework_services = {
        row.get("service_name")
        for row in framework.get("research_dossier", {}).get("service_page_topic_keyword_map", [])
    }
    full_scale_services = {
        row.get("service_name")
        for row in service_map.get("services", [])
    }

    if framework_keywords < min_keywords:
        errors.append(f"keywords_below_threshold:{framework_keywords}<{min_keywords}")
    if framework_topics < min_topics:
        errors.append(f"topics_below_threshold:{framework_topics}<{min_topics}")

    if expected_services and not expected_services.issubset(framework_services):
        missing = sorted(expected_services - framework_services)
        errors.append(f"framework_missing_services:{missing}")
    if expected_services and not expected_services.issubset(full_scale_services):
        missing = sorted(expected_services - full_scale_services)
        errors.append(f"full_scale_missing_services:{missing}")

    summary_counts = summary.get("counts", {})
    if summary_counts.get("keywords", 0) < framework_keywords:
        warnings.append("summary_keywords_less_than_framework_keywords")
    if summary_counts.get("topics", 0) < framework_topics:
        warnings.append("summary_topics_less_than_framework_topics")
    if summary_counts.get("gaps", 0) > 0:
        errors.append(f"hard_gaps_present:{summary_counts.get('gaps')}")

    gap_warnings = gap_report.get("warnings", [])
    if gap_warnings:
        warnings.append(f"gap_report_warnings:{len(gap_warnings)}")

    draft_count = drafts_manifest.get("draft_count", 0)
    if draft_count <= 0:
        errors.append("draft_count_zero")

    if implementation_dir:
        impl_manifest = implementation_dir / "IMPLEMENTATION_MANIFEST.json"
        if _exists(impl_manifest):
            impl = _read_json(impl_manifest)
            impl_counts = impl.get("counts", {})
            if impl_counts.get("keywords", 0) < framework_keywords:
                warnings.append("implementation_keywords_less_than_framework_keywords")
            if impl_counts.get("topics", 0) < framework_topics:
                warnings.append("implementation_topics_less_than_framework_topics")
        else:
            warnings.append(f"implementation_manifest_missing:{impl_manifest}")

    return {
        "status": "success" if not errors else "error",
        "errors": errors,
        "warnings": warnings,
        "checks": {
            "framework_keywords": framework_keywords,
            "framework_topics": framework_topics,
            "framework_service_map_entries": len(framework_services),
            "full_scale_services": len(full_scale_services),
            "summary_counts": summary_counts,
            "draft_count": draft_count,
            "expected_services": sorted(expected_services),
        },
    }


def main() -> int:
    framework_json = ROOT / "output" / "costs_contracts_framework_100k.json"
    full_scale_dir = ROOT / "output" / "full_scale"
    drafts_dir = ROOT / "output" / "site_100k"
    implementation_dir = ROOT / "implementations" / "costs-contracts"
    report = validate_outputs(
        framework_json=framework_json,
        full_scale_dir=full_scale_dir,
        drafts_dir=drafts_dir,
        implementation_dir=implementation_dir,
        min_keywords=300,
        min_topics=12,
    )
    print(json.dumps(report, indent=2))
    return 0 if report.get("status") == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
