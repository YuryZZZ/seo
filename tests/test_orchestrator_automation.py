"""
Unit and Integration Tests for SEOGEOOrchestrator Automation Registry Integration (TASK-066).
Verifies mapping, context building, phase execution enrichment, and all-field automation.
"""

import pytest
import asyncio
from unittest.mock import MagicMock, patch

from src.orchestrator import SEOGEOOrchestrator, SEOGEOTask
from src.automation.master_registry import MasterAutomationRegistry, get_master_registry


class TestOrchestratorRegistryInitialization:
    """Test initialization and configuration of automation registry in SEOGEOOrchestrator."""

    def test_orchestrator_has_master_registry(self):
        orchestrator = SEOGEOOrchestrator()
        assert orchestrator.automation_registry is not None
        assert isinstance(orchestrator.automation_registry, MasterAutomationRegistry)

    def test_phase_field_map_coverage(self):
        orchestrator = SEOGEOOrchestrator()
        mapping = orchestrator.PHASE_FIELD_MAP

        # All 10 phases (0-9) must be defined
        for phase in range(10):
            assert phase in mapping, f"Phase {phase} missing from PHASE_FIELD_MAP"
            assert len(mapping[phase]) > 0, f"Phase {phase} mapped list is empty"

        # Check key numbered field assignments
        assert "001" in mapping[0]
        assert "010" in mapping[0]
        assert "011" in mapping[1]
        assert "020" in mapping[1]
        assert "021" in mapping[2]
        assert "031" in mapping[3]
        assert "041" in mapping[4]
        assert "051" in mapping[5]
        assert "161" in mapping[6]
        assert "131" in mapping[7]
        assert "076" in mapping[8]
        assert "096" in mapping[9]
        assert "200" in mapping[9]

        # Check section automator assignments
        assert "A7" in mapping[0]
        assert "C13" in mapping[1]
        assert "A16" in mapping[4]
        assert "E12" in mapping[5]
        assert "J1" in mapping[6]
        assert "L1" in mapping[7]
        assert "M1" in mapping[8]
        assert "N1" in mapping[9]

    def test_phase_field_map_full_200_coverage_and_disjoint(self):
        """Verify all 200 numbered fields are mapped with zero omissions and zero overlaps."""
        orchestrator = SEOGEOOrchestrator()
        mapping = orchestrator.PHASE_FIELD_MAP

        numbered_fields_by_phase = {}
        all_numbered_fields = []
        all_section_fields = []

        for phase, field_list in mapping.items():
            phase_numbered = [f for f in field_list if f.isdigit()]
            phase_sections = [f for f in field_list if not f.isdigit()]
            numbered_fields_by_phase[phase] = phase_numbered
            all_numbered_fields.extend(phase_numbered)
            all_section_fields.extend(phase_sections)

        # 1. Exactly 200 numbered fields
        assert len(all_numbered_fields) == 200
        # 2. Exactly the set "001" through "200"
        expected_fields = {f"{i:03d}" for i in range(1, 201)}
        assert set(all_numbered_fields) == expected_fields
        # 3. Disjoint partitions across phases (no duplicate numbered fields)
        assert len(set(all_numbered_fields)) == len(all_numbered_fields)
        # 4. Total automator mappings (200 numbered + 22 section automators = 222)
        assert len(all_section_fields) == 22
        total_mapped = sum(len(fids) for fids in mapping.values())
        assert total_mapped == 222



