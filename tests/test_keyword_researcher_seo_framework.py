"""Tests for generic SEO template/app framework generation."""

from src.keyword_researcher import KeywordResearcher


def test_build_seo_template_framework_core_shape():
    researcher = KeywordResearcher()
    package = researcher.build_seo_template_framework(
        seed_topic="enterprise seo strategy",
        base_url="https://example.com",
        target_keyword_count=240,
        target_topic_count=24,
    )

    assert package["framework_type"] == "generic_seo_templates_and_apps"
    assert package["topic"] == "enterprise seo strategy"
    assert package["site_structure"]["pillar"]["slug"].startswith("/resources/enterprise-seo-strategy/")
    assert len(package["site_structure"]["spokes"]) >= 8
    assert len(package["template_library"]) >= 3
    assert len(package["app_flows"]) >= 3


def test_build_seo_template_framework_includes_app_map_and_tree():
    researcher = KeywordResearcher()
    package = researcher.build_seo_template_framework(
        seed_topic="local seo growth",
        base_url="https://example.com",
        target_keyword_count=220,
        target_topic_count=18,
    )

    dossier = package["research_dossier"]
    app_map = dossier["app_page_topic_keyword_map"]
    tree = dossier["website_structure_tree"]

    assert app_map
    assert tree["page_inventory"]["pillar_pages"] == 1
    assert tree["page_inventory"]["service_pages"] >= 1
    assert tree["levels"]["level_1"][0].startswith("/resources/local-seo-growth/")
