"""XML Sitemap Automator (D3) - Validates sitemap structure and content."""

import re
import xml.etree.ElementTree as ET
from typing import Dict, Any, List, Optional
from datetime import datetime

from ..base_automator import BaseAutomator, AutomatorResult


class XMLSitemapAutomator(BaseAutomator):
    """Automator for validating XML sitemaps.
    
    Checks:
    - Valid XML structure
    - Required URL elements
    - Last modification dates
    - Priority values
    - Change frequency
    - URL count limits
    """
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        super().__init__(config)
        self.max_urls = self.config.get('max_urls', 50000)
        self.min_priority = self.config.get('min_priority', 0.0)
        self.max_priority = self.config.get('max_priority', 1.0)
    
    def validate(self, sitemap_content: str) -> AutomatorResult:
        """Validate an XML sitemap.
        
        Args:
            sitemap_content: Raw XML sitemap content
            
        Returns:
            AutomatorResult with validation status and details
        """
        issues: List[str] = []
        warnings: List[str] = []
        data: Dict[str, Any] = {}
        
        # Check empty content
        if not sitemap_content or not sitemap_content.strip():
            return AutomatorResult(
                success=False,
                data={},
                issues=["Sitemap content is empty"],
                warnings=[],
                suggestions=["Provide valid XML sitemap content"]
            )
        
        # Parse XML
        try:
            root = ET.fromstring(sitemap_content.strip())
        except ET.ParseError as e:
            return AutomatorResult(
                success=False,
                data={},
                issues=[f"Invalid XML structure: {str(e)}"],
                warnings=[],
                suggestions=["Ensure sitemap is valid XML"]
            )
        
        # Determine namespace
        ns = self._get_namespace(root)
        
        # Check root element
        if not root.tag.endswith('urlset') and not root.tag == 'urlset':
            if not root.tag.endswith('sitemapindex') and not root.tag == 'sitemapindex':
                issues.append(f"Invalid root element: {root.tag}")
        
        # Parse URLs
        urls = root.findall('.//' + ('{' + ns + '}' if ns else '') + 'url')
        if not urls:
            urls = root.findall('.//url')
        
        data['url_count'] = len(urls)
        data['urls'] = []
        
        # Check URL count limit
        if len(urls) > self.max_urls:
            issues.append(f"URL count ({len(urls)}) exceeds maximum ({self.max_urls})")
        
        valid_urls = 0
        for idx, url_elem in enumerate(urls):
            url_data = self._parse_url_element(url_elem, ns)
            data['urls'].append(url_data)
            
            # Validate loc (required)
            if not url_data.get('loc'):
                issues.append(f"URL #{idx + 1}: Missing required <loc> element")
            elif not self._is_valid_url(url_data['loc']):
                issues.append(f"URL #{idx + 1}: Invalid URL format: {url_data['loc']}")
            else:
                valid_urls += 1
            
            # Validate priority
            if url_data.get('priority') is not None:
                try:
                    priority = float(url_data['priority'])
                    if not (self.min_priority <= priority <= self.max_priority):
                        warnings.append(f"URL #{idx + 1}: Priority {priority} out of range [0.0-1.0]")
                except ValueError:
                    issues.append(f"URL #{idx + 1}: Invalid priority value: {url_data['priority']}")
            
            # Validate lastmod format
            if url_data.get('lastmod'):
                if not self._is_valid_lastmod(url_data['lastmod']):
                    warnings.append(f"URL #{idx + 1}: Invalid lastmod format: {url_data['lastmod']}")
            
            # Validate changefreq
            valid_freqs = ['always', 'hourly', 'daily', 'weekly', 'monthly', 'yearly', 'never']
            if url_data.get('changefreq') and url_data['changefreq'].lower() not in valid_freqs:
                warnings.append(f"URL #{idx + 1}: Invalid changefreq value: {url_data['changefreq']}")
        
        data['valid_url_count'] = valid_urls
        data['validation_score'] = (valid_urls / len(urls) * 100) if urls else 0
        
        # Generate suggestions
        suggestions = []
        if data['validation_score'] < 100:
            suggestions.append("Fix invalid URL entries")
        if len(urls) > 1000:
            suggestions.append("Consider splitting sitemap into multiple files")
        if not any(u.get('lastmod') for u in data['urls'] if u.get('loc')):
            suggestions.append("Add lastmod dates for better crawl efficiency")
        
        return AutomatorResult(
            success=len(issues) == 0,
            data=data,
            issues=issues,
            warnings=warnings,
            suggestions=suggestions
        )
    
    def _get_namespace(self, root: ET.Element) -> str:
        """Extract namespace from root element."""
        if root.tag.startswith('{'):
            return root.tag[1:root.tag.index('}')]
        return ''
    
    def _parse_url_element(self, url_elem: ET.Element, ns: str) -> Dict[str, Any]:
        """Parse a URL element into a dictionary."""
        result = {}
        prefix = '{' + ns + '}' if ns else ''
        
        for child in url_elem:
            tag = child.tag
            if tag.startswith('{'):
                tag = tag[tag.index('}') + 1:]
            result[tag] = child.text
        
        return result
    
    def _is_valid_url(self, url: str) -> bool:
        """Check if URL is valid."""
        if not url:
            return False
        url_pattern = re.compile(
            r'^https?://'
            r'(?:(?:[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?\.)+[A-Z]{2,6}\.?|'
            r'localhost|'
            r'\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})'
            r'(?::\d+)?'
            r'(?:/?|[/?]\S+)$', re.IGNORECASE)
        return bool(url_pattern.match(url))
    
    def _is_valid_lastmod(self, lastmod: str) -> bool:
        """Validate lastmod date format."""
        formats = [
            '%Y-%m-%d',
            '%Y-%m-%dT%H:%M:%S%z',
            '%Y-%m-%dT%H:%M:%S.%f%z',
            '%Y-%m-%dT%H:%M:%S+%H:%M',
            '%Y-%m-%dT%H:%M:%S-%H:%M',
        ]
        
        # Handle Z timezone
        if lastmod.endswith('Z'):
            lastmod = lastmod[:-1] + '+0000'
        
        for fmt in formats:
            try:
                datetime.strptime(lastmod, fmt)
                return True
            except ValueError:
                continue
        
        return False
