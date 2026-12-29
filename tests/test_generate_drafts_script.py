"""Tests for costs/contracts draft generation script."""

import json
from pathlib import Path

from scripts.generate_costs_contracts_drafts import generate_drafts_from_package_file


def test_generate_drafts_from_package_file_writes_manifest_and_pages():
    root = Path(__file__).resolve().parents[1]
    temp_dir = root / "output" / "test_artifacts"
    temp_dir.mkdir(parents=True, exist_ok=True)
    package_json = temp_dir / "framework_for_drafts.json"
    output_root = temp_dir / "site_drafts"

    manifest = generate_drafts_from_package_file(
        package_json=package_json,
        output_root=output_root,
        base_url="https://example.com",
        enable_live=False,
    )

    assert manifest["draft_count"] > 0
    manifest_path = output_root / "_manifest.json"
    assert manifest_path.exists()
    loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert loaded["draft_count"] == manifest["draft_count"]
    assert len(loaded["files"]) == loaded["draft_count"]

    first_page = Path(loaded["files"][0])
    assert first_page.exists()
    content = first_page.read_text(encoding="utf-8")
    assert "## Pricing Breakdown" in content
    assert "## Contract Risk Notes" in content
    assert "## Internal Linking Plan" in content
