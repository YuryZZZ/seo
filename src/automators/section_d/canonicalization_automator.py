"""
Canonicalization Automator (D3)
Handles canonical URL management and validation.
"""
import re
from typing import Dict, List, Any, Tuple, Optional
from urllib.parse import urlparse, urljoin, urlunparse

from ..base_automator import BaseAutomator, AutomatorResult


class CanonicalizationAutomator(BaseAutomator):
    """
    Automator for managing canonical URLs.
    
    Handles:
    - Canonical link tag extraction
    - URL canonicalization validation
    - Alternate/hreflang link detection
    """
    
    def __init__(self):
        super().__init__()
        self.name = "canonicalization"
        self.description = "Manages canonical URL tags and validation"
    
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

    def analyze(self, html_content: str, current_url: str) -> AutomatorResult:
        """
        Analyze HTML for canonical URL configuration.
        
        Args:
            html_content: HTML content to analyze
            current_url: The current page URL for comparison
            
        Returns:
            AutomatorResult with canonical_url, is_self_canonical, is_valid, issues, alternates
        """
        issues = []
        canonical_url = None
        is_self_canonical = False
        is_valid = True
        alternates = []
        html_str = html_content if isinstance(html_content, str) else ""
        
        # Extract canonical link tag
        canonical_pattern = r'<link\s+[^>]*rel=["\']canonical["\'][^>]*>'
        canonical_match = re.search(canonical_pattern, html_str, re.IGNORECASE)
        
        if canonical_match:
            canonical_tag = canonical_match.group(0)
            href_pattern = r'href=["\']([^"\']+)["\']'
            href_match = re.search(href_pattern, canonical_tag, re.IGNORECASE)
            
            if href_match:
                canonical_url = href_match.group(1)
            else:
                issues.append("Canonical tag found but no href attribute")
                is_valid = False
        else:
            issues.append("No canonical tag found on page")
            is_valid = False
        
        # Validate canonical URL
        if canonical_url:
            is_valid, validation_issues = self._validate_canonical(canonical_url, current_url)
            issues.extend(validation_issues)
            
            # Check if self-canonical
            parsed_canonical = self._safe_urlparse(canonical_url)
            parsed_current = self._safe_urlparse(current_url)
            if parsed_canonical is not None and parsed_current is not None:
                # Normalize for comparison
                canonical_normalized = f"{parsed_canonical.scheme}://{parsed_canonical.netloc}{parsed_canonical.path}".lower().rstrip('/')
                current_normalized = f"{parsed_current.scheme}://{parsed_current.netloc}{parsed_current.path}".lower().rstrip('/')
                is_self_canonical = canonical_normalized == current_normalized
            else:
                is_self_canonical = False
        
        # Extract alternate/hreflang links
        hreflang_pattern = r'<link\s+[^>]*rel=["\']alternate["\'][^>]*hreflang=["\']([^"\']+)["\'][^>]*href=["\']([^"\']+)["\'][^>]*/?>'
        for match in re.finditer(hreflang_pattern, html_str, re.IGNORECASE):
            alternates.append({
                "hreflang": match.group(1),
                "href": match.group(2)
            })
        
        # Also check for multiple canonical tags
        canonical_count = len(re.findall(r'<link\s+[^>]*rel=["\']canonical["\']', html_str, re.IGNORECASE))
        if canonical_count > 1:
            issues.append(f"Multiple canonical tags found ({canonical_count})")
            is_valid = False
        
        return AutomatorResult(
            success=True,
            data={
                "canonical_url": canonical_url,
                "is_self_canonical": is_self_canonical,
                "is_valid": is_valid,
                "issues": issues,
                "alternates": alternates
            }
        )
    
    def generate(self, url: str) -> str:
        """
        Generate canonical link tag HTML.
        
        Args:
            url: The canonical URL
            
        Returns:
            HTML link tag for canonical URL
        """
        if not isinstance(url, str) or not url.strip():
            raise ValueError("Canonical URL must be a non-empty string")
        cleaned = url.strip()
        # Ensure URL is absolute
        if not cleaned.startswith(('http://', 'https://')):
            cleaned = 'https://' + cleaned
        
        # Normalize URL (remove trailing slash inconsistency, default ports, etc.)
        parsed = self._safe_urlparse(cleaned)
        if parsed is None or not parsed.hostname:
            raise ValueError(f"Malformed canonical URL: {url!r}")
        
        # Remove default ports
        netloc = parsed.netloc
        if parsed.scheme == 'https' and netloc.endswith(':443'):
            netloc = netloc[:-4]
        elif parsed.scheme == 'http' and netloc.endswith(':80'):
            netloc = netloc[:-3]
        
        # Reconstruct URL
        normalized_url = urlunparse((
            parsed.scheme,
            netloc,
            parsed.path,
            parsed.params,
            '',  # Remove query params for canonical
            ''   # Remove fragment
        ))
        
        return f'<link rel="canonical" href="{normalized_url}" />'
    
    def _validate_canonical(self, canonical: str, current: str) -> Tuple[bool, List[str]]:
        """
        Validate canonical URL against current URL.
        
        Args:
            canonical: The canonical URL to validate
            current: The current page URL
            
        Returns:
            Tuple of (is_valid, issues_list)
        """
        issues = []
        is_valid = True
        
        # Check if canonical is a valid URL
        parsed_canonical = self._safe_urlparse(canonical)
        if parsed_canonical is None:
            issues.append("Canonical URL is malformed")
            return False, issues
        if not parsed_canonical.scheme or not parsed_canonical.netloc:
            if not canonical.startswith('/'):
                issues.append("Canonical URL should be absolute")
                is_valid = False
        
        current_str = current if isinstance(current, str) else ""
        # Check for common issues
        if canonical.startswith('http://') and not current_str.startswith('http://'):
            issues.append("Canonical uses HTTP but page is HTTPS")
            is_valid = False
        
        # Check for fragment in canonical
        if '#' in canonical:
            issues.append("Canonical URL contains fragment which will be ignored")
        
        # Check for pagination parameters
        parsed_current = self._safe_urlparse(current)
        if 'page=' in canonical.lower() or 'paged=' in canonical.lower():
            issues.append("Canonical URL contains pagination parameters")
        
        # Check scheme consistency
        if parsed_canonical.scheme and parsed_current is not None and parsed_current.scheme:
            if parsed_canonical.scheme != parsed_current.scheme:
                issues.append(f"Scheme mismatch: canonical is {parsed_canonical.scheme}, page is {parsed_current.scheme}")
        
        return is_valid, issues
    
    def get_canonical_recommendation(self, html_content: str, current_url: str) -> Dict[str, Any]:
        """
        Get recommendations for canonical URL configuration.
        
        Args:
            html_content: HTML content to analyze
            current_url: Current page URL
            
        Returns:
            Recommendation dictionary
        """
        result = self.analyze(html_content, current_url)
        
        recommendation = {
            "current_canonical": result.data["canonical_url"],
            "suggested_canonical": current_url if result.data["is_self_canonical"] else result.data["canonical_url"],
            "action_required": len(result.data["issues"]) > 0,
            "issues": result.data["issues"],
            "alternate_pages": len(result.data["alternates"])
        }
        
        if not result.data["canonical_url"]:
            recommendation["suggested_action"] = f"Add canonical tag: {self.generate(current_url)}"
        elif not result.data["is_valid"]:
            recommendation["suggested_action"] = "Fix canonical URL issues"
        else:
            recommendation["suggested_action"] = "Canonical configuration is correct"
        
        return recommendation
