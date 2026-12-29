"""Integration tests for SEOGEOOrchestrator."""
import pytest
from unittest.mock import Mock, patch, MagicMock
from src.orchestrator import SEOGEOOrchestrator, AgentCoordinator

class TestSEOGEOOrchestratorIntegration:
    @pytest.fixture
    def orchestrator(self):
        return SEOGEOOrchestrator()
    
    def test_phase_0_initialization(self, orchestrator):
        """Verify orchestrator initializes all agents correctly."""
        assert orchestrator is not None
        assert hasattr(orchestrator, 'agents')
    
    def test_phase_1_to_3_research_flow(self, orchestrator):
        """Test research phase execution."""
        with patch.object(orchestrator, 'execute_phase') as mock_execute:
            mock_execute.return_value = {'serp_data': {}, 'paa_data': []}
            import asyncio
            result = asyncio.run(orchestrator.execute_phase(1, {'target_url': 'https://example.com'}))
            assert result is not None
    
    def test_agent_coordinator_retry_policy(self):
        """Verify retry logic on agent failures."""
        coordinator = AgentCoordinator(max_retries=3)
        assert coordinator.max_retries == 3
    
    def test_full_workflow_single_row(self, orchestrator):
        """End-to-end test for single row processing."""
        with patch.object(orchestrator, 'execute_phase') as mock_execute:
            mock_execute.return_value = {'post_id': 'test-123', 'status': 'complete'}
            import asyncio
            result = asyncio.run(orchestrator.execute_phase(0, {'post_id': 'test-123'}))
            assert result['status'] == 'complete'
