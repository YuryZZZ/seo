"""Create reusable handoff bundle metadata for engineers and LLMs."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Dict, List


ROOT = Path(__file__).resolve().parents[1]


def _sha256(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _rel(path: Path) -> str:
    return str(path.relative_to(ROOT)).replace("\\", "/")


def _collect_files(paths: List[Path]) -> List[Dict[str, object]]:
    rows = []
    for path in paths:
        if not path.exists():
            continue
        rows.append(
            {
                "path": _rel(path),
                "bytes": path.stat().st_size,
                "sha256": _sha256(path),
            }
        )
    return rows


def create_reuse_bundle(
    bundle_dir: Path,
    framework_json: Path,
    site_report_md: Path,
    drafts_manifest: Path,
) -> Dict[str, object]:
    bundle_dir.mkdir(parents=True, exist_ok=True)
    summary_path = bundle_dir / "summary.json"
    summary = {}
    if summary_path.exists():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))

    files = [
        framework_json,
        site_report_md,
        drafts_manifest,
        bundle_dir / "summary.json",
        bundle_dir / "knowledge_graph.json",
        bundle_dir / "service_structure_map.json",
        bundle_dir / "topic_subtopic_keyword_index.json",
        bundle_dir / "contract_clause_research_pack.json",
        bundle_dir / "cost_intelligence_model.json",
        bundle_dir / "crosslink_architecture.json",
        bundle_dir / "coverage_gap_report.json",
        bundle_dir / "production_exports" / "site_map.json",
        bundle_dir / "production_exports" / "service_topic_keyword_map.json",
        bundle_dir / "production_exports" / "page_blueprints.json",
        bundle_dir / "implementation_exports" / "implementation_exports_summary.json",
        bundle_dir / "implementation_exports" / "service_page_matrix.csv",
        bundle_dir / "implementation_exports" / "topic_subtopic_map.csv",
        bundle_dir / "implementation_exports" / "keyword_universe.csv",
        bundle_dir / "implementation_exports" / "keyword_batches_index.json",
        bundle_dir / "implementation_exports" / "page_generation_queue.jsonl",
        bundle_dir / "implementation_exports" / "internal_link_matrix.csv",
        bundle_dir / "implementation_exports" / "service_topic_subtopic_keyword_rollup.json",
        bundle_dir / "implementation_exports" / "rollout_plan.json",
        bundle_dir / "implementation_exports" / "rollout_sprint_backlog.csv",
        bundle_dir / "implementation_exports" / "service_release_waves.csv",
        bundle_dir / "implementation_exports" / "weekly_content_calendar.csv",
    ]
    file_inventory = _collect_files(files)

    manifest = {
        "bundle_name": "costs_contracts_full_scale_reuse",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "repo_root": str(ROOT),
        "counts": summary.get("counts", {}),
        "key_artifacts": file_inventory,
        "quick_start": {
            "all_in_one_command": (
                "python cli.py --json framework-costs-contracts-all "
                "--base-url https://example.com "
                "--output-json output/costs_contracts_framework_100k.json "
                "--output-md docs/COSTS_CONTRACTS_SITE_STRUCTURE_100k.md "
                "--full-scale-dir output/full_scale "
                "--drafts-dir output/site_100k "
                "--subfolder-dir implementations/costs-contracts "
                "--zip-path output/full_scale_reuse_bundle.zip "
                "--max-spokes-per-cluster 40 --max-repository-terms 5000 "
                "--target-keywords 100000 --target-topics 10000 --no-live"
            ),
            "full_framework_command": (
                "python cli.py --json framework-costs-contracts "
                "--base-url https://example.com "
                "--output-json output/costs_contracts_framework_100k.json "
                "--output-md docs/COSTS_CONTRACTS_SITE_STRUCTURE_100k.md "
                "--max-spokes-per-cluster 40 --max-repository-terms 5000 "
                "--target-keywords 100000 --target-topics 10000 --no-live"
            ),
            "full_scale_exports_command": (
                "python cli.py --json framework-costs-contracts-full-scale "
                "--base-url https://example.com "
                "--package-json output/costs_contracts_framework_100k.json "
                "--output-dir output/full_scale "
                "--max-spokes-per-cluster 40 --max-repository-terms 5000 "
                "--target-keywords 100000 --target-topics 10000 --no-live"
            ),
            "implementation_exports_command": (
                "python cli.py --json framework-costs-contracts-implementation-exports "
                "--framework-json output/costs_contracts_framework_100k.json "
                "--full-scale-dir output/full_scale "
                "--output-dir output/full_scale/implementation_exports "
                "--keyword-batch-size 5000"
            ),
            "rollout_plan_command": (
                "python cli.py --json framework-costs-contracts-rollout-plan "
                "--framework-json output/costs_contracts_framework_100k.json "
                "--full-scale-dir output/full_scale "
                "--implementation-exports-dir output/full_scale/implementation_exports "
                "--sprint-size 80"
            ),
            "drafts_command": (
                "python cli.py --json framework-costs-contracts-drafts "
                "--base-url https://example.com "
                "--package-json output/costs_contracts_framework_100k.json "
                "--output-dir output/site_100k --no-live"
            ),
            "validation_command": (
                "python cli.py --json framework-costs-contracts-validate "
                "--framework-json output/costs_contracts_framework_100k.json "
                "--full-scale-dir output/full_scale "
                "--drafts-dir output/site_100k "
                "--implementation-dir implementations/costs-contracts "
                "--min-keywords 300 --min-topics 12"
            ),
        },
        "load_order_for_llm": [
            _rel(framework_json),
            _rel(bundle_dir / "summary.json"),
            _rel(bundle_dir / "service_structure_map.json"),
            _rel(bundle_dir / "topic_subtopic_keyword_index.json"),
            _rel(bundle_dir / "contract_clause_research_pack.json"),
            _rel(bundle_dir / "cost_intelligence_model.json"),
            _rel(bundle_dir / "crosslink_architecture.json"),
            _rel(bundle_dir / "coverage_gap_report.json"),
            _rel(bundle_dir / "production_exports" / "site_map.json"),
            _rel(bundle_dir / "production_exports" / "service_topic_keyword_map.json"),
            _rel(bundle_dir / "production_exports" / "page_blueprints.json"),
            _rel(bundle_dir / "implementation_exports" / "implementation_exports_summary.json"),
            _rel(bundle_dir / "implementation_exports" / "service_topic_subtopic_keyword_rollup.json"),
            _rel(bundle_dir / "implementation_exports" / "page_generation_queue.jsonl"),
            _rel(bundle_dir / "implementation_exports" / "rollout_plan.json"),
            _rel(bundle_dir / "implementation_exports" / "rollout_sprint_backlog.csv"),
        ],
    }

    manifest_path = bundle_dir / "reuse_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    start_here = [
        "# Start Here (Reuse Bundle)",
        "",
        "Use this bundle to resume costs/contracts development immediately.",
        "",
        "## Core Files",
        f"- Framework package: `{_rel(framework_json)}`",
        f"- Full-scale summary: `{_rel(bundle_dir / 'summary.json')}`",
        f"- Reuse manifest: `{_rel(manifest_path)}`",
        "",
        "## What Is Included",
        "- 100k keyword universe + 10k topic/subtopic map",
        "- Service -> page -> topic -> subtopic -> keyword hierarchy",
        "- Contract clause research pack",
        "- Cost intelligence model",
        "- Cross-link architecture + gap report",
        "- Production exports for implementation",
        "",
        "## Quick Commands",
        "1. Run everything end-to-end:",
        f"   `{manifest['quick_start']['all_in_one_command']}`",
        "2. Rebuild full framework package only:",
        f"   `{manifest['quick_start']['full_framework_command']}`",
        "3. Rebuild full-scale exports only:",
        f"   `{manifest['quick_start']['full_scale_exports_command']}`",
        "4. Rebuild implementation exports:",
        f"   `{manifest['quick_start']['implementation_exports_command']}`",
        "5. Rebuild rollout plan and sprint backlog:",
        f"   `{manifest['quick_start']['rollout_plan_command']}`",
        "6. Rebuild markdown drafts only:",
        f"   `{manifest['quick_start']['drafts_command']}`",
        "7. Validate output consistency:",
        f"   `{manifest['quick_start']['validation_command']}`",
        "",
        "## LLM Handoff",
        f"Load files in order from `{_rel(manifest_path)}` key: `load_order_for_llm`.",
        "",
    ]
    (bundle_dir / "START_HERE.md").write_text("\n".join(start_here), encoding="utf-8")

    llm_prompt = [
        "# LLM Handoff Prompt",
        "",
        "You are continuing full-scale costs/contracts development.",
        "Use the artifact set referenced in `reuse_manifest.json`.",
        "",
        "Instructions:",
        "1. Read `load_order_for_llm` files in order.",
        "2. Preserve service/page/topic/subtopic/keyword contracts.",
        "3. Keep outputs compatible with production export files.",
        "4. If extending scale, update `summary.json` and `reuse_manifest.json`.",
        "5. Do not use WordPress assumptions.",
        "",
        "Primary goals:",
        "- Maintain complete service structure and contract/cost coverage.",
        "- Improve topic and keyword quality while preserving hierarchy.",
        "- Keep gap report with zero hard gaps.",
        "",
    ]
    (bundle_dir / "LLM_HANDOFF_PROMPT.md").write_text("\n".join(llm_prompt), encoding="utf-8")

    engineer_quickstart = [
        "# Engineer Quickstart",
        "",
        "## Prerequisites",
        "- Python environment used by this repo.",
        "- Run from repository root.",
        "",
        "## Rebuild Commands",
        f"- `{manifest['quick_start']['all_in_one_command']}`",
        f"- `{manifest['quick_start']['full_framework_command']}`",
        f"- `{manifest['quick_start']['full_scale_exports_command']}`",
        f"- `{manifest['quick_start']['implementation_exports_command']}`",
        f"- `{manifest['quick_start']['rollout_plan_command']}`",
        f"- `{manifest['quick_start']['drafts_command']}`",
        f"- `{manifest['quick_start']['validation_command']}`",
        "",
        "## Validation",
        "- `python -m pytest tests/test_full_scale_builder.py tests/test_keyword_researcher_framework.py tests/test_generate_framework_script.py tests/test_cli_framework_command.py tests/test_cli_framework_drafts_command.py`",
        "",
        "## Entry Artifacts",
        f"- `{_rel(bundle_dir / 'summary.json')}`",
        f"- `{_rel(bundle_dir / 'production_exports' / 'site_map.json')}`",
        f"- `{_rel(bundle_dir / 'production_exports' / 'service_topic_keyword_map.json')}`",
        f"- `{_rel(bundle_dir / 'production_exports' / 'page_blueprints.json')}`",
        "",
    ]
    (bundle_dir / "ENGINEER_QUICKSTART.md").write_text("\n".join(engineer_quickstart), encoding="utf-8")

    return manifest


def main() -> int:
    bundle_dir = ROOT / "output" / "full_scale"
    framework_json = ROOT / "output" / "costs_contracts_framework_100k.json"
    site_report_md = ROOT / "docs" / "COSTS_CONTRACTS_SITE_STRUCTURE_100k.md"
    drafts_manifest = ROOT / "output" / "site_100k" / "_manifest.json"
    manifest = create_reuse_bundle(
        bundle_dir=bundle_dir,
        framework_json=framework_json,
        site_report_md=site_report_md,
        drafts_manifest=drafts_manifest,
    )
    print(f"Wrote: {bundle_dir / 'reuse_manifest.json'}")
    print(f"Tracked files: {len(manifest.get('key_artifacts', []))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
