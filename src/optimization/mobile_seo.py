"""Mobile SEO and AMP validation for SEO/GEO Framework."""
import re
import logging
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass
from enum import Enum
from bs4 import BeautifulSoup

import aiohttp
import asyncio

logger = logging.getLogger(__name__)


 

class MobileSEOValidator:
    """
    Validates mobile-friendliness and SEO content.
    
    Key checks:
    - Responsive design
    - Viewport meta tag
    - Touch targets (min 48x48px)
    - Font sizes (min 16px base)
    - Image optimization
    - No horizontal scroll
    """
    
    MIN_TOUCH_TARGET_SIZE = 48  # pixels
    MIN_FONT_SIZE = 16  # pixels
    MAX_CONTENT_WIDTH = 100  # percentage viewport
    
    def validate_mobile_friendly(self, html_content: str) -> Dict[str, Any]:
        """Validate mobile-friendliness of HTML content."""
        results = {
            "is_mobile_friendly": True,
            "issues": [],
            "warnings": [],
            "score": 100
        }
        
        soup = BeautifulSoup(html_content, 'html.parser')
        
        # Check viewport meta tag
        viewport = soup.find("meta", attrs={"name": "viewport"})
        if not viewport:
            results["issues"].append("Missing viewport meta tag")
            results["is_mobile_friendly"] = False
        else:
            viewport_content = viewport.get("content", "")
            if "width=device-width" not in viewport_content:
                results["warnings"].append(
                    "Viewport should use 'width=device-width'"
                )
        
        # Check responsive images
        self._check_responsive_images(soup, results)
        
        # Check touch targets
        self._check_touch_targets(soup, results)
        
        # Check font sizes
        self._check_font_sizes(soup, results)
        
        # Check for horizontal scroll
        self._check_horizontal_scroll(soup, results)
        
        # Calculate score
        results["score"] = max(0, 100 - len(results["issues"]) * 20 - len(results["warnings"]) * 5)
        
        return results
    
    def _check_responsive_images(self, soup: BeautifulSoup, results: Dict):
        """Check for responsive images."""
        images = soup.find_all("img")
        
        for img in images:
            # Check for srcset
            if not img.get("srcset"):
                results["warnings"].append(
                    f"Image missing srcset attribute: {img.get('src', 'unknown')}"
                )
            
            # Check for width/height
            if not img.get("width") and not img.get("height"):
                results["warnings"].append(
                    f"Image missing explicit dimensions: {img.get('src', 'unknown')}"
                )
            
            # Check for loading attribute
            loading = img.get("loading")
            if loading != "lazy":
                results["warnings"].append(
                    f"Consider lazy loading for image: {img.get('src', 'unknown')}"
                )
    
    def _check_touch_targets(self, soup: BeautifulSoup, results: Dict):
        """Check touch target sizes."""
        buttons = soup.find_all(["button", "a"])
        inputs = soup.find_all("input")
        
        for element in buttons + inputs:
            style = element.get("style", {})
            if style:
                # Parse width and height from style
                width_match = re.search(r"width:\s*(\d+)", style)
                height_match = re.search(r"height:\s*(\d+)", style)
                
                width = int(width_match.group(1)) if width_match else 0
                height = int(height_match.group(1)) if height_match else 0
                
                if width < self.MIN_TOUCH_TARGET_SIZE or height < self.MIN_TOUCH_TARGET_SIZE:
                    results["warnings"].append(
                        f"Touch target too small ({width}x{height}px): {element.get('class', 'unknown')}"
                    )
    
    def _check_font_sizes(self, soup: BeautifulSoup, results: Dict):
        """Check font sizes."""
        # This is a simplified check - real implementation would parse CSS
        body = soup.find("body")
        if body:
            style = body.get("style", "")
            if style and "font-size" in style:
                match = re.search(r"font-size:\s*(\d+)", style)
                if match:
                    size = int(match.group(1))
                    if size < self.MIN_FONT_SIZE:
                        results["warnings"].append(
                            f"Base font size too small: {size}px (min {self.MIN_FONT_SIZE}px)"
                        )
    
    def _check_horizontal_scroll(self, soup: BeautifulSoup, results: Dict):
        """Check for horizontal scroll issues."""
        # Check for fixed-width elements that might cause horizontal scroll
        fixed_elements = soup.find_all(style=re.compile(r"width:\s*\d+px"))
        
        for element in fixed_elements:
            width = int(re.search(r"width:\s*(\d+)", element.get("style", "")).group(1))
            if width > self.MAX_CONTENT_WIDTH:
                results["warnings"].append(
                    f"Element may cause horizontal scroll (width: {width}px)"
                )


 

