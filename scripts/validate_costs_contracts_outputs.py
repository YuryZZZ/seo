"""Validate costs/contracts framework and full-scale output integrity (offline/zero-GCP)."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

import yaml


ROOT = Path(__file__).resolve().parents[1]


def _reject_non_finite_constant(token: str) -> Any:
    """Reject non-RFC8259 JSON constants (NaN, Infinity, -Infinity)."""
    raise ValueError(f"non_finite_json_constant:{token}")


def _has_null_byte(path: Optional[Path | str]) -> bool:
    if path is None:
        return False
    return "\x00" in str(path)


def _exists(path: Path) -> bool:
    if _has_null_byte(path):
        return False
    try:
        return path.exists() and path.is_file()
    except (OSError, ValueError):
        return False


def _read_json(path: Path) -> Dict[str, Any]:
    """Strict RFC-8259 JSON object reader (rejects NaN/Infinity and non-dict roots)."""
    if _has_null_byte(path):
        raise ValueError(f"null_byte_path:{path}")
    raw = path.read_text(encoding="utf-8")
    data = json.loads(raw, parse_constant=_reject_non_finite_constant)
    if not isinstance(data, dict):
        raise ValueError(f"expected_json_object:{type(data).__name__}")
    return data


def _read_json_checked(
    path: Path,
    label: str,
    *,
    expect_dict: bool = True,
) -> Tuple[Any, Optional[str]]:
    """Read and validate a JSON artifact without raising unhandled exceptions."""
    if _has_null_byte(path):
        return None, f"invalid_path_null_byte:{label}"
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return None, f"unreadable_json:{label}:{type(exc).__name__}"

    try:
        data = json.loads(raw, parse_constant=_reject_non_finite_constant)
    except (json.JSONDecodeError, ValueError, RecursionError) as exc:
        reason = str(exc) if "non_finite_json_constant" in str(exc) else type(exc).__name__
        return None, f"invalid_json:{label}:{reason}"

    if expect_dict and not isinstance(data, dict):
        return None, f"non_object_json:{label}:{type(data).__name__}"
    if not expect_dict and not isinstance(data, (dict, list)):
        return None, f"invalid_json_container:{label}:{type(data).__name__}"
    return data, None


def _as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> List[Any]:
    return value if isinstance(value, list) else []


def _safe_int(value: Any, default: int = 0) -> Tuple[int, bool]:
    """Parse an integer count safely, rejecting booleans, non-finite floats, and strings."""
    if value is None:
        return default, True
    if isinstance(value, bool):
        return default, False
    if isinstance(value, int):
        return value, True
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            return default, False
        return int(value), True
    return default, False


def _sanitize_json_value(value: Any) -> Any:
    """Ensure all serialized output values are finite and RFC-8259 compliant."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): _sanitize_json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_json_value(item) for item in value]
    return value


def _resolve_services_yaml_path(services_yaml: Path | None) -> Tuple[Path, bool]:
    """Resolve services.yaml path with auto-fallback to archive/services.yaml."""
    default_primary = ROOT / "services.yaml"
    default_archive = ROOT / "archive" / "services.yaml"

    if services_yaml is None:
        if _exists(default_primary):
            return default_primary, False
        if _exists(default_archive):
            return default_archive, True
        return default_primary, False

    if _has_null_byte(services_yaml):
        return services_yaml, False

    try:
        is_default_primary = services_yaml.resolve() == default_primary.resolve()
    except (OSError, ValueError):
        is_default_primary = False

    if is_default_primary and not _exists(services_yaml) and _exists(default_archive):
        return default_archive, True

    return services_yaml, False


