"""
AMP Status Automator (D5)
Detects and validates AMP (Accelerated Mobile Pages) markup.
"""
import re
from dataclasses import dataclass
from typing import Dict, List, Any, Optional

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from src.automators.base_automator import BaseAutomator, AutomatorResult


@dataclass
class AMPStatusAutomator(BaseAutomator):
    """Analyzes AMP (Accelerated Mobile Pages) implementation status."""
    
    field_id: str = "D5"
    description: str = "AMP markup detection and validation"
    automation_level: str = "full"
    requires_api: bool = False
    
    # Required AMP scripts
    REQUIRED_SCRIPTS = {
        "amp-core": "https://cdn.ampproject.org/v0.js",
        "amp-shadow": "https://cdn.ampproject.org/shadow-v0.js"
    }
    
    # Common AMP components
    AMP_COMPONENTS = [
        "amp-img", "amp-video", "amp-audio", "amp-iframe",
        "amp-ad", "amp-analytics", "amp-carousel", "amp-list",
        "amp-sidebar", "amp-form", "amp-access", "amp-bind",
        "amp-state", "amp-live-list", "amp-facebook", "amp-twitter",
        "amp-instagram", "amp-youtube", "amp-pinterest"
    ]
    
    def analyze(self, html_content: str, url: str = None) -> AutomatorResult:
        """
        Detect and validate AMP markup in HTML content.
        
        Args:
            html_content: Raw HTML content to analyze
            url: Optional URL for context (not used in basic analysis)
            
        Returns:
            AutomatorResult with AMP status, version, and validation errors
        """
        errors: List[str] = []
        warnings: List[str] = []
        
        # Check for AMP HTML attribute
        is_amp = bool(re.search(r'<html[^>]*(\samp|\s⚡)[^>]*>', html_content, re.IGNORECASE))
        
        # Alternative AMP detection via meta tag
        if not is_amp:
            is_amp = bool(re.search(
                r'<meta[^>]*name=["\']amp-bind-allowed-regex["\'][^>]*>',
                html_content, re.IGNORECASE
            ))
        
        # Detect AMP version from script URL
        amp_version = self._detect_amp_version(html_content)
        
        # Check for required AMP scripts
        scripts_found = self._check_amp_scripts(html_content)
        
        # Detect AMP components used
        components_used = self._detect_amp_components(html_content)
        
        # Validate AMP structure if detected
        if is_amp:
            errors.extend(self._validate_amp_structure(html_content))
            warnings.extend(self._check_amp_best_practices(html_content))
        
        # Calculate AMP readiness score
        amp_score = self._calculate_amp_score(
            is_amp, scripts_found, len(errors), len(warnings)
        )
        
        return AutomatorResult(
            success=True,
            data={
                "is_amp": is_amp,
                "amp_version": amp_version,
                "scripts_found": scripts_found,
                "components_used": components_used,
                "component_count": len(components_used),
                "errors": errors,
                "warnings": warnings,
                "amp_score": amp_score,
                "is_valid_amp": is_amp and len(errors) == 0
            },
            metadata={
                "field_id": self.field_id,
                "analyzer": "AMPStatusAutomator",
                "url": url
            }
        )
    
    def _detect_amp_version(self, html_content: str) -> str:
        """Extract AMP version from script URL."""
        match = re.search(
            r'cdn\.ampproject\.org/v0\.js\?v=(\d+)',
            html_content
        )
        if match:
            return match.group(1)
        
        # Check for AMP release version in comments
        match = re.search(r'AMP v(\d+\.\d+)', html_content)
        if match:
            return match.group(1)
            
        return "unknown"
    
    def _check_amp_scripts(self, html_content: str) -> Dict[str, bool]:
        """Check for required AMP scripts."""
        scripts_found = {}
        
        for script_name, script_url in self.REQUIRED_SCRIPTS.items():
            pattern = re.escape(script_url) + r'|cdn\.ampproject\.org/v0\.js'
            scripts_found[script_name] = bool(re.search(pattern, html_content))
        
        # Check for component-specific scripts
        component_scripts = re.findall(
            r'cdn\.ampproject\.org/v0/([a-z-]+)-\d+\.js',
            html_content
        )
        scripts_found["component_scripts"] = list(set(component_scripts))
        
        return scripts_found
    
    def _detect_amp_components(self, html_content: str) -> List[str]:
        """Detect which AMP components are used."""
        components = []
        for component in self.AMP_COMPONENTS:
            if re.search(rf'<{component}[\s>]', html_content, re.IGNORECASE):
                components.append(component)
        return components
    
    def _validate_amp_structure(self, html_content: str) -> List[str]:
        """Validate AMP HTML structure requirements."""
        errors = []
        
        # Check for required charset meta
        if not re.search(r'<meta[^>]*charset=["\']utf-8["\']', html_content, re.IGNORECASE):
            errors.append("Missing required charset meta tag (UTF-8)")
        
        # Check for viewport meta
        if not re.search(r'<meta[^>]*name=["\']viewport["\']', html_content, re.IGNORECASE):
            errors.append("Missing required viewport meta tag")
        
        # Check for AMP boilerplate CSS
        if not re.search(r'body\s*\{[^}]*-webkit-animation:[^}]*amp', html_content, re.IGNORECASE):
            if 'amp-boilerplate' not in html_content:
                errors.append("Missing AMP boilerplate styles")
        
        # Check for canonical link
        if not re.search(r'<link[^>]*rel=["\']canonical["\']', html_content, re.IGNORECASE):
            errors.append("Missing canonical link")
        
        # Check for img replaced with amp-img
        if re.search(r'<img[^>]*src=', html_content, re.IGNORECASE):
            if not re.search(r'<amp-img', html_content, re.IGNORECASE):
                errors.append("Standard <img> tags should be replaced with <amp-img>")
        
        return errors
    
    def _check_amp_best_practices(self, html_content: str) -> List[str]:
        """Check AMP best practices."""
        warnings = []
        
        # Check for amp-analytics
        if not re.search(r'<amp-analytics', html_content, re.IGNORECASE):
            warnings.append("Consider adding amp-analytics for tracking")
        
        # Check for amp-social-share
        if not re.search(r'<amp-social-share', html_content, re.IGNORECASE):
            warnings.append("Consider adding amp-social-share for social sharing")
        
        return warnings
    
    def _calculate_amp_score(self, is_amp: bool, scripts_found: Dict, 
                            error_count: int, warning_count: int) -> int:
        """Calculate AMP implementation score (0-100)."""
        if not is_amp:
            return 0
        
        base_score = 70  # Base score for being AMP
        
        # Add points for scripts
        if scripts_found.get("amp-core", False):
            base_score += 10
        
        # Deduct for errors and warnings
        base_score -= (error_count * 10)
        base_score -= (warning_count * 2)
        
        return max(0, min(100, base_score))
    
    def get_amp_validation_url(self, page_url: str) -> str:
        """Get Google AMP test URL for validation."""
        return f"https://search.google.com/test/amp?url={page_url}"
