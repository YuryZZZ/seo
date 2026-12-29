"""Link Accessibility Validator for SEO/GEO Framework.
Validates link accessibility best practices and WCAG compliance.
"""
from bs4 import BeautifulSoup
from typing import List, Dict, Optional
import logging
import re

logger = logging.getLogger(__name__)


class LinkAccessibilityValidator:
    """Validate HTML links for accessibility issues."""
    
    # Non-descriptive link text patterns (anti-patterns)
    NON_DESCRIPTIVE_PATTERNS = [
        'click here',
        'read more',
        'learn more',
        'click this',
        'more info',
        'more information',
        'link',
        'here',
        'this',
        'download',
    ]
    
    # Suspicious URL patterns
    SUSPICIOUS_URL_PATTERNS = [
        r'javascript:void',
        r'javascript:;',
        r'#',
        r'#$',
    ]
    
    def __init__(self):
        """Initialize the link accessibility validator."""
        self.issues = []
        logger.debug("LinkAccessibilityValidator initialized")
    
    def validate(self, html_content: str) -> List[Dict]:
        """Validate all links in HTML content.
        
        Checks for:
        - Empty link text
        - Non-descriptive link text (click here, read more, etc.)
        - Missing noopener on external links (_blank targets)
        - Suspicious URL patterns
        - Duplicate link texts pointing to different URLs
        
        Args:
            html_content: HTML string to validate
            
        Returns:
            List of issue dictionaries with type, message, and element
        """
        if not html_content or not isinstance(html_content, str):
            logger.warning("Empty or invalid HTML content provided")
            return []
        
        soup = BeautifulSoup(html_content, 'html.parser')
        issues = []
        link_map = {}  # Track link text -> URLs for duplicate detection
        
        for idx, link in enumerate(soup.find_all('a')):
            link_text = link.get_text(strip=True)
            href = link.get('href', '')
            target = link.get('target', '')
            rel = link.get('rel', []) or []
            
            # Convert rel to list if it's a string
            if isinstance(rel, str):
                rel = rel.split()
            
            # Check empty link text
            if not link_text:
                issues.append({
                    'type': 'error',
                    'code': 'WCAG_2.4.4',
                    'message': 'Empty link text - link is invisible to screen readers',
                    'element': str(link)[:200],
                    'line': link.sourceline if hasattr(link, 'sourceline') else None,
                    'suggestion': 'Add descriptive text or aria-label'
                })
            
            # Check non-descriptive link text
            text_lower = link_text.lower().strip()
            if text_lower in self.NON_DESCRIPTIVE_PATTERNS or len(link_text) < 3:
                issues.append({
                    'type': 'warning',
                    'code': 'WCAG_2.4.4',
                    'message': f'Non-descriptive link text: "{link_text}"',
                    'element': str(link)[:200],
                    'line': link.sourceline if hasattr(link, 'sourceline') else None,
                    'suggestion': 'Use descriptive text that makes sense out of context'
                })
            
            # Check _blank targets missing noopener
            if target == '_blank' and 'noopener' not in rel:
                issues.append({
                    'type': 'warning',
                    'code': 'SECURITY',
                    'message': 'External link missing rel="noopener"',
                    'element': str(link)[:200],
                    'line': link.sourceline if hasattr(link, 'sourceline') else None,
                    'suggestion': 'Add rel="noopener noreferrer" for security'
                })
            
            # Check suspicious URL patterns
            for pattern in self.SUSPICIOUS_URL_PATTERNS:
                if re.search(pattern, href, re.IGNORECASE):
                    issues.append({
                        'type': 'warning',
                        'code': 'USABILITY',
                        'message': f'Suspicious link target: {href[:50]}',
                        'element': str(link)[:200],
                        'line': link.sourceline if hasattr(link, 'sourceline') else None,
                        'suggestion': 'Use proper URL or button for JavaScript actions'
                    })
                    break
            
            # Track for duplicate detection
            if link_text:
                if link_text in link_map:
                    if link_map[link_text] != href:
                        issues.append({
                            'type': 'warning',
                            'code': 'WCAG_2.4.4',
                            'message': f'Links with same text point to different URLs: "{link_text}"',
                            'element': str(link)[:200],
                            'line': link.sourceline if hasattr(link, 'sourceline') else None,
                            'suggestion': 'Make link text unique or descriptive of destination'
                        })
                else:
                    link_map[link_text] = href
        
        logger.info(f"Link validation complete: {len(issues)} issues found")
        return issues
    
    def validate_single_link(self, link_text: str, href: str, target: str = None, rel: str = None) -> List[Dict]:
        """Validate a single link.
        
        Args:
            link_text: The text content of the link
            href: The URL/href attribute
            target: Optional target attribute
            rel: Optional rel attribute
            
        Returns:
            List of issues for this link
        """
        issues = []
        
        # Build minimal HTML for parsing
        rel_attr = f' rel="{rel}"' if rel else ''
        target_attr = f' target="{target}"' if target else ''
        html = f'<a href="{href}"{target_attr}{rel_attr}>{link_text}</a>'
        
        return self.validate(html)
    
    def get_summary(self, html_content: str) -> Dict:
        """Get a summary of link accessibility in the HTML.
        
        Args:
            html_content: HTML to analyze
            
        Returns:
            Summary dictionary with statistics
        """
        soup = BeautifulSoup(html_content, 'html.parser')
        links = soup.find_all('a')
        issues = self.validate(html_content)
        
        error_count = sum(1 for i in issues if i['type'] == 'error')
        warning_count = sum(1 for i in issues if i['type'] == 'warning')
        
        external_links = sum(1 for a in links if a.get('target') == '_blank')
        
        return {
            'total_links': len(links),
            'external_links': external_links,
            'errors': error_count,
            'warnings': warning_count,
            'passes': len(links) > 0 and error_count == 0,
            'issues': issues
        }
