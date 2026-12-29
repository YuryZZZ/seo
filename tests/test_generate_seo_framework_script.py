"""Tests for generic SEO framework script."""

from pathlib import Path

from scripts.generate_seo_framework import generate_framework_artifacts


def test_generate_seo_framework_artifacts(tmp_path: Path):
    json_path = tmp_path / "seo_framework.json"
    md_path = tmp_path / "SEO_SITE_STRUCTURE.md"
    package = generate_framework_artifacts(
        seed_topic="enterprise seo strategy",
        base_url="https://example.com",
        json_path=json_path,
        md_path=md_path,
        enable_live=False,
        target_keyword_count=220,
        target_topic_count=18,
    )

    assert package["framework_type"] == "generic_seo_templates_and_apps"
    assert json_path.exists()
    assert md_path.exists()
    assert "enterprise seo strategy" in md_path.read_text(encoding="utf-8").lower()
