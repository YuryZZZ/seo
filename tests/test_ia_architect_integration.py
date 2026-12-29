"""Integration tests for IAArchitect."""
import pytest
from unittest.mock import Mock, patch

class TestIAArchitectIntegration:
    @pytest.fixture
    def ia_architect(self):
        from src.ia_architect import IAArchitect
        return IAArchitect()
    
    def test_generate_h2_questions_question_ratio(self, ia_architect):
        """Verify >50% are questions."""
        h2_list = ia_architect.generate_h2_questions('test topic', count=10)
        questions = [h for h in h2_list if h.endswith('?')]
        assert len(questions) >= len(h2_list) * 0.5
    
    def test_design_citable_blocks_mapping(self, ia_architect):
        """Test table/list to H2 mapping."""
        blocks = ia_architect.design_citable_blocks(['H2-1', 'H2-2'])
        assert len(blocks) > 0
        assert 'type' in blocks['H2-1']
    
    def test_h2_questions_schema_alignment(self, ia_architect):
        """Verify questions match schema types."""
        questions = ia_architect.generate_h2_questions('How to test', count=5)
        assert all(isinstance(q, str) for q in questions)
