"""Tests for rollout plan builder."""

import csv
from pathlib import Path

import pytest

from scripts.build_costs_contracts_implementation_exports import build_implementation_exports
from scripts.build_costs_contracts_rollout_plan import build_rollout_plan
from scripts.build_full_scale_cost_contracts import build_full_scale_artifacts
from scripts.generate_costs_contracts_framework import generate_framework_artifacts


def test_build_rollout_plan_writes_artifacts():
    repo_root = Path(__file__).resolve().parents[1]
    temp_dir = repo_root / "output" / "test_artifacts" / "rollout_plan"
    temp_dir.mkdir(parents=True, exist_ok=True)

    framework_json = temp_dir / "framework.json"
    framework_md = temp_dir / "framework.md"
    full_scale_dir = temp_dir / "full_scale"
    impl_dir = full_scale_dir / "implementation_exports"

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
    build_implementation_exports(
        framework_json=framework_json,
        full_scale_dir=full_scale_dir,
        output_dir=impl_dir,
        keyword_batch_size=200,
    )

    plan = build_rollout_plan(
        framework_json=framework_json,
        full_scale_dir=full_scale_dir,
        implementation_exports_dir=impl_dir,
        sprint_size=25,
    )

    assert plan["counts"]["total_pages"] > 0
    assert plan["counts"]["wave_1_pages"] > 0
    assert (impl_dir / "rollout_plan.json").exists()
    assert (impl_dir / "rollout_sprint_backlog.csv").exists()
    assert (impl_dir / "service_release_waves.csv").exists()
    assert (impl_dir / "weekly_content_calendar.csv").exists()

    with (impl_dir / "weekly_content_calendar.csv").open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert sum(int(row["planned_pages"]) for row in rows) == plan["counts"]["total_pages"]


def test_build_rollout_plan_missing_queue_raises(tmp_path: Path):
    framework_json = tmp_path / "framework.json"
    framework_json.write_text('{"keyword_universe": []}', encoding="utf-8")

    full_scale_dir = tmp_path / "full_scale"
    full_scale_dir.mkdir(parents=True)
    (full_scale_dir / "summary.json").write_text('{"counts": {}}', encoding="utf-8")
    (full_scale_dir / "service_structure_map.json").write_text('{"services": []}', encoding="utf-8")

    impl_dir = full_scale_dir / "implementation_exports"
    impl_dir.mkdir(parents=True)

    with pytest.raises(ValueError, match="Missing required JSONL artifact"):
        build_rollout_plan(
            framework_json=framework_json,
            full_scale_dir=full_scale_dir,
            implementation_exports_dir=impl_dir,
        )


def test_build_rollout_plan_invalid_jsonl_raises(tmp_path: Path):
    framework_json = tmp_path / "framework.json"
    framework_json.write_text('{"keyword_universe": []}', encoding="utf-8")

    full_scale_dir = tmp_path / "full_scale"
    full_scale_dir.mkdir(parents=True)
    (full_scale_dir / "summary.json").write_text('{"counts": {}}', encoding="utf-8")
    (full_scale_dir / "service_structure_map.json").write_text('{"services": []}', encoding="utf-8")

    impl_dir = full_scale_dir / "implementation_exports"
    impl_dir.mkdir(parents=True)
    (impl_dir / "page_generation_queue.jsonl").write_text("{invalid\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Invalid JSONL"):
        build_rollout_plan(
            framework_json=framework_json,
            full_scale_dir=full_scale_dir,
            implementation_exports_dir=impl_dir,
        )
