import pytest
from unittest.mock import Mock, patch
import sys
sys.path.insert(0, 'src')

from technical_seo_auditor import TechnicalSEOAuditor, AuditResult, BrokenLink

class TestTechnicalSEOAuditor:
    @pytest.fixture
    def auditor(self):
        return TechnicalSEOAuditor(site_url="https://example.com")
    
    def test_init_default(self, auditor):
        assert auditor.site_url == "https://example.com"
        assert len(auditor.crawled_pages) == 0
    
    @patch('requests.get')
    def test_crawl_site_returns_results(self, mock_get, auditor):
        mock_resp = Mock()
        mock_resp.status_code = 200
        mock_resp.text = "<html><title>Test</title><body><a href='/page2'>Link</a></body></html>"
        mock_get.return_value = mock_resp
        
        # We limit max_pages to 1 to avoid crawling everything mock returns
        results = auditor.crawl_site(max_pages=1)
        assert len(results) == 1
        assert results[0].url == "https://example.com"
        assert results[0].status_code == 200
        assert results[0].title == "Test"
    
    def test_normalize_url(self, auditor):
        assert auditor._normalize_url("/path") == "https://example.com/path"
        assert auditor._normalize_url("https://other.com/path") == "https://other.com/path"
        assert auditor._normalize_url("https://example.com/path/") == "https://example.com/path"
    
    def test_is_internal_url(self, auditor):
        assert auditor._is_internal_url("https://example.com/page") == True
        assert auditor._is_internal_url("https://other.com/page") == False

class TestBrokenLink:
    def test_creation(self):
        link = BrokenLink(source_url="https://example.com", target_url="https://example.com/404", status_code=404)
        assert link.target_url == "https://example.com/404"
        assert link.status_code == 404

class TestAuditResult:
    def test_defaults(self):
        result = AuditResult(url="https://example.com", status_code=200)
        assert result.url == "https://example.com"
        assert result.status_code == 200

