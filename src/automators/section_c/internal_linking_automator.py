"""
Internal Linking Automator (C6)
Analyzes internal links and suggests linking opportunities.
"""
import re
from typing import Dict, Any, List, Optional
from urllib.parse import urlparse, urljoin
from bs4 import BeautifulSoup

from ..base_automator import BaseAutomator, AutomatorResult


class InternalLinkingAutomator(BaseAutomator):
    """
    C6: Internal Linking Automator
    
    Analyzes existing internal links, calculates link density,
    identifies link opportunities, and checks for orphan content.
    """
    
    def analyze(
        self,
        content: str,
        existing_links: Optional[List[str]] = None,
        site_url: str = ""
    ) -> AutomatorResult:
        """
        Analyze internal linking structure.
        
        Args:
            content: HTML content to analyze
            existing_links: List of existing internal link URLs on the page
            site_url: Base site URL for determining internal vs external links
            
        Returns:
            AutomatorResult with current_links, link_density, suggested_links,
            orphan_status, link_details
        """
        if not content:
            return AutomatorResult(
                success=False,
                data={
                    "current_links": 0,
                    "link_density": 0.0,
                    "suggested_links": [],
                    "orphan_status": True,
                    "link_details": []
                },
                recommendations=["No content provided for link analysis"]
            )
        
        try:
            soup = BeautifulSoup(content, 'html.parser')
            
            # Parse site domain
            site_domain = urlparse(site_url).netloc if site_url else ""
            
            # Find all links
            all_links = soup.find_all('a', href=True)
            
            internal_links = []
            external_links = []
            link_details = []
            
            for link in all_links:
                href = link.get('href', '').strip()
                link_text = link.get_text(strip=True)
                
                if not href or href.startswith(('#', 'javascript:', 'mailto:', 'tel:')):
                    continue
                
                parsed = urlparse(href)
                is_internal = False
                
                # Check if internal link
                if parsed.netloc:
                    is_internal = parsed.netloc == site_domain
                elif href.startswith('/') or not parsed.scheme:
                    is_internal = True
                
                link_info = {
                    "url": href,
                    "text": link_text,
                    "is_internal": is_internal
                }
                link_details.append(link_info)
                
                if is_internal:
                    internal_links.append(href)
                else:
                    external_links.append(href)
            
            current_links = len(internal_links)
            
            # Calculate word count for link density
            text = soup.get_text(separator=' ', strip=True)
            word_count = len(re.findall(r'\b\w+\b', text))
            link_density = round((current_links / word_count * 100), 2) if word_count > 0 else 0.0
            
            # Determine orphan status (no internal links pointing to other pages)
            orphan_status = current_links == 0
            
            # Generate suggested links based on content analysis
            suggested_links = self._generate_link_suggestions(content, internal_links)
            
            recommendations = []
            if orphan_status:
                recommendations.append("This page has no internal links. Add links to related content.")
            elif current_links < 3:
                recommendations.append(f"Only {current_links} internal link(s). Consider adding more contextual links.")
            
            if link_density > 3:
                recommendations.append(f"Link density ({link_density}%) is high. Ensure links are natural and relevant.")
            elif link_density < 0.5 and word_count > 300:
                recommendations.append(f"Link density ({link_density}%) is low. Add relevant internal links.")
            
            if len(suggested_links) > 0:
                recommendations.append(f"Consider linking to: {', '.join(suggested_links[:3])}")
            
            return AutomatorResult(
                success=True,
                data={
                    "current_links": current_links,
                    "external_links": len(external_links),
                    "link_density": link_density,
                    "suggested_links": suggested_links,
                    "orphan_status": orphan_status,
                    "link_details": link_details
                },
                recommendations=recommendations
            )
            
        except Exception as e:
            return AutomatorResult(
                success=False,
                data={
                    "current_links": 0,
                    "link_density": 0.0,
                    "suggested_links": [],
                    "orphan_status": True,
                    "link_details": []
                },
                recommendations=[f"Error analyzing links: {str(e)}"]
            )
    
    def _generate_link_suggestions(self, content: str, existing_links: List[str]) -> List[str]:
        """Generate link suggestions based on content keywords and topics."""
        suggestions = []
        
        soup = BeautifulSoup(content, 'html.parser')
        text = soup.get_text(separator=' ', strip=True).lower()
        
        # Common content topics that might have related pages
        topic_patterns = [
            (r'\b(guide|tutorial|how to)\b', '/guides/'),
            (r'\b(product|review|comparison)\b', '/products/'),
            (r'\b(service|pricing)\b', '/services/'),
            (r'\b(faq|question|help)\b', '/faq/'),
            (r'\b(contact|support)\b', '/contact/'),
            (r'\b(about|company|team)\b', '/about/'),
            (r'\b(blog|article|news)\b', '/blog/'),
        ]
        
        for pattern, suggestion in topic_patterns:
            if re.search(pattern, text) and suggestion not in existing_links:
                suggestions.append(suggestion)
        
        return suggestions[:5]
