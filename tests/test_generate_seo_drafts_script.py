"""Tests for SEO draft generator script."""

from pathlib import Path

from scripts.generate_seo_framework import generate_framework_artifacts
from scripts.generate_seo_drafts import generate_content_drafts


def test_generate_seo_drafts_from_package(tmp_path: Path):
    json_path = tmp_path / "seo_framework.json"
    md_path = tmp_path / "SEO_SITE_STRUCTURE.md"
    package = generate_framework_artifacts(
        seed_topic="local seo growth",
        base_url="https://example.com",
        json_path=json_path,
        md_path=md_path,
        enable_live=False,
        target_keyword_count=210,
        target_topic_count=16,
    )

    output_root = tmp_path / "seo_site"
    manifest = generate_content_drafts(package=package, output_root=output_root)

    assert manifest["draft_count"] > 0
    assert manifest["flow_count"] > 0
    assert (output_root / "_manifest.json").exists()