class AMPGenerator:
    """
    Generates AMP HTML from regular HTML.
    
    AMP restrictions:
    - 50KB max CSS
    - No external JavaScript
    - Use AMP components (amp-img, amp-video)
    """
    
    def __init__(self):
        self.css_size = 0
        self.max_css_size = 50000  # 50KB
    
    def to_amp_html(self, html_content: str) -> str:
        """Convert HTML to AMP format."""
        soup = BeautifulSoup(html_content, 'html.parser')
        
        # Replace img with amp-img
        for img in soup.find_all("img"):
            amp_img = soup.new_tag("amp-img")
            amp_img.attrs = img.attrs
            # Remove unsupported attributes
            for attr in ["border", "align", "hspace", "vspace"]:
                if attr in amp_img.attrs:
                    del amp_img.attrs[attr]
            
            img.replace_with(amp_img)
        
        # Replace video with amp-video
        for video in soup.find_all("video"):
            amp_video = soup.new_tag("amp-video")
            amp_video.attrs = video.attrs
            for attr in ["controls"]:
                if attr in amp_video.attrs:
                    del amp_video.attrs[attr]
            video.replace_with(amp_video)
        
        # Remove external scripts
        for script in soup.find_all("script"):
            src = script.get("src", "")
            if src and not src.startswith("https://cdn.ampproject.org"):
                script.decompose()
        
        # Add AMP boilerplate
        head = soup.find("head")
        if head:
            # Add AMP script
            amp_script = soup.new_tag(
                "script",
                attrs={
                    "async": "",
                    "src": "https://cdn.ampproject.org/v0.js"
                }
            )
            head.insert(0, amp_script)
            
            # Add AMP CSS
            style = soup.new_tag(
                "style",
                attrs={
                    "amp-boilerplate": "",
                    "amp-custom": ""
                }
            )
            head.insert(1, style)
        
        # Add AMP HTML attribute
        html = soup.find("html")
        if html:
            html.attrs["amp"] = ""
        
        return str(soup)
    
    def validate_amp(self, amp_html: str) -> Dict[str, Any]:
        """Validate AMP HTML."""
        results = {
            "is_valid_amp": True,
            "errors": [],
            "warnings": []
        }
        
        soup = BeautifulSoup(amp_html, 'html.parser')
        
        # Check for amp attribute on html
        html = soup.find("html")
        if not html or "amp" not in html.attrs:
            results["errors"].append("Missing amp attribute on <html>")
            results["is_valid_amp"] = False
        
        # Check for AMP components
        amp_components = soup.find_all(["amp-img", "amp-video"])
        if not amp_components:
            results["warnings"].append("No AMP components found")
        
        # Check for external scripts (should not exist)
        scripts = soup.find_all("script")
        external_scripts = [
            s for s in scripts
            if s.get("src") and not s.get("src").startswith("https://cdn.ampproject.org")
        ]
        if external_scripts:
            results["errors"].append(f"External scripts not allowed: {external_scripts}")
            results["is_valid_amp"] = False
        
        return results
    
    def optimize_amp_css(self, css: str) -> str:
        """Optimize CSS for AMP (50KB max)."""
        # Remove comments
        css = re.sub(r'/\*.*?\*/', '', css, flags=re.DOTALL)
        
        # Remove whitespace
        css = re.sub(r'\s+', ' ', css)
        
        # Remove empty rules
        css = re.sub(r'[^{}]+\{\s*\}', '', css)
        
        # Check size
        if len(css) > self.max_css_size:
            # Truncate and add warning
            css = css[:self.max_css_size]
            logger.warning(f"CSS truncated to {self.max_css_size} bytes")
        
        return css


 

class MobilePerformance:
    """Mobile performance optimization."""
    
    async def check_page_speed_mobile(self, url: str) -> Dict[str, Any]:
        """Check mobile PageSpeed score."""
        # Would use PageSpeed Insights API
        return {
            "url": url,
            "strategy": "mobile",
            "score": 0,  # Would be actual score
            "recommendations": []
        }
    
    def optimize_for_3g(self, html_content: str) -> str:
        """Optimize content for 3G networks."""
        # Reduce image quality, # Minimize requests
        # Simplify structure
        soup = BeautifulSoup(html_content, 'html.parser')
        
        # Lazy load all images
        for img in soup.find_all("img"):
            img.attrs["loading"] = "lazy"
        
        # Defer non-critical CSS
        for link in soup.find_all("link"):
            if link.get("rel") == "stylesheet":
                link.attrs["media"] = "print"
                link.attrs["onload"] = "this.media='all'"
        
        return str(soup)
    
    def lazy_load_images(self, html_content: str) -> str:
        """Add native lazy loading to images."""
        soup = BeautifulSoup(html_content, 'html.parser')
        
        for img in soup.find_all("img"):
            img.attrs["loading"] = "lazy"
            img.attrs["decoding"] = "async"
        
        return str(soup)


 

class MobileFirstIndexing:
    """Mobile-first indexing validation."""
    
    def check_mobile_content_parity(
        self,
        mobile_html: str,
        desktop_html: str
    ) -> Dict[str, Any]:
        """Check that mobile and desktop have same content."""
        mobile_text = self._extract_text(mobile_html)
        desktop_text = self._extract_text(desktop_html)
        
        # Compare key content
        mobile_headings = set(self._extract_headings(mobile_html))
        desktop_headings = set(self._extract_headings(desktop_html))
        
        missing_headings = desktop_headings - mobile_headings
        extra_headings = mobile_headings - desktop_headings
        
        return {
            "parity_score": 100 - len(missing_headings) * 5 - len(extra_headings) * 2,
            "missing_headings": list(missing_headings),
            "extra_headings": list(extra_headings),
            "has_parity": len(missing_headings) == 0 and len(extra_headings) < 3
        }
    
    def validate_structured_data_mobile(self, html_content: str) -> Dict[str, Any]:
        """Validate structured data for mobile."""
        soup = BeautifulSoup(html_content, 'html.parser')
        
        # Check for JSON-LD
        scripts = soup.find_all("script", type="application/ld+json")
        
        return {
            "has_structured_data": len(scripts) > 0,
            "schema_count": len(scripts)
        }
    
    def _extract_text(self, html: str) -> str:
        """Extract text content from HTML."""
        soup = BeautifulSoup(html, 'html.parser')
        
        # Remove script and style elements
        for script in soup.find_all("script"):
            script.decompose()
        for style in soup.find_all("style"):
            style.decompose()
        
        return soup.get_text()
    
    def _extract_headings(self, html: str) -> List[str]:
        """Extract headings from HTML."""
        soup = BeautifulSoup(html, 'html.parser')
        
        headings = []
        for level in range(1, 7):
            for heading in soup.find_all(f"h{level}"):
                headings.append(heading.get_text().strip())
        
        return headings
