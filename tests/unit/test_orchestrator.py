"""Test suite for SEOGEOOrchestrator."""

import pytest
from unittest.mock import Mock, patch, AsyncMock
from orchestrator import SEOGEOOrchestrator, AgentCoordinator
from row_payload import RowPayloadTemplate

class TestSEOGEOOrchestrator:
    """Test cases for SEOGEOOrchestrator."""
    
    def setup_method(self):
        """Set up test fixtures."""
        self.orchestrator = SEOGEOOrchestrator()
        
    def test_initialization(self):
        """Test orchestrator initialization."""
        assert hasattr(self.orchestrator, 'execute_phase')
        assert hasattr(self.orchestrator, 'agents')
        assert 'keyword_researcher' in self.orchestrator.agents
    
    @pytest.mark.asyncio
    async def test_phase_0_research(self):
        """Test phase 0: Initialization."""
        # Mock dependencies
        with patch.object(self.orchestrator, '_phase_0_initialization') as mock_phase:
            mock_phase.return_value = {"status": "ok"}
            result = await self.orchestrator.execute_phase(0, {})
            mock_phase.assert_called_once()
            assert result["status"] == "ok"
    
    @pytest.mark.asyncio
    async def test_async_execution(self):
        """Test async execution of phases."""
        with patch.object(self.orchestrator, '_phase_0_initialization') as mock_phase:
            mock_phase.return_value = {"success": True}
            result = await self.orchestrator.execute_phase(phase=0, task_data={})
            assert result is not None
            assert result["success"] is True

    @pytest.mark.asyncio
    async def test_invalid_phase_raises_value_error(self):
        """Test executing an out-of-range phase raises ValueError."""
        with pytest.raises(ValueError, match="Invalid phase"):
            await self.orchestrator.execute_phase(10, {})

    def test_resolve_focus_keyword(self):
        """Test focus keyword resolution across explicit and list inputs."""
        assert self.orchestrator._resolve_focus_keyword({"focus_keyword": "ga4 analytics"}) == "ga4 analytics"
        assert self.orchestrator._resolve_focus_keyword({"target_keywords": ["technical seo", "geo"]}) == "technical seo"
        assert self.orchestrator._resolve_focus_keyword({"target_keywords": "local seo"}) == "local seo"
        assert self.orchestrator._resolve_focus_keyword({}) == "seo"

    @pytest.mark.asyncio
    async def test_all_ten_phases_and_full_pipeline_wired(self):
        """Verify all 10 phases execute cleanly and wire real agent outputs."""
        orch = self.orchestrator
        orch.automation_registry = None  # Keep unit test focused on 10-phase orchestration

        # Mock external network calls in SERP, entity extractor, backlink, and competitor analyzers
        orch.agents["serp_analyzer"].analyze_serp = Mock(return_value={
            "organic_results": [
                {"title": "Competitor 1", "link": "https://competitor1.org/guide", "snippet": "SEO snippet 1"},
                {"title": "Competitor 2", "link": "https://competitor2.org/guide", "snippet": "SEO snippet 2"},
            ],
            "featured_snippets": {"type": "paragraph"},
            "paa_questions": [{"question": "What is technical SEO?", "snippet": "Technical SEO improves crawling."}],
            "related_searches": ["technical seo checklist"],
            "keyword_difficulty": 42,
            "content_gaps": ["Core Web Vitals"],
        })
        orch.agents["entity_extractor"].extract_entities = Mock(return_value=[
            {"text": "Technical SEO", "label": "CONCEPT", "start": 0, "end": 13},
        ])
        orch.agents["entity_extractor"].map_entities_to_wikidata = Mock(return_value={"Technical SEO": "Q180711"})
        orch.agents["entity_extractor"].build_entity_graph = Mock(return_value={"nodes": ["Technical SEO"], "edges": []})
        orch.agents["backlink_analyzer"].analyze_domain = Mock(return_value={
            "metrics": {"estimated_total_backlinks": 250, "estimated_referring_domains": 35, "source": "mock_api"},
            "recommendations": ["Publish original research"],
        })
        orch.agents["competitive_analyzer"].analyze_competitors = Mock(return_value={
            "summary": {"competitors_analyzed": 2},
            "gaps": {"content": {"high_value_topics": ["Schema automation"]}, "keywords": {}},
            "competitiveness": {"score": 70},
            "content_length": {"avg": 2400},
            "heading_structure": {"avg_h2": 8},
        })

        sample_paragraphs = [
            "Technical SEO audit guide covering crawlability, indexing, schema markup, and page speed across modern websites.",
            "In my experience, structured data and clean internal links drive sustainable organic rankings and clear entity signals.",
            "According to industry studies, fast loading pages and logical heading hierarchies improve engagement and conversions.",
            "Follow this step-by-step technical checklist to verify canonical URLs, sitemaps, robots directives, and core vitals.",
        ]
        long_content = "\n\n".join(sample_paragraphs * 6)  # >300 words with >=4 paragraphs

        initial_data = {
            "target_url": "https://example.com/technical-seo",
            "target_keywords": ["technical seo audit"],
            "geo_locations": ["London, UK"],
            "content": long_content,
            "author": {"name": "Alex Editor", "url": "https://example.com/authors/alex"},
            "canonical_url": "https://example.com/technical-seo",
        }

        summary = await orch.execute_full_pipeline(initial_data)

        assert summary["overall_status"] == "completed"
        assert summary["phases_executed"] == 10
        assert summary["failed_phases"] == []

        results = summary["results"]
        for idx in range(10):
            assert results[f"phase_{idx}"]["status"] == "completed"
            assert results[f"phase_{idx}"]["phase"] == idx

        # Verify key cross-phase wiring
        assert results["phase_1"]["seed_keyword"] == "technical seo audit"
        assert results["phase_2"]["competitors_identified"] == 2
        assert len(results["phase_3"]["h2_questions"]) > 0
        assert results["phase_4"]["bluf_paragraph"]
        assert results["phase_4"]["meta_description"]
        assert isinstance(results["phase_4"]["ai_tells_detected"], list)
        assert results["phase_5"]["local_schema_implemented"] is True
        assert "Article" in results["phase_6"]["schema_types_generated"]
        assert results["phase_7"]["backlinks_analyzed"] == 250
        assert results["phase_8"]["competitors_benchmarked"] == 2
        assert results["phase_9"]["tracking_implemented"] is True
        assert len(results["phase_9"]["ga4_events"]) > 0
        assert results["phase_9"]["gsc_mapping"]["status"] == "mapped"
        assert results["phase_9"]["validation_gates_run"] == 12
        assert results["phase_9"]["validation_gates_failed"] == 0

class TestAgentCoordinator:
    """Test cases for AgentCoordinator."""
    
    def setup_method(self):
        self.coordinator = AgentCoordinator()
    
    def test_retry_policy(self):
        """Test retry policy configuration."""
        assert hasattr(self.coordinator, 'max_retries')
        assert self.coordinator.max_retries == 3
        
    def test_run_with_retry(self):
        """Test run with retry."""
        func = Mock(return_value="success")
        result = self.coordinator.run_with_retry(func)
        assert result == "success"
        func.assert_called_once()