def _load_expected_services(
    services_yaml_path: Path,
    *,
    active_only: bool = False,
) -> Tuple[set[str], List[str], List[str]]:
    errors: List[str] = []
    warnings: List[str] = []
    if _has_null_byte(services_yaml_path):
        errors.append("invalid_path_null_byte:services_yaml")
        return set(), errors, warnings
    if not _exists(services_yaml_path):
        warnings.append(f"services_yaml_missing:{services_yaml_path}")
        return set(), errors, warnings
    try:
        raw_cfg = yaml.safe_load(services_yaml_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError, ValueError) as exc:
        errors.append(f"invalid_services_yaml:{type(exc).__name__}")
        return set(), errors, warnings

    if raw_cfg is None:
        return set(), errors, warnings
    if not isinstance(raw_cfg, dict):
        errors.append(f"invalid_services_yaml_structure:{type(raw_cfg).__name__}")
        return set(), errors, warnings

    services_block = raw_cfg.get("services")
    if services_block is None:
        return set(), errors, warnings
    if not isinstance(services_block, dict):
        errors.append(f"invalid_services_block:{type(services_block).__name__}")
        return set(), errors, warnings

    expected: set[str] = set()
    for k, cfg in services_block.items():
        if not isinstance(k, str) or not k.strip():
            continue
        if active_only and isinstance(cfg, dict) and cfg.get("enabled_by_default") is False:
            continue
        expected.add(str(k))
    return expected, errors, warnings


def _make_check(name: str, ok: bool, detail: str) -> Dict[str, Any]:
    return {"name": name, "ok": ok, "detail": detail}


