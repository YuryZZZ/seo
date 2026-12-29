"""Test suite for RowPayloadTemplate."""

import pytest
from dataclasses import asdict
from row_payload import RowPayloadTemplate

class TestRowPayloadTemplate:
    """Test cases for RowPayloadTemplate dataclass."""
    
    def test_dataclass_creation(self):
        """Test creating RowPayloadTemplate instance."""
        payload = RowPayloadTemplate(
            post_id=1,
            post_title="Test Post",
            post_content="Test content",
            seo_title="SEO Test Title",
            meta_description="Test meta description",
            focus_keyword="test keyword"
        )
        
        assert payload.post_id == 1
        assert payload.post_title == "Test Post"
        assert payload.seo_title == "SEO Test Title"
    
    def test_default_values(self):
        """Test default values in RowPayloadTemplate."""
        payload = RowPayloadTemplate()
        
        # Some fields should have None as default
        assert payload.post_id is None
        assert payload.seo_title is None
        
        # Some fields should have empty string default
        assert payload.post_title == ""
        assert payload.post_content == ""
        
        # Some fields should have None default instead of empty string
        assert payload.meta_description is None
        assert payload.focus_keyword is None
    
    def test_to_dict(self):
        """Test conversion to dictionary."""
        payload = RowPayloadTemplate(
            post_id=1,
            post_title="Test"
        )
        
        payload_dict = asdict(payload)
        
        assert isinstance(payload_dict, dict)
        assert payload_dict['post_id'] == 1
        assert payload_dict['post_title'] == "Test"
    
    def test_validation(self):
        """Test validation methods."""
        payload = RowPayloadTemplate(
            post_title="Valid Title",
            url_slug="valid-slug"
        )
        
        # Test basic validation
        from src.row_payload import PayloadValidator
        validator = PayloadValidator()
        assert validator.is_valid(payload) is True
        
        # Test with invalid data
        payload.url_slug = "Invalid Slug With Spaces"
        # Depending on implementation, this might raise or return False
    
    def test_enrichment_fields(self):
        """Test enrichment-related fields."""
        payload = RowPayloadTemplate()
        
        # Check that enrichment fields exist
        assert hasattr(payload, 'serp_snapshot_raw')
        assert hasattr(payload, 'paa_extraction')
        assert hasattr(payload, 'competitor_missing_gaps')
        assert hasattr(payload, 'primary_entity_mid')
        
        # These should be None or empty by default
        assert payload.serp_snapshot_raw is None
        assert payload.paa_extraction == []

if __name__ == "__main__":
    pytest.main([__file__])
