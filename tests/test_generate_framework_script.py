"""Tests for costs/contracts framework generation script helpers."""

from pathlib import Path

from scripts.generate_costs_contracts_framework import generate_framework_artifacts


def test_generate_framework_artifacts_writes_files():
    root = Path(__file__).resolve().parents[1]
    temp_dir = root / "output" / "test_artifacts"
    temp_dir.mkdir(parents=True, exist_ok=True)
    json_path = temp_dir / "framework.json"
    md_path = temp_dir / "framework.md"

    package = generate_framework_artifacts(
        base_url="https://example.com",
        json_path=json_path,
        md_path=md_path,
        enable_live=False,
    )

    assert json_path.exists()
    assert md_path.exists()
    assert package["topic"] == "costs and contracts"
    assert "coverage_matrix" in package
    assert "research_dossier" in package
    assert "repository_scan_inventory" in package
    assert package["research_dossier"]["topics"]
    assert package["research_dossier"]["site_structure_summary"]["topic_count"] >= 12
    assert package["research_dossier"]["service_page_topic_keyword_map"]

    markdown = md_path.read_text(encoding="utf-8")
    assert "## Topic and Subtopic Map" in markdown
    assert "Repository scan:" in markdown
    assert "## Service to Page-Topic-Keyword Map" in markdown
