"""Tests for full-scale costs/contracts artifact builder."""

from pathlib import Path

from scripts.build_full_scale_cost_contracts import build_full_scale_artifacts
from scripts.generate_costs_contracts_framework import generate_framework_artifacts


def test_build_full_scale_artifacts_writes_outputs():
    repo_root = Path(__file__).resolve().parents[1]
    temp_dir = repo_root / "output" / "test_artifacts" / "full_scale"
    temp_dir.mkdir(parents=True, exist_ok=True)

    package_json = temp_dir / "framework_small.json"
    package_md = temp_dir / "framework_small.md"
    output_dir = temp_dir / "exports"

    generate_framework_artifacts(
        base_url="https://example.com",
        json_path=package_json,
        md_path=package_md,
        enable_live=False,
        max_spokes_per_cluster=4,
        max_repository_terms=600,
        target_keyword_count=1200,
        target_topic_count=300,
    )

    summary = build_full_scale_artifacts(
        package_json=package_json,
        output_dir=output_dir,
        base_url="https://example.com",
        enable_live=False,
        max_spokes_per_cluster=4,
        max_repository_terms=600,
        target_keyword_count=1200,
        target_topic_count=300,
    )

    assert summary["counts"]["services"] >= 6
    assert summary["counts"]["topics"] >= 300
    assert summary["counts"]["keywords"] >= 1200

    assert (output_dir / "knowledge_graph.json").exists()
    assert (output_dir / "service_structure_map.json").exists()
    assert (output_dir / "topic_subtopic_keyword_index.json").exists()
    assert (output_dir / "contract_clause_research_pack.json").exists()
    assert (output_dir / "cost_intelligence_model.json").exists()
    assert (output_dir / "crosslink_architecture.json").exists()
    assert (output_dir / "coverage_gap_report.json").exists()
    assert (output_dir / "production_exports" / "site_map.json").exists()
    assert (output_dir / "production_exports" / "service_topic_keyword_map.json").exists()
    assert (output_dir / "production_exports" / "page_blueprints.json").exists()
