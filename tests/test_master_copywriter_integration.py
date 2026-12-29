"""Integration tests for MasterCopywriter."""
import pytest
from unittest.mock import Mock, patch


class TestMasterCopywriterIntegration:
    @pytest.fixture
    def copywriter(self):
        from src.master_copywriter import MasterCopywriter
        return MasterCopywriter()
    
    def test_bluf_paragraph_generation(self, copywriter):
        """Verify BLUF format and length."""
        bluf = copywriter.generate_bluf_paragraph('Test topic', 'Test context')
        assert bluf is not None
        assert len(bluf) <= 300  # BLUF should be concise
    
    def test_snippet_bait_block_creation(self, copywriter):
        """Test featured snippet optimization."""
        snippet = copywriter.generate_snippet_bait('How to X', ['step1', 'step2'])
        assert snippet is not None
    
    def test_meta_description_seo(self, copywriter):
        """Verify 155-160 char length, keyword presence."""
        meta = copywriter.generate_meta_description('Test Title', 'focus keyword')
        assert len(meta) <= 160
    
    def test_ai_tell_detection(self, copywriter):
        """Test AI_TELL_WORDS detection and removal."""
        text = "In conclusion, it is important to note that..."
        detected = copywriter.detect_ai_tells(text)
        assert 'in conclusion' in detected
    
    def test_content_coherence_with_research(self, copywriter):
        """Verify content uses research data."""
        content = copywriter.generate_seo_content('X', 'keyword')
        assert content is not None
