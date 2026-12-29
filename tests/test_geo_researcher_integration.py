"""Integration tests for GEOResearcher."""
import pytest
from unittest.mock import Mock, patch

class TestGEOResearcherIntegration:
    @pytest.fixture
    def geo_researcher(self):
        from src.geo_researcher import GEOResearcher
        return GEOResearcher()
    
    def test_serp_snapshot_fetching(self, geo_researcher):
        """Mock SERP API calls."""
        result = geo_researcher.fetch_serp_snapshot('test query')
        assert result is not None
        assert len(result) > 0
        assert 'url' in result[0]
    
    def test_paa_extraction(self, geo_researcher):
        """Test People Also Ask extraction."""
        paas = geo_researcher.extract_paa_questions('test query')
        assert isinstance(paas, list)
        assert len(paas) > 0
    
    def test_competitor_gap_analysis(self, geo_researcher):
        """Test missing keyword identification."""
        gaps = geo_researcher.analyze_competitor_gaps('test query', 'our content')
        assert isinstance(gaps, list)
        assert len(gaps) > 0
    
    def test_research_data_format(self, geo_researcher):
        """Verify output matches expected format."""
        result = geo_researcher.fetch_serp_snapshot('test')
        paa = geo_researcher.extract_paa_questions('test')
        assert isinstance(result, list)
        assert isinstance(paa, list)
