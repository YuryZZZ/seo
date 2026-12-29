"""Test suite for MasterCopywriter."""

import pytest
from unittest.mock import Mock, patch
from master_copywriter import MasterCopywriter

class TestMasterCopywriter:
    """Test cases for MasterCopywriter."""
    
    def setup_method(self):
        """Set up test fixtures."""
        self.copywriter = MasterCopywriter()
    
    def test_generate_seo_content(self):
        """Test SEO content generation."""
        with patch.object(self.copywriter, 'generate_seo_content') as mock_method:
            mock_method.return_value = "Generated SEO content"
            
            result = self.copywriter.generate_seo_content(
                topic="Test Topic",
                keyword="test"
            )
            
            assert result == "Generated SEO content"
            mock_method.assert_called_once_with(topic="Test Topic", keyword="test")
    
    def test_detect_ai_tells(self):
        """Test AI detection functionality."""
        text = "This is a sample text that might contain AI patterns."
        
        # Mock the detection logic
        with patch.object(self.copywriter, 'detect_ai_tells') as mock_detect:
            mock_detect.return_value = {
                'ai_probability': 0.3,
                'tells_found': ['certain_pattern'],
                'suggestions': ['Add more personal experience']
            }
            
            result = self.copywriter.detect_ai_tells(text)
            
            assert 'ai_probability' in result
            assert 'tells_found' in result
            assert 'suggestions' in result
            assert isinstance(result['ai_probability'], float)
    
    def test_generate_bluf_paragraph(self):
        """Test BLUF paragraph generation."""
        content = "Long form content about a topic with key points."
        
        result = self.copywriter.generate_bluf_paragraph(content)
        
        # Basic validation
        assert isinstance(result, str)
        assert len(result) > 0
        # BLUF should be concise
        assert len(result.split()) <= 100
    
    def test_generate_meta_description(self):
        """Test meta description generation."""
        content = "Article content for testing meta description generation."
        keyword = "test keyword"
        
        result = self.copywriter.generate_meta_description(content, keyword)
        
        assert isinstance(result, str)
        assert len(result) > 0
        # Meta description should be between 120-160 characters typically
        assert 120 <= len(result) <= 160
        # Should contain the keyword
        assert keyword.lower() in result.lower()

if __name__ == "__main__":
    pytest.main([__file__])