def validate_outputs(
    framework_json: Path,
    full_scale_dir: Path,
    drafts_dir: Path,
    implementation_dir: Path | None = None,
    min_keywords: int = 300,
    min_topics: int = 12,
    services_yaml: Path | None = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []
    check_results: List[Dict[str, Any]] = []

    if isinstance(min_keywords, bool) or not isinstance(min_keywords, int) or min_keywords < 0:
        errors.append(f"invalid_min_keywords:{min_keywords}")
    if isinstance(min_topics, bool) or not isinstance(min_topics, int) or min_topics < 0:
        errors.append(f"invalid_min_topics:{min_topics}")

    input_paths: List[Tuple[str, Path]] = [
        ("framework_json", framework_json),
        ("full_scale_dir", full_scale_dir),
        ("drafts_dir", drafts_dir),
    ]
    if implementation_dir is not None:
        input_paths.append(("implementation_dir", implementation_dir))

    services_yaml_path, services_yaml_fallback = _resolve_services_yaml_path(services_yaml)
    input_paths.append(("services_yaml", services_yaml_path))

    path_errors: List[str] = []
    for label, p in input_paths:
        if _has_null_byte(p):
            path_errors.append(f"invalid_path_null_byte:{label}")
    if path_errors:
        errors.extend(path_errors)
        check_results.append(_make_check("path_validation", False, "; ".join(path_errors)))
        return {
            "ok": False,
            "status": "error",
            "zero_gcp": True,
            "errors": errors,
            "warnings": warnings,
            "check_results": check_results,
            "checks": {},
        }
    check_results.append(_make_check("path_validation", True, "All input paths valid"))

    required_files: List[Tuple[str, Path, bool]] = [
        ("framework_json", framework_json, True),
        ("summary.json", full_scale_dir / "summary.json", True),
        ("service_structure_map.json", full_scale_dir / "service_structure_map.json", True),
        ("coverage_gap_report.json", full_scale_dir / "coverage_gap_report.json", True),
        ("production_exports/site_map.json", full_scale_dir / "production_exports" / "site_map.json", False),
        (
            "production_exports/service_topic_keyword_map.json",
            full_scale_dir / "production_exports" / "service_topic_keyword_map.json",
            False,
        ),
        (
            "production_exports/page_blueprints.json",
            full_scale_dir / "production_exports" / "page_blueprints.json",
            False,
        ),
        ("drafts/_manifest.json", drafts_dir / "_manifest.json", True),
    ]

    missing_files: List[str] = []
    for _label, path, _expect_dict in required_files:
        if not _exists(path):
            err = f"missing_required_file:{path}"
            errors.append(err)
            missing_files.append(str(path))

    if missing_files:
        check_results.append(
            _make_check("required_files", False, f"Missing {len(missing_files)} required artifact(s)")
        )
        return {
            "ok": False,
            "status": "error",
            "zero_gcp": True,
            "errors": errors,
            "warnings": warnings,
            "check_results": check_results,
            "checks": {},
        }
    check_results.append(_make_check("required_files", True, f"All {len(required_files)} required files present"))

    parsed_artifacts: Dict[str, Any] = {}
    json_errors: List[str] = []
    for label, path, expect_dict in required_files:
        data, err = _read_json_checked(path, label, expect_dict=expect_dict)
        if err is not None:
            json_errors.append(err)
        else:
            parsed_artifacts[label] = data

    if json_errors:
        errors.extend(json_errors)
        check_results.append(_make_check("json_integrity", False, "; ".join(json_errors)))
        return {
            "ok": False,
            "status": "error",
            "zero_gcp": True,
            "errors": errors,
            "warnings": warnings,
            "check_results": check_results,
            "checks": {},
        }
    check_results.append(_make_check("json_integrity", True, "All JSON artifacts valid RFC-8259 without NaN/Inf"))

    framework: Dict[str, Any] = parsed_artifacts["framework_json"]
    summary: Dict[str, Any] = parsed_artifacts["summary.json"]
    service_map: Dict[str, Any] = parsed_artifacts["service_structure_map.json"]
    gap_report: Dict[str, Any] = parsed_artifacts["coverage_gap_report.json"]
    drafts_manifest: Dict[str, Any] = parsed_artifacts["drafts/_manifest.json"]

    expected_services, yaml_errors, yaml_warnings = _load_expected_services(
        services_yaml_path,
        active_only=services_yaml_fallback,
    )
    errors.extend(yaml_errors)
    warnings.extend(yaml_warnings)
    if yaml_errors:
        services_detail = "; ".join(yaml_errors)
    elif yaml_warnings:
        services_detail = f"Skipped service-set comparison ({'; '.join(yaml_warnings)})"
    elif services_yaml_fallback:
        services_detail = f"Loaded {len(expected_services)} expected service(s) (fallback: {services_yaml_path})"
    else:
        services_detail = f"Loaded {len(expected_services)} expected service(s)"
    check_results.append(
        _make_check(
            "services_config",
            not yaml_errors,
            services_detail,
        )
    )

    keyword_universe = framework.get("keyword_universe", [])
    if not isinstance(keyword_universe, list):
        errors.append(f"invalid_field_type:framework.keyword_universe:{type(keyword_universe).__name__}")
        keyword_universe = []
    framework_keywords = len(keyword_universe)

    research_dossier = _as_dict(framework.get("research_dossier"))
    topics_raw = research_dossier.get("topics", [])
    if not isinstance(topics_raw, list):
        errors.append(f"invalid_field_type:framework.research_dossier.topics:{type(topics_raw).__name__}")
        topics_raw = []
    framework_topics = len(topics_raw)

    service_page_map_raw = _as_list(research_dossier.get("service_page_topic_keyword_map"))
    framework_services = {
        str(row.get("service_name"))
        for row in service_page_map_raw
        if isinstance(row, dict) and isinstance(row.get("service_name"), str) and row.get("service_name")
    }

    full_scale_services_raw = _as_list(service_map.get("services"))
    full_scale_services = {
        str(row.get("service_name"))
        for row in full_scale_services_raw
        if isinstance(row, dict) and isinstance(row.get("service_name"), str) and row.get("service_name")
    }

    kw_ok = framework_keywords >= min_keywords
    if not kw_ok:
        errors.append(f"keywords_below_threshold:{framework_keywords}<{min_keywords}")
    check_results.append(
        _make_check("keyword_threshold", kw_ok, f"{framework_keywords} >= {min_keywords}")
    )

    topics_ok = framework_topics >= min_topics
    if not topics_ok:
        errors.append(f"topics_below_threshold:{framework_topics}<{min_topics}")
    check_results.append(
        _make_check("topic_threshold", topics_ok, f"{framework_topics} >= {min_topics}")
    )

    svc_errors: List[str] = []
    svc_warnings: List[str] = []
    if expected_services and not expected_services.issubset(framework_services):
        missing = sorted(expected_services - framework_services)
        if services_yaml_fallback:
            svc_warnings.append(f"archive_fallback_framework_missing_services:{missing}")
        else:
            svc_errors.append(f"framework_missing_services:{missing}")
    if expected_services and not expected_services.issubset(full_scale_services):
        missing = sorted(expected_services - full_scale_services)
        if services_yaml_fallback:
            svc_warnings.append(f"archive_fallback_full_scale_missing_services:{missing}")
        else:
            svc_errors.append(f"full_scale_missing_services:{missing}")
    errors.extend(svc_errors)
    warnings.extend(svc_warnings)
    if svc_errors:
        svc_detail = "; ".join(svc_errors)
    elif svc_warnings:
        svc_detail = (
            f"framework={len(framework_services)}, full_scale={len(full_scale_services)} "
            f"(archive fallback drift warnings: {len(svc_warnings)})"
        )
    else:
        svc_detail = f"framework={len(framework_services)}, full_scale={len(full_scale_services)}"
    check_results.append(
        _make_check(
            "service_coverage",
            not svc_errors,
            svc_detail,
        )
    )

    summary_counts_raw = summary.get("counts", {})
    if not isinstance(summary_counts_raw, dict):
        errors.append(f"invalid_field_type:summary.counts:{type(summary_counts_raw).__name__}")
        summary_counts: Dict[str, Any] = {}
    else:
        summary_counts = summary_counts_raw

    summary_kw, summary_kw_valid = _safe_int(summary_counts.get("keywords", 0), 0)
    summary_topics, summary_topics_valid = _safe_int(summary_counts.get("topics", 0), 0)
    summary_gaps, summary_gaps_valid = _safe_int(summary_counts.get("gaps", 0), 0)

    gap_errors: List[str] = []
    if not summary_kw_valid:
        gap_errors.append("invalid_summary_count:keywords")
    elif summary_kw < framework_keywords:
        warnings.append("summary_keywords_less_than_framework_keywords")

    if not summary_topics_valid:
        gap_errors.append("invalid_summary_count:topics")
    elif summary_topics < framework_topics:
        warnings.append("summary_topics_less_than_framework_topics")

    if not summary_gaps_valid:
        gap_errors.append("invalid_summary_count:gaps")
    elif summary_gaps > 0:
        gap_errors.append(f"hard_gaps_present:{summary_gaps}")

    errors.extend(gap_errors)
    check_results.append(
        _make_check(
            "summary_and_gaps",
            not gap_errors,
            f"gaps={summary_gaps}" if not gap_errors else "; ".join(gap_errors),
        )
    )

    gap_warnings_raw = gap_report.get("warnings", [])
    if isinstance(gap_warnings_raw, list):
        if gap_warnings_raw:
            warnings.append(f"gap_report_warnings:{len(gap_warnings_raw)}")
    elif gap_warnings_raw is not None:
        warnings.append(f"gap_report_warnings_non_list:{type(gap_warnings_raw).__name__}")

    draft_count, draft_count_valid = _safe_int(drafts_manifest.get("draft_count", 0), 0)
    draft_ok = draft_count_valid and draft_count > 0
    if not draft_count_valid:
        errors.append("invalid_draft_count")
    elif draft_count <= 0:
        errors.append("draft_count_zero")
    check_results.append(
        _make_check(
            "drafts_manifest",
            draft_ok,
            f"draft_count={draft_count}" if draft_ok else "draft_count invalid or <= 0",
        )
    )

    if implementation_dir is not None:
        impl_manifest = implementation_dir / "IMPLEMENTATION_MANIFEST.json"
        if _exists(impl_manifest):
            impl, impl_err = _read_json_checked(impl_manifest, "IMPLEMENTATION_MANIFEST.json", expect_dict=True)
            if impl_err is not None:
                errors.append(impl_err)
                check_results.append(_make_check("implementation_manifest", False, impl_err))
            else:
                impl_counts = _as_dict(impl.get("counts"))
                impl_kw, impl_kw_valid = _safe_int(impl_counts.get("keywords", 0), 0)
                impl_topics, impl_topics_valid = _safe_int(impl_counts.get("topics", 0), 0)
                if not impl_kw_valid:
                    warnings.append("implementation_keywords_invalid")
                elif impl_kw < framework_keywords:
                    warnings.append("implementation_keywords_less_than_framework_keywords")
                if not impl_topics_valid:
                    warnings.append("implementation_topics_invalid")
                elif impl_topics < framework_topics:
                    warnings.append("implementation_topics_less_than_framework_topics")
                check_results.append(_make_check("implementation_manifest", True, "Manifest loaded and checked"))
        else:
            warnings.append(f"implementation_manifest_missing:{impl_manifest}")
            check_results.append(
                _make_check("implementation_manifest", True, "Optional manifest absent (warning recorded)")
            )

    ok = len(errors) == 0
    return {
        "ok": ok,
        "status": "success" if ok else "error",
        "zero_gcp": True,
        "errors": errors,
        "warnings": warnings,
        "check_results": check_results,
        "checks": _sanitize_json_value(
            {
                "framework_keywords": framework_keywords,
                "framework_topics": framework_topics,
                "framework_service_map_entries": len(framework_services),
                "full_scale_services": len(full_scale_services),
                "summary_counts": summary_counts,
                "draft_count": draft_count,
                "expected_services": sorted(expected_services),
                "services_yaml_path": str(services_yaml_path),
                "services_yaml_fallback": services_yaml_fallback,
            }
        ),
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate offline Costs & Contracts framework and full-scale output integrity (zero-GCP).",
    )
    parser.add_argument(
        "--framework-json",
        type=Path,
        default=ROOT / "output" / "costs_contracts_framework_100k.json",
        help="Path to costs_contracts_framework_100k.json",
    )
    parser.add_argument(
        "--full-scale-dir",
        type=Path,
        default=ROOT / "output" / "full_scale",
        help="Path to output/full_scale directory",
    )
    parser.add_argument(
        "--drafts-dir",
        type=Path,
        default=ROOT / "output" / "site_100k",
        help="Path to output/site_100k drafts directory",
    )
    parser.add_argument(
        "--implementation-dir",
        type=Path,
        default=ROOT / "implementations" / "costs-contracts",
        help="Optional path to implementations/costs-contracts directory",
    )
    parser.add_argument(
        "--no-implementation-dir",
        action="store_true",
        help="Skip optional implementation manifest check",
    )
    parser.add_argument(
        "--services-yaml",
        type=Path,
        default=None,
        help="Path to services.yaml (defaults to services.yaml with auto-fallback to archive/services.yaml)",
    )
    parser.add_argument("--min-keywords", type=int, default=300, help="Minimum required keywords")
    parser.add_argument("--min-topics", type=int, default=12, help="Minimum required topics")
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit strict RFC-8259 JSON report to stdout",
    )
    return parser


