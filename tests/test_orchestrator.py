import sys
import pytest
from unittest.mock import Mock, patch, MagicMock

# Mock all the agent imports before importing the orchestrator
mock_agent_modules = [
    'src.agents.keyword_researcher',
    'src.agents.content_strategist', 
    'src.agents.ia_architect',
    'src.agents.schema_designer',
    'src.agents.media_studio',
    'src.agents.entities_kg',
    'src.agents.passage_optimizer',
    'src.agents.serp_analyzer',
    'src.agents.qa_generator',
    'src.agents.seo_editor'
]

for module in mock_agent_modules:
    sys.modules[module] = Mock()

# Now import the orchestrator
from src.orchestrator import SEOGEOOrchestrator
"""Tests for SEOGEOOrchestrator."""
import pytest
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from orchestrator import SEOGEOOrchestrator, AgentCoordinator
from row_payload import RowPayloadTemplate as RowPayloadTemp


class TestRowPayloadTemp:
    """Tests for RowPayloadTemp dataclass."""
    
    def test_create_empty_payload(self):
        """Test creating an empty payload."""
        payload = RowPayloadTemp()
        assert payload.post_id is None
        assert payload.post_title == ""
    
    def test_payload_with_data(self):
        """Test creating payload with data."""
        payload = RowPayloadTemp(
            post_id=123,
            post_title="Test Post",
            post_content="Some content here",
            focus_keyword="test keyword"
        )
        assert payload.post_id == 123
        assert payload.post_title == "Test Post"
        assert payload.focus_keyword == "test keyword"
    
    def test_to_dict(self):
        """Test converting payload to dictionary."""
        payload = RowPayloadTemp(
            post_id=456,
            post_title="Dict Test",
            meta_description="Meta desc"
        )
        result = payload.to_dict()
        assert isinstance(result, dict)
        assert result['post_id'] == 456
        assert result['post_title'] == "Dict Test"


class TestAgentCoordinator:
    """Tests for AgentCoordinator."""
    
    def test_coordinator_creation(self):
        """Test creating a coordinator."""
        coord = AgentCoordinator()
        assert coord is not None
        assert hasattr(coord, 'run_with_retry')
    
    def test_run_with_retry_success(self):
        """Test successful run with retry."""
        coord = AgentCoordinator()
        
        def success_func():
            return {"status": "success", "data": "test"}
        
        result = coord.run_with_retry(success_func, max_retries=3)
        assert result['status'] == "success"


class TestSEOGEOOrchestrator:
    """Tests for SEOGEOOrchestrator."""
    
    def test_orchestrator_creation(self):
        """Test creating an orchestrator."""
        orch = SEOGEOOrchestrator()
        assert orch is not None
    
    def test_execute_phase_exists(self):
        """Test that execute_phase is defined."""
        orch = SEOGEOOrchestrator()
        assert hasattr(orch, 'execute_phase')


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