class TestOrchestratorAutomationContext:
    """Test context builder logic in SEOGEOOrchestrator."""

    def test_build_context_with_task_data(self):
        orchestrator = SEOGEOOrchestrator()
        task_data = {
            "target_url": "https://example.com/test-page",
            "target_keywords": ["seo automation", "geo optimization"],
            "geo_locations": ["Austin, TX"],
        }
        ctx = orchestrator.build_automation_context(task_data=task_data)

        assert ctx["url"] == "https://example.com/test-page"
        assert ctx["target_url"] == "https://example.com/test-page"
        assert ctx["focus_keyword"] == "seo automation"
        assert ctx["keyword"] == "seo automation"
        assert ctx["keywords"] == ["seo automation", "geo optimization"]
        assert ctx["city"] == "Austin, TX"
        assert ctx["country"] == "US"

    def test_build_context_with_word_count_derivation(self):
        orchestrator = SEOGEOOrchestrator()
        task_data = {
            "content": "This is a five word test sentence with extra words for testing.",
        }
        ctx = orchestrator.build_automation_context(task_data=task_data)
        assert ctx["word_count"] == 12

    def test_build_context_with_historical_results(self):
        orchestrator = SEOGEOOrchestrator()
        orchestrator.results["phase_0"] = {
            "status": "completed",
            "data": {
                "slug": "best-seo-tips",
                "title": "Best SEO Tips for 2026",
            },
        }
        task_data = {"meta_description": "Comprehensive guide to 2026 SEO tactics."}
        ctx = orchestrator.build_automation_context(task_data=task_data)

        assert ctx["slug"] == "best-seo-tips"
        assert ctx["title"] == "Best SEO Tips for 2026"
        assert ctx["meta_description"] == "Comprehensive guide to 2026 SEO tactics."


class TestOrchestratorPhaseAutomation:
    """Test per-phase field automation execution."""

    def test_automate_phase_0_fields(self):
        orchestrator = SEOGEOOrchestrator()
        context = {
            "target_url": "https://example.com/guide",
            "url": "https://example.com/guide",
            "slug": "guide",
            "title": "A Valid SEO Guide Title",
            "meta_description": "A well crafted meta description that easily satisfies the standard length requirements.",
            "canonical": "https://example.com/guide",
            "status_code": 200,
        }
        result = orchestrator.automate_phase_fields(0, context=context)

        assert result["phase"] == 0
        assert result["status"] == "completed"
        assert result["field_count"] >= 10
        assert result["executed_count"] >= 10
        assert "001" in result["fields"]
        assert "002" in result["fields"]
        assert "003" in result["fields"]
        assert result["valid_count"] > 0
        assert 0.0 <= result["average_score"] <= 1.0

    def test_automate_phase_1_fields(self):
        orchestrator = SEOGEOOrchestrator()
        context = {
            "focus_keyword": "enterprise seo software",
            "keyword": "enterprise seo software",
            "search_volume": 12000,
            "cpc": 4.50,
            "intent": "commercial",
            "difficulty": 65,
        }
        result = orchestrator.automate_phase_fields(1, context=context)

        assert result["phase"] == 1
        assert result["status"] == "completed"
        assert "011" in result["fields"]
        assert "012" in result["fields"]

    def test_automate_all_ten_phases_individually(self):
        """Verify automate_phase_fields runs cleanly for every phase 0 through 9."""
        orchestrator = SEOGEOOrchestrator()
        test_context = {
            "target_url": "https://example.com/best-guide",
            "url": "https://example.com/best-guide",
            "keyword": "seo audit",
            "focus_keyword": "seo audit",
            "city": "Austin",
            "country": "US",
            "title": "Best SEO Audit Guide 2026",
            "meta_description": "Comprehensive walkthrough for auditing your web property for SEO and GEO visibility.",
            "word_count": 2500,
            "security_txt": True,
            "ssl_certificate": True,
        }
        for phase in range(10):
            res = orchestrator.automate_phase_fields(phase, context=test_context)
            assert res["phase"] == phase
            assert res["status"] == "completed"
            assert res["field_count"] > 0
            assert res["executed_count"] == res["field_count"]
            assert res["valid_count"] > 0
            assert 0.0 <= res["average_score"] <= 1.0

    def test_automate_phase_when_registry_is_none(self):
        orchestrator = SEOGEOOrchestrator()
        orchestrator.automation_registry = None

        result = orchestrator.automate_phase_fields(0, context={})
        assert result["status"] == "skipped"
        assert result["reason"] == "automation_registry_not_available"
        assert result["field_count"] == 0
        assert result["fields"] == {}


