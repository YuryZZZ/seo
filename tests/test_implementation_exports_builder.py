"""Tests for implementation-ready exports builder."""

from pathlib import Path

import pytest

from scripts.build_costs_contracts_implementation_exports import build_implementation_exports
from scripts.build_full_scale_cost_contracts import build_full_scale_artifacts
from scripts.generate_costs_contracts_framework import generate_framework_artifacts


def test_build_implementation_exports_writes_artifacts():
    repo_root = Path(__file__).resolve().parents[1]
    temp_dir = repo_root / "output" / "test_artifacts" / "implementation_exports"
    temp_dir.mkdir(parents=True, exist_ok=True)

    framework_json = temp_dir / "framework_small.json"
    framework_md = temp_dir / "framework_small.md"
    full_scale_dir = temp_dir / "full_scale"
    exports_dir = temp_dir / "impl_exports"

    generate_framework_artifacts(
        base_url="https://example.com",
        json_path=framework_json,
        md_path=framework_md,
        enable_live=False,
        max_spokes_per_cluster=4,
        max_repository_terms=400,
        target_keyword_count=600,
        target_topic_count=80,
    )

    build_full_scale_artifacts(
        package_json=framework_json,
        output_dir=full_scale_dir,
        base_url="https://example.com",
        enable_live=False,
        max_spokes_per_cluster=4,
        max_repository_terms=400,
        target_keyword_count=600,
        target_topic_count=80,
    )

    summary = build_implementation_exports(
        framework_json=framework_json,
        full_scale_dir=full_scale_dir,
        output_dir=exports_dir,
        keyword_batch_size=200,
    )

    assert summary["counts"]["keywords"] >= 600
    assert summary["counts"]["topics"] >= 80
    assert summary["counts"]["services"] >= 6

    assert (exports_dir / "implementation_exports_summary.json").exists()
    assert (exports_dir / "service_page_matrix.csv").exists()
    assert (exports_dir / "topic_subtopic_map.csv").exists()
    assert (exports_dir / "keyword_universe.csv").exists()
    assert (exports_dir / "keyword_batches_index.json").exists()
    assert (exports_dir / "page_generation_queue.jsonl").exists()
    assert (exports_dir / "internal_link_matrix.csv").exists()
    assert (exports_dir / "service_topic_subtopic_keyword_rollup.json").exists()


def test_build_implementation_exports_missing_required_artifact_raises(tmp_path: Path):
    framework_json = tmp_path / "framework.json"
    framework_json.write_text('{"keyword_universe": []}', encoding="utf-8")

    full_scale_dir = tmp_path / "full_scale"
    full_scale_dir.mkdir(parents=True)

    with pytest.raises(ValueError, match="Missing required JSON artifact"):
        build_implementation_exports(
            framework_json=framework_json,
            full_scale_dir=full_scale_dir,
            output_dir=tmp_path / "exports",
        )


def test_build_implementation_exports_invalid_json_raises(tmp_path: Path):
    framework_json = tmp_path / "framework.json"
    framework_json.write_text('{"keyword_universe": []}', encoding="utf-8")

    full_scale_dir = tmp_path / "full_scale"
    production_exports = full_scale_dir / "production_exports"
    production_exports.mkdir(parents=True)

    (full_scale_dir / "service_structure_map.json").write_text("{}", encoding="utf-8")
    (full_scale_dir / "crosslink_architecture.json").write_text("{invalid", encoding="utf-8")
    (production_exports / "page_blueprints.json").write_text('{"pages": []}', encoding="utf-8")
    (full_scale_dir / "summary.json").write_text('{"counts": {}}', encoding="utf-8")

    with pytest.raises(ValueError, match="Invalid JSON"):
        build_implementation_exports(
            framework_json=framework_json,
            full_scale_dir=full_scale_dir,
            output_dir=tmp_path / "exports",
        )
