"""Build full-scale costs/contracts research artifacts from framework package."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any, Dict, Optional, Sequence
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.generate_costs_contracts_framework import generate_framework_artifacts
from src.full_scale_cost_contracts import FullScaleCostContractsBuilder

DEFAULT_BASE_URL = "http://localhost:3000"


def _default_base_url() -> str:
    env_url = os.environ.get("SEO_SITE_BASE_URL", "").strip()
    return env_url or DEFAULT_BASE_URL


def _validate_base_url(base_url: str) -> str:
    if not isinstance(base_url, str) or not base_url.strip():
        raise ValueError("base_url must be a non-empty http(s) URL")
    cleaned = base_url.strip()
    if any(ord(ch) < 32 or ord(ch) == 127 or ch.isspace() for ch in cleaned):
        raise ValueError(f"Invalid whitespace or control character in base_url: {base_url!r}")
    try:
        parsed = urlparse(cleaned)
        _ = parsed.port
    except ValueError as exc:
        raise ValueError(f"Malformed base_url: {base_url!r}") from exc
    if parsed.scheme not in ("http", "https") or not parsed.netloc or not parsed.hostname:
        raise ValueError(f"base_url must include http(s) scheme and host: {base_url!r}")
    return cleaned.rstrip("/")


def _validate_positive_int(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} must be a positive integer, got {value!r}")
    return value


def build_full_scale_artifacts(
    package_json: Path,
    output_dir: Path,
    base_url: Optional[str] = None,
    enable_live: bool = False,
    max_spokes_per_cluster: int = 40,
    max_repository_terms: int = 5000,
    target_keyword_count: int = 100000,
    target_topic_count: int = 10000,
    md_path: Optional[Path] = None,
) -> Dict[str, Any]:
    effective_base_url = _validate_base_url(base_url if base_url is not None else _default_base_url())
    _validate_positive_int("max_spokes_per_cluster", max_spokes_per_cluster)
    _validate_positive_int("max_repository_terms", max_repository_terms)
    _validate_positive_int("target_keyword_count", target_keyword_count)
    _validate_positive_int("target_topic_count", target_topic_count)

    if package_json.exists():
        package = json.loads(package_json.read_text(encoding="utf-8"))
    else:
        package_json.parent.mkdir(parents=True, exist_ok=True)
        effective_md_path = md_path if md_path is not None else package_json.with_suffix(".md")
        effective_md_path.parent.mkdir(parents=True, exist_ok=True)
        package = generate_framework_artifacts(
            base_url=effective_base_url,
            json_path=package_json,
            md_path=effective_md_path,
            enable_live=enable_live,
            max_spokes_per_cluster=max_spokes_per_cluster,
            max_repository_terms=max_repository_terms,
            target_keyword_count=target_keyword_count,
            target_topic_count=target_topic_count,
        )

    builder = FullScaleCostContractsBuilder(repo_root=ROOT)
    summary = builder.build_from_package(package=package, output_dir=output_dir)
    return summary


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build full-scale costs/contracts research artifacts (offline-first).",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        default=False,
        help="Force offline mode with zero live network API calls (default behavior unless --live is set)",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        default=False,
        help="Allow live keyword/SERP API calls when generating a missing framework package",
    )
    parser.add_argument(
        "--base-url",
        type=str,
        default=None,
        help=f"Base URL for generated site links (default: $SEO_SITE_BASE_URL or {DEFAULT_BASE_URL})",
    )
    parser.add_argument(
        "--package-json",
        type=Path,
        default=None,
        help="Path to framework package JSON (defaults into --output-dir when --output-dir is specified)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Output directory for full-scale artifacts (default: output/full_scale)",
    )
    parser.add_argument(
        "--target-keywords",
        type=int,
        default=1200,
        help="Target keyword count when generating a new framework package (default: 1200)",
    )
    parser.add_argument(
        "--target-topics",
        type=int,
        default=133,
        help="Target topic count when generating a new framework package (default: 133)",
    )
    parser.add_argument(
        "--max-spokes-per-cluster",
        type=int,
        default=None,
        help="Maximum spoke pages per cluster (auto-scaled from --target-topics when omitted)",
    )
    parser.add_argument(
        "--max-repository-terms",
        type=int,
        default=None,
        help="Maximum repository terms to scan (auto-scaled from --target-keywords when omitted)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit strict JSON build summary to stdout",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    enable_live = bool(args.live and not args.offline)
    effective_base_url = _validate_base_url(args.base_url if args.base_url is not None else _default_base_url())
    target_keywords = _validate_positive_int("--target-keywords", args.target_keywords)
    target_topics = _validate_positive_int("--target-topics", args.target_topics)

    max_spokes = (
        _validate_positive_int("--max-spokes-per-cluster", args.max_spokes_per_cluster)
        if args.max_spokes_per_cluster is not None
        else min(40, max(2, target_topics))
    )
    max_repo_terms = (
        _validate_positive_int("--max-repository-terms", args.max_repository_terms)
        if args.max_repository_terms is not None
        else min(5000, max(200, target_keywords))
    )

    if args.output_dir is not None:
        output_dir = args.output_dir
        package_json = args.package_json if args.package_json is not None else (output_dir / "costs_contracts_framework.json")
    else:
        output_dir = ROOT / "output" / "full_scale"
        package_json = args.package_json if args.package_json is not None else (ROOT / "output" / "costs_contracts_framework_100k.json")

    summary = build_full_scale_artifacts(
        package_json=package_json,
        output_dir=output_dir,
        base_url=effective_base_url,
        enable_live=enable_live,
        max_spokes_per_cluster=max_spokes,
        max_repository_terms=max_repo_terms,
        target_keyword_count=target_keywords,
        target_topic_count=target_topics,
    )
    result = {
        **summary,
        "offline": not enable_live,
        "base_url": effective_base_url,
        "package_json": str(package_json),
        "requested_targets": {
            "target_keywords": target_keywords,
            "target_topics": target_topics,
            "max_spokes_per_cluster": max_spokes,
            "max_repository_terms": max_repo_terms,
        },
    }
    if args.as_json:
        print(json.dumps(result, indent=2, allow_nan=False))
    else:
        print(f"Wrote summary: {Path(summary['output_dir']) / 'summary.json'}")
        print(json.dumps(summary["counts"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
