"""Tests for SEO/GEO Automators."""
import pytest
import sys
sys.path.insert(0, 'C:\\Users\\yuryz\\Documents\\GitHub\\Portals\\seo')


class TestSlugAutomator:
    """Tests for SlugAutomator (Section A)."""
    
    def test_import(self):
        """Test that SlugAutomator can be imported."""
        from src.automators.section_a.slug_automator import SlugAutomator
        assert SlugAutomator is not None
    
    def test_instantiation(self):
        """Test that SlugAutomator can be instantiated."""
        from src.automators.section_a.slug_automator import SlugAutomator
        automator = SlugAutomator()
        assert automator is not None


class TestImageAutomators:
    """Tests for Image Automators (Section F)."""
    
    def test_image_url_automator_import(self):
        """Test that ImageURLAutomator can be imported."""
        from src.automators.section_f.image_automators import ImageURLAutomator
        assert ImageURLAutomator is not None


class TestContentAutomators:
    """Tests for Content Automators (Section C)."""
    
    def test_content_gap_import(self):
        """Test that ContentGapAutomator can be imported."""
        from src.automators.section_c.content_gap_automator import ContentGapAutomator
        assert ContentGapAutomator is not None


class TestLocalSEOAutomators:
    """Tests for Local SEO Automators (Section G)."""
    
    def test_nap_validator_import(self):
        """Test that NAPValidatorAutomator can be imported."""
        from src.automators.section_g.nap_validator_automator import NAPValidatorAutomator
        assert NAPValidatorAutomator is not None


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
