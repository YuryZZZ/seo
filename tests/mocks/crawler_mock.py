"""Mock Web Crawler for testing.

Provides a mock implementation of web crawler with configurable
page content and status codes for testing scenarios.
"""

from typing import Dict, List, Optional, Any
import time


class MockWebCrawler:
    """Mock web crawler for testing.
    
    Simulates web page fetching with configurable content,
    status codes, and latency.
    """
    
    def __init__(self):
        self._pages: Dict[str, Dict[str, Any]] = {}
        self._default_headers = {
            'User-Agent': 'MockCrawler/1.0',
            'Accept': 'text/html'
        }
        self._latency_ms: int = 0
        self._robots_txt: Dict[str, bool] = {}
    
    def set_page_content(self, url: str, html: str, status: int = 200, headers: Dict = None) -> None:
        """Set mock page content for a URL.
        
        Args:
            url: Page URL
            html: HTML content string
            status: HTTP status code (default: 200)
            headers: Optional HTTP response headers
        """
        self._pages[url] = {
            'html': html,
            'status': status,
            'headers': headers or self._default_headers.copy(),
            'timestamp': time.time()
        }
    
    def set_robots_txt(self, domain: str, allowed: bool) -> None:
        """Configure robots.txt simulation for a domain.
        
        Args:
            domain: Domain name
            allowed: Whether crawling is allowed
        """
        self._robots_txt[domain] = allowed
    
    def fetch(self, url: str, follow_redirects: bool = True, timeout: int = 30) -> Dict:
        """Fetch a single URL.
        
        Args:
            url: URL to fetch
            follow_redirects: Whether to follow redirects
            timeout: Request timeout in seconds
            
        Returns:
            Dict with html, status, and metadata
        """
        if self._latency_ms > 0:
            time.sleep(self._latency_ms / 1000)
        
        page = self._pages.get(url)
        if page is None:
            return {
                'html': '',
                'status': 404,
                'headers': {},
                'error': 'Not Found',
                'url': url
            }
        
        result = {
            'html': page['html'],
            'status': page['status'],
            'headers': page['headers'],
            'url': url,
            'timestamp': time.time()
        }
        
        return result
    
    def fetch_multiple(self, urls: List[str], concurrency: int = 5) -> List[Dict]:
        """Fetch multiple URLs.
        
        Args:
            urls: List of URLs to fetch
            concurrency: Max concurrent requests (ignored in mock)
            
        Returns:
            List of result dicts
        """
        return [self.fetch(url) for url in urls]
    
    def check_robots_txt(self, url: str) -> bool:
        """Check if URL is allowed by robots.txt.
        
        Args:
            url: URL to check
            
        Returns:
            True if allowed, False if blocked
        """
        from urllib.parse import urlparse
        domain = urlparse(url).netloc
        return self._robots_txt.get(domain, True)
    
    def set_latency(self, ms: int) -> None:
        """Set artificial latency for responses.
        
        Args:
            ms: Milliseconds to delay responses
        """
        self._latency_ms = ms
    
    def clear_pages(self) -> None:
        """Clear all stored page content."""
        self._pages = {}
    
    def get_page_count(self) -> int:
        """Get number of pages stored.
        
        Returns:
            Count of stored pages
        """
        return len(self._pages)
    
    def has_page(self, url: str) -> bool:
        """Check if a page is stored.
        
        Args:
            url: URL to check
            
        Returns:
            True if page exists
        """
        return url in self._pages