class TestOrchestratorAllFieldsAutomation:
    """Test whole-framework field automation execution."""

    def test_automate_all_fields_execution(self):
        orchestrator = SEOGEOOrchestrator()
        context = {
            "target_url": "https://example.com/test",
            "url": "https://example.com/test",
            "title": "Comprehensive SEO and GEO Strategy Guide",
            "meta_description": "Learn everything about high performance local SEO and GEO ranking in 2026.",
            "keyword": "geo optimization",
            "city": "Dallas",
            "state": "TX",
            "word_count": 2500,
            "h1": "Comprehensive SEO and GEO Strategy Guide",
        }
        summary = orchestrator.automate_all_fields(context=context)

        assert summary["status"] == "completed"
        assert summary["executed_count"] >= 200
        assert summary["total_registered"] >= 200
        assert summary["coverage_percentage"] >= 100.0
        assert summary["valid_count"] > 0
        assert 0.0 <= summary["pass_rate"] <= 1.0
        assert "001" in summary["fields"]
        assert "050" in summary["fields"]
        assert "100" in summary["fields"]
        assert "200" in summary["fields"]

    def test_automate_all_fields_when_registry_is_none(self):
        orchestrator = SEOGEOOrchestrator()
        orchestrator.automation_registry = None

        summary = orchestrator.automate_all_fields()
        assert summary["status"] == "skipped"
        assert summary["reason"] == "automation_registry_not_available"


@pytest.mark.asyncio
class TestOrchestratorPhaseEnrichmentAsync:
    """Test async execute_phase integration with field automations."""

    async def test_execute_phase_0_enriches_with_field_automations(self):
        orchestrator = SEOGEOOrchestrator()
        task_data = {
            "target_url": "https://example.com/services/seo",
            "target_keywords": ["austin seo company"],
            "geo_locations": ["Austin, TX"],
        }
        res = await orchestrator.execute_phase(0, task_data)

        assert res["status"] == "completed"
        assert "field_automations" in res
        field_auto = res["field_automations"]
        assert field_auto["phase"] == 0
        assert field_auto["status"] == "completed"
        assert "001" in field_auto["fields"]
        assert "phase_0_fields" in orchestrator.results

    async def test_execute_phase_shields_against_field_automation_error(self):
        orchestrator = SEOGEOOrchestrator()
        # Mock automate_phase_fields to raise an unexpected Exception
        orchestrator.automate_phase_fields = MagicMock(side_effect=RuntimeError("Field simulation failure"))

        task_data = {"target_url": "https://example.com/test"}
        res = await orchestrator.execute_phase(0, task_data)

        # Core phase execution must not fail
        assert res["status"] == "completed"
        assert res["field_automations"]["status"] == "error"
        assert "Field simulation failure" in res["field_automations"]["error"]


@pytest.mark.asyncio
class TestOrchestratorFullPipelineAsync:
    """Test async execute_full_pipeline with end-to-end automation."""

    async def test_execute_full_pipeline_includes_automation_summary(self):
        orchestrator = SEOGEOOrchestrator()
        initial_data = {
            "target_url": "https://example.com/local-seo",
            "target_keywords": ["local seo marketing"],
            "geo_locations": ["Seattle, WA"],
        }

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "<html><h1>SEO Guide</h1><h2>Section</h2><p>This is test content.</p></html>"
        mock_resp.json.return_value = {"organic_results": [], "data": []}

        # Mock heavy external components: entity_extractor (avoids spaCy/CUDA probe) and serp_analyzer
        if "entity_extractor" in orchestrator.agents and orchestrator.agents["entity_extractor"]:
            orchestrator.agents["entity_extractor"].extract_entities = MagicMock(
                return_value=[{"text": "SEO", "label": "CONCEPT", "start": 0, "end": 3}]
            )
            orchestrator.agents["entity_extractor"].map_entities_to_wikidata = MagicMock(return_value={})
            orchestrator.agents["entity_extractor"].build_entity_graph = MagicMock(return_value={})

        if "serp_analyzer" in orchestrator.agents and orchestrator.agents["serp_analyzer"]:
            orchestrator.agents["serp_analyzer"].analyze_serp = MagicMock(
                return_value={"organic_results": [{"title": "Competitor", "snippet": "Best SEO tips"}]}
            )

        with patch("requests.get", return_value=mock_resp), patch("requests.post", return_value=mock_resp):
            pipeline_res = await orchestrator.execute_full_pipeline(initial_data)

        assert pipeline_res["overall_status"] == "completed"
        assert pipeline_res["phases_executed"] == 10
        assert "automation_summary" in pipeline_res
        assert pipeline_res["automation_summary"]["status"] == "completed"
        assert pipeline_res["automation_summary"]["executed_count"] >= 200
        assert "automation_stats" in pipeline_res
        assert pipeline_res["automation_stats"]["registered_automators"] >= 200
