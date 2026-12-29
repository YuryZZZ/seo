"""Build full-scale costs/contracts research artifacts from framework package."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Dict, Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.generate_costs_contracts_framework import generate_framework_artifacts
from src.full_scale_cost_contracts import FullScaleCostContractsBuilder


def build_full_scale_artifacts(
    package_json: Path,
    output_dir: Path,
    base_url: str = "https://example.com",
    enable_live: bool = True,
    max_spokes_per_cluster: int = 40,
    max_repository_terms: int = 5000,
    target_keyword_count: int = 100000,
    target_topic_count: int = 10000,
) -> Dict[str, Any]:
    if package_json.exists():
        package = json.loads(package_json.read_text(encoding="utf-8"))
    else:
        package = generate_framework_artifacts(
            base_url=base_url,
            json_path=package_json,
            md_path=ROOT / "docs" / "COSTS_CONTRACTS_SITE_STRUCTURE_100k.md",
            enable_live=enable_live,
            max_spokes_per_cluster=max_spokes_per_cluster,
            max_repository_terms=max_repository_terms,
            target_keyword_count=target_keyword_count,
            target_topic_count=target_topic_count,
        )

    builder = FullScaleCostContractsBuilder(repo_root=ROOT)
    summary = builder.build_from_package(package=package, output_dir=output_dir)
    return summary


def main() -> int:
    package_json = ROOT / "output" / "costs_contracts_framework_100k.json"
    output_dir = ROOT / "output" / "full_scale"
    summary = build_full_scale_artifacts(
        package_json=package_json,
        output_dir=output_dir,
        base_url="https://example.com",
        enable_live=True,
        max_spokes_per_cluster=40,
        max_repository_terms=5000,
        target_keyword_count=100000,
        target_topic_count=10000,
    )
    print(f"Wrote summary: {output_dir / 'summary.json'}")
    print(json.dumps(summary["counts"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
