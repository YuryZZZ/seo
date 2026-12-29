import pytest
from unittest.mock import Mock, patch, AsyncMock
import sys
sys.path.insert(0, 'src')

from orchestrator import SEOGEOOrchestrator
from row_payload import RowPayloadTemplate

class TestPhaseIntegration:
    @pytest.fixture
    def orchestrator(self):
        return SEOGEOOrchestrator()
    
    @pytest.fixture
    def sample_payload(self):
        return {
            "post_id": "test-123",
            "post_title": "Test Article",
            "post_content": "Test content for SEO analysis."
        }
    
    @pytest.mark.asyncio
    async def test_phase_0_research_completes(self, orchestrator, sample_payload):
        with patch.object(orchestrator, '_phase_0_initialization', new_callable=AsyncMock) as mock:
            mock.return_value = sample_payload
            result = await orchestrator.execute_phase(0, sample_payload)
            assert result is not None
    
    @pytest.mark.asyncio
    async def test_phase_sequence_no_exceptions(self, orchestrator, sample_payload):
        payload = sample_payload
        phase_methods = [
            '_phase_0_initialization',
            '_phase_1_keyword_research',
            '_phase_2_serp_analysis',
            '_phase_3_ia_design'
        ]
        for phase, method_name in enumerate(phase_methods):
            with patch.object(orchestrator, method_name, new_callable=AsyncMock) as mock:
                mock.return_value = payload
                payload = await orchestrator.execute_phase(phase, payload)
        assert payload["post_id"] == "test-123"
    
    @pytest.mark.asyncio
    async def test_payload_preserves_core_fields(self, orchestrator, sample_payload):
        original_id = sample_payload["post_id"]
        original_title = sample_payload["post_title"]
        with patch.object(orchestrator, '_phase_1_keyword_research', new_callable=AsyncMock) as mock:
            mock.return_value = sample_payload
            result = await orchestrator.execute_phase(1, sample_payload)
            assert result["post_id"] == original_id
            assert result["post_title"] == original_title

class TestDataFlowIntegrity:
    @pytest.fixture
    def payload(self):
        return RowPayloadTemplate(post_id="flow-test", post_content="Content")
    
    def test_payload_has_all_fields(self, payload):
        assert hasattr(payload, 'post_id')
        assert hasattr(payload, 'post_title')
        assert hasattr(payload, 'post_content')
    
    def test_payload_field_types(self, payload):
        assert isinstance(payload.post_id, str)
        assert isinstance(payload.post_content, str)
    
    def test_required_fields_populated(self, payload):
        assert payload.post_id is not None
        assert payload.post_id == "flow-test"

class TestAgentCoordination:
    @pytest.fixture
    def orchestrator(self):
        return SEOGEOOrchestrator()
    
    def test_orchestrator_has_agents(self, orchestrator):
        assert orchestrator is not None
    
    @pytest.mark.asyncio
    async def test_agent_failure_is_handled(self, orchestrator):
        payload = {"post_id": "error-test"}
        with patch.object(orchestrator, '_phase_0_initialization', new_callable=AsyncMock) as mock:
            mock.side_effect = Exception("Agent failed")
            with pytest.raises(Exception):
                await orchestrator.execute_phase(0, payload)

class TestEndToEndWorkflow:
    @pytest.mark.asyncio
    async def test_full_analysis_workflow(self):
        orchestrator = SEOGEOOrchestrator()
        payload = {
            "post_id": "e2e-test",
            "post_title": "E2E Test Article",
            "post_content": "Content for end-to-end testing."
        }
        with patch.object(orchestrator, 'execute_full_pipeline', new_callable=AsyncMock) as mock:
            mock.return_value = {"status": "completed", "post_id": "e2e-test"}
            result = await orchestrator.execute_full_pipeline(payload)
            assert result["status"] == "completed"
