"""
Robots Directives Automator (D1)
Handles meta robots tags and X-Robots-Tag headers for indexing control.
"""
import re
from typing import Dict, List, Any, Optional
from urllib.parse import urlparse

from ..base_automator import BaseAutomator, AutomatorResult


DEFAULT_ROBOTS_DIRECTIVES = {
    "index": True,
    "follow": True,
    "archive": True,
    "snippet": True
}


class RobotsDirectivesAutomator(BaseAutomator):
    """
    Automator for managing robots directives.
    
    Handles:
    - Meta robots tag parsing and generation
    - X-Robots-Tag header analysis
    - robots.txt path directives
    """
    
    def __init__(self):
        super().__init__()
        self.name = "robots_directives"
        self.description = "Manages meta robots tags and indexing directives"
    
    def analyze(self, html_content: str) -> AutomatorResult:
        """
        Parse HTML content for robots directives.
        
        Args:
            html_content: HTML content to analyze
            
        Returns:
            AutomatorResult with directives, meta_tag, and issues
        """
        issues = []
        directives = DEFAULT_ROBOTS_DIRECTIVES.copy()
        meta_tag = None
        
        # Extract meta robots tag
        meta_pattern = r'<meta\s+name=["\']robots["\']\s+content=["\']([^"\']+)["\']'
        meta_pattern_alt = r'<meta\s+content=["\']([^"\']+)["\']\s+name=["\']robots["\']'
        
        match = re.search(meta_pattern, html_content, re.IGNORECASE)
        if not match:
            match = re.search(meta_pattern_alt, html_content, re.IGNORECASE)
        
        if match:
            meta_tag = match.group(0)
            content = match.group(1).lower()
            
            # Parse directives
            tokens = [t.strip() for t in content.split(',')]
            
            directives["index"] = "noindex" not in tokens
            directives["follow"] = "nofollow" not in tokens
            directives["archive"] = "noarchive" not in tokens
            directives["snippet"] = "nosnippet" not in tokens
            
            # Check for conflicting directives
            if "index" in tokens and "noindex" in tokens:
                issues.append("Conflicting index/noindex directives")
            if "follow" in tokens and "nofollow" in tokens:
                issues.append("Conflicting follow/nofollow directives")
            
            # Check for deprecated directives
            if "noydir" in tokens or "nodp" in tokens:
                issues.append("Deprecated directive found (noydir/nodp)")
        else:
            # No meta robots tag found - check if that's intentional
            pass
        
        # Check for X-Robots-Tag in headers (if present as meta http-equiv)
        http_equiv_pattern = r'<meta\s+http-equiv=["\']X-Robots-Tag["\']\s+content=["\']([^"\']+)["\']'
        http_match = re.search(http_equiv_pattern, html_content, re.IGNORECASE)
        if http_match:
            # Merge with existing directives
            http_content = http_match.group(1).lower()
            tokens = [t.strip() for t in http_content.split(',')]
            if "noindex" in tokens:
                directives["index"] = False
            if "nofollow" in tokens:
                directives["follow"] = False
        
        # Validate common issues
        if not directives["index"] and directives["follow"]:
            issues.append("noindex with follow - consider noindex,nofollow for efficiency")
        
        return AutomatorResult(
            success=True,
            data={
                "directives": directives,
                "meta_tag": meta_tag,
                "issues": issues
            }
        )
    
    def generate(
        self,
        index: bool = True,
        follow: bool = True,
        archive: bool = True,
        snippet: bool = True,
        noindex_paths: Optional[List[str]] = None
    ) -> str:
        """
        Generate meta robots tag and robots.txt entries.
        
        Args:
            index: Allow indexing (default True)
            follow: Follow links (default True)
            archive: Allow archiving (default True)
            snippet: Allow snippets (default True)
            noindex_paths: List of paths to add to robots.txt Disallow
            
        Returns:
            Dictionary with meta_tag and robots_txt_entries
        """
        # Build meta content
        content_parts = []
        
        if not index:
            content_parts.append("noindex")
        if not follow:
            content_parts.append("nofollow")
        if not archive:
            content_parts.append("noarchive")
        if not snippet:
            content_parts.append("nosnippet")
        
        # If all defaults, use "index, follow"
        if not content_parts:
            content_parts = ["index", "follow"]
        
        meta_content = ", ".join(content_parts)
        meta_tag = f'<meta name="robots" content="{meta_content}">'
        
        # Build robots.txt entries
        robots_entries = []
        if noindex_paths:
            for path in noindex_paths:
                # Ensure path starts with /
                if not path.startswith('/'):
                    path = '/' + path
                robots_entries.append(f"Disallow: {path}")
        
        return str({
            "meta_tag": meta_tag,
            "robots_txt_entries": robots_entries
        })
    
    def get_directives_summary(self, html_content: str) -> Dict[str, Any]:
        """
        Get a human-readable summary of robots directives.
        
        Args:
            html_content: HTML content to analyze
            
        Returns:
            Summary dictionary
        """
        result = self.analyze(html_content)
        directives = result.data["directives"]
        
        return {
            "indexable": directives["index"],
            "crawlable": directives["follow"],
            "archivable": directives["archive"],
            "snippet_allowed": directives["snippet"],
            "issues": result.data["issues"],
            "recommendation": self._get_recommendation(directives)
        }
    
    def _get_recommendation(self, directives: Dict[str, bool]) -> str:
        """Generate recommendation based on directives."""
        if not directives["index"] and not directives["follow"]:
            return "Page will be excluded from search indexes and links won't be followed."
        elif not directives["index"]:
            return "Page will be excluded from search indexes but links will be followed."
        elif not directives["follow"]:
            return "Page may be indexed but links won't pass equity."
        else:
            return "Page is fully indexable and crawlable."