def _format_human_report(report: Dict[str, Any]) -> str:
    lines = [
        f"Costs & Contracts Output Validation: {'PASS' if report.get('ok') else 'FAIL'} "
        f"(status={report.get('status')}, zero_gcp={report.get('zero_gcp')})",
    ]
    for chk in report.get("check_results", []):
        mark = "OK" if chk.get("ok") else "FAIL"
        lines.append(f"  [{mark}] {chk.get('name')}: {chk.get('detail')}")
    if report.get("warnings"):
        lines.append(f"Warnings ({len(report['warnings'])}):")
        for w in report["warnings"]:
            lines.append(f"  - {w}")
    if report.get("errors"):
        lines.append(f"Errors ({len(report['errors'])}):")
        for e in report["errors"]:
            lines.append(f"  - {e}")
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    implementation_dir = None if args.no_implementation_dir else args.implementation_dir

    report = validate_outputs(
        framework_json=args.framework_json,
        full_scale_dir=args.full_scale_dir,
        drafts_dir=args.drafts_dir,
        implementation_dir=implementation_dir,
        min_keywords=args.min_keywords,
        min_topics=args.min_topics,
        services_yaml=args.services_yaml,
    )
    if args.as_json:
        print(json.dumps(report, indent=2, allow_nan=False))
    else:
        print(_format_human_report(report))
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
