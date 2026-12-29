"""
Metadata Automators (Section B)
B1-B5 automators for meta tag and social tag field generation
"""

from .base_automator import BaseAutomator, AutomatorResult


class MetaTagAutomator(BaseAutomator):
    """Automator for meta tag validation and optimization."""
    
    def __init__(self):
        super().__init__()
        self.name = "MetaTagAutomator"
    
    def automate(self, data: dict) -> AutomatorResult:
        """Validate and score meta tags.
        
        Args:
            data: Dictionary containing 'title' and 'description'
        
        Returns:
            AutomatorResult with score and recommendations
        """
        title = data.get("title", "")
        description = data.get("description", "")
        recommendations = []
        score = 100
        
        if len(title) < 50:
            recommendations.append("Title too short")
            score -= 20
        elif len(title) > 60:
            recommendations.append("Title too long")
            score -= 10
        
        if len(description) < 150:
            recommendations.append("Description too short")
            score -= 15
        
        return AutomatorResult(
            success=True,
            data={"score": score, "recommendations": recommendations}
        )


class SocialTagAutomator(BaseAutomator):
    """Automator for social media tag generation."""
    
    def __init__(self):
        super().__init__()
        self.name = "SocialTagAutomator"
    
    def automate(self, data: dict) -> AutomatorResult:
        """Generate social media tag data.
        
        Args:
            data: Dictionary containing 'content' and 'platform'
        
        Returns:
            AutomatorResult with platform and content length
        """
        content = data.get("content", "")
        platform = data.get("platform", "twitter")
        return AutomatorResult(
            success=True,
            data={"platform": platform, "content_length": len(content)}
        )
