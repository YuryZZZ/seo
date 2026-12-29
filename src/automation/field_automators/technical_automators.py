"""
Technical SEO Automators (Section D)
D1-D4 automators for technical SEO field generation and validation.
Each automator follows BaseAutomator interface.
"""

from .base_automator import BaseAutomator, AutomatorResult
from urllib.parse import urlparse


class CanonicalURLAutomator(BaseAutomator):
    """D1: Canonical URL validation and normalization."""
    
    def __init__(self):
        super().__init__()
        self.name = "CanonicalURLAutomator"
    
    def automate(self, data: dict) -> AutomatorResult:
        canonical_url = data.get("canonical_url", "")
        page_url = data.get("page_url", "")
        issues = []
        score = 100
        
        if not canonical_url:
            issues.append("Missing canonical URL")
            score = 0
        
        if canonical_url != page_url:
            issues.append("Canonical URL should match page URL")
            score -= 20
        
        return AutomatorResult(
            success=True,
            data={"score": score, "issues": issues}
        )


class MobileFirstAutomator(BaseAutomator):
    """D2: Mobile-first indexing compliance checker."""
    
    def __init__(self):
        super().__init__()
        self.name = "MobileFirstAutomator"
    
    def automate(self, data: dict) -> AutomatorResult:
        viewport = data.get("viewport", "")
        score = 100 if viewport else 0
        return AutomatorResult(
            success=True,
            data={"score": score}
        )
