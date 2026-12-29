"""Tests for orchestrator keyword-research phase integration."""

import asyncio

from src.orchestrator import SEOGEOOrchestrator


def test_phase_1_keyword_research_basic():
    orchestrator = SEOGEOOrchestrator()
    result = asyncio.run(
        orchestrator.execute_phase(
            1,
            {
                "target_keywords": ["enterprise seo strategy"],
                "target_url": "https://example.com",
            },
        )
    )

    assert result["status"] == "completed"
    assert result["phase"] == 1
    assert result["keywords_found"] > 0
    assert "keyword_report" in result
    assert result["seo_template_framework"] is not None
    assert result["seo_template_framework"]["framework_type"] == "generic_seo_templates_and_apps"
    assert result["cost_contracts_framework"] is None


def test_phase_1_includes_cost_contracts_framework_when_relevant():
    orchestrator = SEOGEOOrchestrator()
    result = asyncio.run(
        orchestrator.execute_phase(
            1,
            {
                "target_keywords": ["contract lifecycle cost optimization"],
                "target_url": "https://example.com",
            },
        )
    )

    assert result["status"] == "completed"
    assert result["seo_template_framework"] is not None
    assert result["seo_template_framework"]["topic"] == "contract lifecycle cost optimization"
    assert result["cost_contracts_framework"] is not None
    framework = result["cost_contracts_framework"]
    assert framework["topic"] == "costs and contracts"
    assert len(framework["site_structure"]["spokes"]) >= 8


def test_orchestrator_direct_framework_generation():
    orchestrator = SEOGEOOrchestrator()
    framework = orchestrator.generate_costs_contracts_framework("https://example.com")

    assert framework["topic"] == "costs and contracts"
    assert len(framework["coverage_matrix"]) >= 1
    assert "costs_contracts_framework" in orchestrator.results


def test_orchestrator_direct_seo_template_generation():
    orchestrator = SEOGEOOrchestrator()
    framework = orchestrator.generate_seo_template_framework(
        "https://example.com",
        "enterprise seo strategy",
    )

    assert framework["framework_type"] == "generic_seo_templates_and_apps"
    assert framework["topic"] == "enterprise seo strategy"
    assert framework["site_structure"]["pillar"]["slug"].startswith("/resources/enterprise-seo-strategy/")
    assert "seo_template_framework" in orchestrator.results
