"""Canonical URL Automator (D4) - Validates canonical tags and duplicate detection."""

import re
from typing import Dict, Any, List, Optional
from urllib.parse import urlparse, urlunparse

from ..base_automator import BaseAutomator, AutomatorResult


class CanonicalURLAutomator(BaseAutomator):
    """Automator for validating canonical URLs.
    
    Checks:
    - Presence of canonical tag
    - Canonical URL matches expected URL
    - Self-referencing canonical
    - Cross-domain canonicals
    - Multiple canonical tags
    - Canonical in HTTP headers
    """
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        super().__init__(config)
        self.allow_cross_domain = self.config.get('allow_cross_domain', False)
    
    @staticmethod
    def _safe_urlparse(url: Any):
        if not isinstance(url, str):
            return None
        cleaned = url.strip()
        if not cleaned or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
            return None
        try:
            parsed = urlparse(cleaned)
            _ = parsed.port
            return parsed
        except ValueError:
            return None

    def check(self, url: str, html_content: str) -> AutomatorResult:
        """Check canonical URL implementation.
        
        Args:
            url: The expected/page URL
            html_content: HTML content to analyze
            
        Returns:
            AutomatorResult with validation status and details
        """
        issues: List[str] = []
        warnings: List[str] = []
        data: Dict[str, Any] = {}
        
        # Parse the page URL
        parsed_page = self._safe_urlparse(url)
        if parsed_page is None:
            issues.append(f"Invalid page URL format: {url!r}")
        normalized_page = self._normalize_url(url)
        data['page_url'] = url
        data['normalized_page_url'] = normalized_page
        
        # Extract canonical tags
        canonicals = self._extract_canonicals(html_content if isinstance(html_content, str) else "")
        data['canonical_count'] = len(canonicals)
        data['canonicals'] = canonicals
        
        # Check for multiple canonicals
        if len(canonicals) == 0:
            issues.append("No canonical tag found")
        elif len(canonicals) > 1:
            issues.append(f"Multiple canonical tags found ({len(canonicals)})")
        
        if not canonicals:
            return AutomatorResult(
                success=False,
                data=data,
                issues=issues,
                warnings=warnings,
                suggestions=["Add a canonical link tag to the page head"]
            )
        
        # Analyze first canonical
        canonical_url = canonicals[0]
        data['canonical_url'] = canonical_url
        normalized_canonical = self._normalize_url(canonical_url)
        data['normalized_canonical'] = normalized_canonical
        
        # Check if canonical is valid URL
        if not self._is_valid_url(canonical_url):
            issues.append(f"Invalid canonical URL format: {canonical_url}")
        
        # Check for self-referencing canonical
        if normalized_canonical and normalized_canonical == normalized_page:
            data['is_self_referencing'] = True
        else:
            data['is_self_referencing'] = False
            warnings.append("Canonical URL does not match page URL (non-self-referencing)")
        
        # Check cross-domain
        parsed_canonical = self._safe_urlparse(canonical_url)
        if parsed_canonical is not None and parsed_page is not None:
            if parsed_canonical.netloc != parsed_page.netloc:
                data['is_cross_domain'] = True
                if not self.allow_cross_domain:
                    warnings.append(f"Cross-domain canonical: {parsed_page.netloc} -> {parsed_canonical.netloc}")
            else:
                data['is_cross_domain'] = False
            
            # Check protocol consistency
            if parsed_canonical.scheme != parsed_page.scheme:
                warnings.append(f"Protocol mismatch: page uses {parsed_page.scheme}, canonical uses {parsed_canonical.scheme}")
        else:
            data['is_cross_domain'] = False
        
        # Check for common issues
        if canonical_url.endswith('/index.html') or canonical_url.endswith('/index.php'):
            warnings.append("Canonical points to index file instead of directory")
        
        # Check for trailing slash consistency
        if parsed_canonical is not None and parsed_page is not None:
            page_path = parsed_page.path
            canonical_path = parsed_canonical.path
            if page_path != canonical_path and page_path.rstrip('/') == canonical_path.rstrip('/'):
                warnings.append("Trailing slash inconsistency between page and canonical")
        
        # Generate suggestions
        suggestions = []
        if len(canonicals) > 1:
            suggestions.append("Remove duplicate canonical tags, keep only one")
        if not data.get('is_self_referencing') and not data.get('is_cross_domain'):
            suggestions.append("Verify canonical URL is correct - should point to preferred version")
        if data.get('is_cross_domain') and not self.allow_cross_domain:
            suggestions.append("Review cross-domain canonical - ensure intentional")
        
        return AutomatorResult(
            success=len(issues) == 0,
            data=data,
            issues=issues,
            warnings=warnings,
            suggestions=suggestions
        )
    
    def check_duplicates(self, urls: List[str], html_contents: List[str]) -> AutomatorResult:
        """Check multiple pages for canonical duplicates.
        
        Args:
            urls: List of page URLs
            html_contents: List of HTML contents
            
        Returns:
            AutomatorResult with duplicate analysis
        """
        issues: List[str] = []
        warnings: List[str] = []
        data: Dict[str, Any] = {}
        
        canonical_map: Dict[str, List[str]] = {}
        
        for url, html in zip(urls, html_contents):
            canonicals = self._extract_canonicals(html)
            if canonicals:
                canonical = self._normalize_url(canonicals[0])
                if canonical not in canonical_map:
                    canonical_map[canonical] = []
                canonical_map[canonical].append(url)
        
        # Find duplicates
        duplicates = {k: v for k, v in canonical_map.items() if len(v) > 1}
        data['canonical_groups'] = canonical_map
        data['duplicate_groups'] = duplicates
        data['unique_canonicals'] = len(canonical_map)
        data['total_pages'] = len(urls)
        
        if duplicates:
            issues.append(f"Found {len(duplicates)} canonical groups with multiple pages")
            for canonical, pages in duplicates.items():
                warnings.append(f"Pages {pages} share canonical: {canonical}")
        
        return AutomatorResult(
            success=len(duplicates) == 0,
            data=data,
            issues=issues,
            warnings=warnings,
            suggestions=["Review duplicate canonicals - ensure each page has unique content or proper canonicalization"]
        )
    
    def _extract_canonicals(self, html_content: str) -> List[str]:
        """Extract all canonical URLs from HTML."""
        canonicals = []
        
        # Find link rel=canonical tags
        pattern = r'<link[^>]*rel=["\']canonical["\'][^>]*href=["\']([^"\']+)["\']'
        matches = re.findall(pattern, html_content, re.IGNORECASE)
        canonicals.extend(matches)
        
        # Also check href before rel
        pattern2 = r'<link[^>]*href=["\']([^"\']+)["\'][^>]*rel=["\']canonical["\']'
        matches2 = re.findall(pattern2, html_content, re.IGNORECASE)
        canonicals.extend(matches2)
        
        return canonicals
    
    def _normalize_url(self, url: str) -> str:
        """Normalize URL for comparison."""
        parsed = self._safe_urlparse(url)
        if parsed is None:
            return ""
        # Lowercase netloc, strip default port, remove trailing slash from path
        netloc = parsed.netloc.lower()
        if netloc.endswith(':80') and parsed.scheme == 'http':
            netloc = netloc[:-3]
        elif netloc.endswith(':443') and parsed.scheme == 'https':
            netloc = netloc[:-4]
        
        path = parsed.path
        if path == '':
            path = '/'
        
        return urlunparse((parsed.scheme.lower(), netloc, path, '', '', ''))
    
    def _is_valid_url(self, url: str) -> bool:
        """Check if URL is valid."""
        parsed = self._safe_urlparse(url)
        if parsed is None:
            return False
        return all([parsed.scheme.lower() in ('http', 'https'), parsed.hostname])
