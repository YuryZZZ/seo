"""Keyword Density Automator for Section A - SEO keyword analysis."""

from typing import Dict, Any, List
import re
from dataclasses import dataclass, field

from ..base_automator import BaseAutomator, AutomatorResult


@dataclass
class KeywordDensityResult:
    """Detailed keyword density analysis result."""
    density_scores: Dict[str, float]  # keyword -> density percentage
    optimal_range_check: Dict[str, str]  # keyword -> status (optimal/low/high)
    average_density: float
    total_words: int
    recommendations: List[str] = field(default_factory=list)


class KeywordDensityAutomator(BaseAutomator):
    """
    Analyzes keyword density in content for SEO optimization.
    
    Optimal keyword density range: 1-3% per keyword
    Provides recommendations for over/under-optimization.
    """
    
    # SEO best practice density ranges
    OPTIMAL_MIN = 0.01  # 1%
    OPTIMAL_MAX = 0.03  # 3%
    WARNING_MAX = 0.05  # 5% - potential keyword stuffing
    
    def __init__(self):
        super().__init__()
        self.field_name = "keyword_density"
    
    def run(self, content: str = "", keywords: List[str] = None, **kwargs) -> AutomatorResult:
        """
        Execute keyword density analysis.
        
        Args:
            content: The content to analyze
            keywords: List of keywords to check density for
            **kwargs: Additional parameters
            
        Returns:
            AutomatorResult with density analysis
        """
        if not content:
            return AutomatorResult(
                success=False,
                field_name=self.field_name,
                value=None,
                metadata={"error": "Content is required"}
            )
        
        if not keywords:
            return AutomatorResult(
                success=False,
                field_name=self.field_name,
                value=None,
                metadata={"error": "Keywords list is required"}
            )
        
        try:
            result = self.analyze(content, keywords)
            return AutomatorResult(
                success=True,
                field_name=self.field_name,
                value=result.average_density,
                metadata={
                    "density_scores": result.density_scores,
                    "optimal_range_check": result.optimal_range_check,
                    "total_words": result.total_words,
                    "recommendations": result.recommendations
                }
            )
        except Exception as e:
            return AutomatorResult(
                success=False,
                field_name=self.field_name,
                value=None,
                metadata={"error": str(e)}
            )
    
    def analyze(self, content: str, keywords: List[str]) -> KeywordDensityResult:
        """
        Perform comprehensive keyword density analysis.
        
        Args:
            content: The content to analyze
            keywords: List of keywords to check
            
        Returns:
            KeywordDensityResult with detailed analysis
        """
        # Count total words in content
        words = self._tokenize(content)
        total_words = len(words)
        
        if total_words == 0:
            return KeywordDensityResult(
                density_scores={},
                optimal_range_check={},
                average_density=0.0,
                total_words=0,
                recommendations=["Content is empty or contains no valid words."]
            )
        
        content_lower = content.lower()
        density_scores = {}
        optimal_range_check = {}
        
        for keyword in keywords:
            keyword_lower = keyword.lower().strip()
            if not keyword_lower:
                continue
            
            # Count keyword occurrences (including variations)
            count = self._count_keyword_occurrences(content_lower, keyword_lower)
            
            # Calculate density as percentage
            density = count / total_words if total_words > 0 else 0.0
            density_scores[keyword] = round(density, 4)
            
            # Check against optimal range
            if density < self.OPTIMAL_MIN:
                optimal_range_check[keyword] = "low"
            elif density <= self.OPTIMAL_MAX:
                optimal_range_check[keyword] = "optimal"
            elif density <= self.WARNING_MAX:
                optimal_range_check[keyword] = "high"
            else:
                optimal_range_check[keyword] = "excessive"
        
        # Calculate average density
        average_density = (
            sum(density_scores.values()) / len(density_scores) 
            if density_scores else 0.0
        )
        
        # Generate recommendations
        recommendations = self._generate_recommendations(
            density_scores, optimal_range_check, total_words
        )
        
        return KeywordDensityResult(
            density_scores=density_scores,
            optimal_range_check=optimal_range_check,
            average_density=round(average_density, 4),
            total_words=total_words,
            recommendations=recommendations
        )
    
    def _tokenize(self, content: str) -> List[str]:
        """Tokenize content into words."""
        # Remove HTML tags
        content = re.sub(r'<[^>]+>', ' ', content)
        # Remove punctuation but keep word characters
        content = re.sub(r'[^\w\s]', ' ', content)
        # Split into words
        words = content.lower().split()
        # Filter out very short "words"
        return [w for w in words if len(w) > 1]
    
    def _count_keyword_occurrences(self, content: str, keyword: str) -> int:
        """Count keyword occurrences, including phrase matches."""
        # For single-word keywords
        if ' ' not in keyword:
            # Use word boundary matching
            pattern = r'\b' + re.escape(keyword) + r'\b'
            matches = re.findall(pattern, content)
            return len(matches)
        
        # For multi-word phrases
        else:
            count = 0
            # Count exact phrase matches
            count += content.count(keyword)
            
            # Also count variations with different word forms
            words = keyword.split()
            if len(words) == 2:
                # Check for close proximity (within 5 words)
                pattern = r'\b' + r'\W+\w*\W*'.join(re.escape(w) for w in words) + r'\b'
                matches = re.findall(pattern, content, re.IGNORECASE)
                count = max(count, len(matches))
            
            return count
    
    def _generate_recommendations(
        self,
        density_scores: Dict[str, float],
        optimal_range_check: Dict[str, str],
        total_words: int
    ) -> List[str]:
        """Generate SEO recommendations based on density analysis."""
        recommendations = []
        
        # Content length recommendations
        if total_words < 300:
            recommendations.append(
                f"Content length ({total_words} words) is below SEO recommended minimum (300 words). "
                "Consider expanding content for better ranking potential."
            )
        
        # Keyword-specific recommendations
        low_keywords = [k for k, v in optimal_range_check.items() if v == "low"]
        high_keywords = [k for k, v in optimal_range_check.items() if v == "high"]
        excessive_keywords = [k for k, v in optimal_range_check.items() if v == "excessive"]
        optimal_keywords = [k for k, v in optimal_range_check.items() if v == "optimal"]
        
        if excessive_keywords:
            for kw in excessive_keywords:
                density_pct = density_scores[kw] * 100
                recommendations.append(
                    f"WARNING: Keyword '{kw}' density ({density_pct:.1f}%) is excessive. "
                    "This may be flagged as keyword stuffing. Reduce usage."
                )
        
        if high_keywords:
            for kw in high_keywords:
                density_pct = density_scores[kw] * 100
                recommendations.append(
                    f"Keyword '{kw}' density ({density_pct:.1f}%) is above optimal range (1-3%). "
                    "Consider reducing occurrences."
                )
        
        if low_keywords:
            for kw in low_keywords:
                density_pct = density_scores[kw] * 100
                recommendations.append(
                    f"Keyword '{kw}' density ({density_pct:.1f}%) is below optimal range. "
                    "Consider adding more natural occurrences."
                )
        
        if optimal_keywords:
            recommendations.append(
                f"{len(optimal_keywords)} keyword(s) are within optimal density range (1-3%)."
            )
        
        # General recommendations if no keywords provided were found
        if not density_scores:
            recommendations.append(
                "No keyword matches found in content. Verify keywords are relevant to content."
            )
        
        return recommendations
