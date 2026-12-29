"""Mobile SEO Validator for SEO/GEO Framework.
Validates mobile-first indexing requirements and mobile usability.
"""

import re
from dataclasses import dataclass
from typing import Optional, List, Dict, Any
from bs4 import BeautifulSoup


@dataclass
class MobileIssue:
    category: str
    severity: str
    description: str
    element: Optional[str]


class MobileSEOValidator:
    """Validator for mobile-first indexing and mobile usability."""
    
    def __init__(self) -> None:
        """Initialize the mobile SEO validator."""
        self.issues: List[MobileIssue] = []
        self.min_touch_target_size = 48  # pixels
        self.min_font_size = 12  # pixels
    
    def validate(self, html: str) -> List[MobileIssue]:
        """Run all mobile validation checks.
        
        Args:
            html: HTML content to validate
            
        Returns:
            List of MobileIssue objects
        """
        self.issues = []
        
        # Check viewport meta tag
        viewport_issue = self.check_viewport(html)
        if viewport_issue:
            self.issues.append(
                MobileIssue(
                    category="viewport",
                    severity="error",
                    description=viewport_issue,
                    element="meta[name='viewport']"
                )
            )
        
        # Check font sizes
        font_issues = self.check_font_sizes(html)
        for issue in font_issues:
            self.issues.append(
                MobileIssue(
                    category="font_size",
                    severity=issue.get("severity", "warning"),
                    description=issue.get("description", ""),
                    element=issue.get("element")
                )
            )
        
        # Check touch targets
        touch_issues = self.check_touch_targets(html)
        for issue in touch_issues:
            self.issues.append(
                MobileIssue(
                    category="touch_target",
                    severity=issue.get("severity", "warning"),
                    description=issue.get("description", ""),
                    element=issue.get("element")
                )
            )
        
        # Check horizontal scroll
        has_horizontal_scroll = self.check_horizontal_scroll(html)
        if has_horizontal_scroll:
            self.issues.append(
                MobileIssue(
                    category="layout",
                    severity="error",
                    description="Page may have horizontal scroll issues on mobile devices",
                    element=None
                )
            )
        
        # Check mobile-specific meta tags
        self._check_mobile_meta_tags(html)
        
        return self.issues
    
    def check_viewport(self, html: str) -> Optional[str]:
        """Validate viewport meta tag configuration.
        
        Args:
            html: HTML content to validate
            
        Returns:
            Error message if viewport is misconfigured, None if valid
        """
        soup = BeautifulSoup(html, "lxml")
        viewport_meta = soup.find("meta", attrs={"name": "viewport"})
        
        if not viewport_meta:
            return "Missing viewport meta tag - required for mobile-first indexing"
        
        content = viewport_meta.get("content", "")
        
        if "width=device-width" not in content:
            return "Viewport missing 'width=device-width' - required for responsive design"
        
        if "user-scalable=no" in content or "maximum-scale" in content:
            return "Viewport restricts user zoom - bad for accessibility"
        
        return None
    
    def check_font_sizes(self, html: str) -> List[Dict[str, Any]]:
        """Check for font sizes that may be too small on mobile.
        
        Args:
            html: HTML content to validate
            
        Returns:
            List of font size issues
        """
        issues = []
        soup = BeautifulSoup(html, "lxml")
        
        # Check inline font sizes
        elements_with_font_size = soup.find_all(
            style=re.compile(r"font-size", re.IGNORECASE)
        )
        
        for elem in elements_with_font_size:
            style = elem.get("style", "")
            font_size_match = re.search(
                r"font-size\s*:\s*(\d+)px", style, re.IGNORECASE
            )
            
            if font_size_match:
                size = int(font_size_match.group(1))
                if size < self.min_font_size:
                    issues.append({
                        "severity": "warning",
                        "description": f"Font size {size}px may be too small for mobile (recommended: {self.min_font_size}px+)",
                        "element": elem.name
                    })
        
        # Check small elements
        small_tags = soup.find_all("small")
        for tag in small_tags:
            style = tag.get("style", "")
            font_size_match = re.search(
                r"font-size\s*:\s*(\d+)px", style, re.IGNORECASE
            )
            
            if not font_size_match or int(font_size_match.group(1)) < self.min_font_size:
                issues.append({
                    "severity": "warning",
                    "description": f"<small> tag with small font size - ensure {self.min_font_size}px minimum",
                    "element": "small"
                })
        
        return issues
    
    def check_touch_targets(self, html: str) -> List[Dict[str, Any]]:
        """Check for touch target sizes that may be too small.
        
        Args:
            html: HTML content to validate
            
        Returns:
            List of touch target issues
        """
        issues = []
        soup = BeautifulSoup(html, "lxml")
        
        # Check links and buttons
        interactive_elements = soup.find_all(["a", "button", "input", "select"])
        
        for elem in interactive_elements:
            style = elem.get("style", "")
            
            # Check explicit width/height
            width_match = re.search(
                r"width\s*:\s*(\d+)px", style, re.IGNORECASE
            )
            height_match = re.search(
                r"height\s*:\s*(\d+)px", style, re.IGNORECASE
            )
            
            if width_match and height_match:
                width = int(width_match.group(1))
                height = int(height_match.group(1))
                
                if width < self.min_touch_target_size or height < self.min_touch_target_size:
                    issues.append({
                        "severity": "warning",
                        "description": f"Touch target {width}x{height}px is smaller than recommended {self.min_touch_target_size}x{self.min_touch_target_size}px",
                        "element": elem.name
                    })
        
        # Check for links within small containers
        small_links = soup.find_all("a")
        for link in small_links:
            text = link.get_text(strip=True)
            if len(text) <= 1:
                parent = link.find_parent()
                if parent:
                    issues.append({
                        "severity": "warning",
                        "description": f"Very small link text '{text}' - may be hard to tap",
                        "element": f"{parent.name} > a"
                    })
        
        return issues
    
    def check_horizontal_scroll(self, html: str) -> bool:
        """Check for potential horizontal scroll issues.
        
        Args:
            html: HTML content to validate
            
        Returns:
            True if potential horizontal scroll detected
        """
        soup = BeautifulSoup(html, "lxml")
        
        # Check for fixed widths wider than viewport
        elements_with_width = soup.find_all(
            style=re.compile(r"width\s*:\s*\d+(?:px|pt|cm)", re.IGNORECASE)
        )
        
        for elem in elements_with_width:
            style = elem.get("style", "")
            width_match = re.search(
                r"width\s*:\s*(\d+)px", style, re.IGNORECASE
            )
            
            if width_match:
                width = int(width_match.group(1))
                if width > 400:  # Common mobile viewport width
                    return True
        
        # Check for overflow-x styles
        overflow_elements = soup.find_all(
            style=re.compile(r"overflow-x\s*:\s*(scroll|auto|visible)", re.IGNORECASE)
        )
        
        if overflow_elements:
            return True
        
        return False
    
    def _check_mobile_meta_tags(self, html: str) -> None:
        """Check for mobile-specific meta tags.
        
        Args:
            html: HTML content to validate
        """
        soup = BeautifulSoup(html, "lxml")
        
        # Check for theme-color
        theme_color = soup.find("meta", attrs={"name": "theme-color"})
        if not theme_color:
            self.issues.append(
                MobileIssue(
                    category="mobile_meta",
                    severity="info",
                    description="Consider adding theme-color meta tag for mobile browsers",
                    element="meta[name='theme-color']"
                )
            )
        
        # Check for apple-mobile-web-app-capable
        apple_capable = soup.find(
            "meta", 
            attrs={"name": "apple-mobile-web-app-capable"}
        )
        if not apple_capable:
            self.issues.append(
                MobileIssue(
                    category="mobile_meta",
                    severity="info",
                    description="Consider adding apple-mobile-web-app-capable for iOS PWA support",
                    element="meta[name='apple-mobile-web-app-capable']"
                )
            )
