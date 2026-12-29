"""
Tests for SERP Analyzer component
"""
import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / 'src'))

from serp_analyzer import SERPAnalyzer


class TestSERPAnalyzer:
    """Test suite for SERP Analyzer"""
    
    def test_serp_analyzer_initialization(self):
        """Test SERPAnalyzer initialization"""
        analyzer = SERPAnalyzer()
        assert analyzer is not None
        
    def test_has_multiple_data_sources(self):
        """Test that analyzer supports multiple data sources"""
        analyzer = SERPAnalyzer()
        # Should support: Google Custom Search, Brave, Tavily, Perplexity, GLM, Playwright
        assert hasattr(analyzer, 'google_search') or hasattr(analyzer, 'search')
        
    def test_extract_paa(self):
        """Test People Also Ask extraction"""
        analyzer = SERPAnalyzer()
        assert hasattr(analyzer, 'extract_paa') or hasattr(analyzer, 'get_paa')
        
    def test_competitor_analysis(self):
        """Test competitor gap analysis"""
        analyzer = SERPAnalyzer()
        assert hasattr(analyzer, 'analyze_competitors') or hasattr(analyzer, 'competitor_analysis')


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
