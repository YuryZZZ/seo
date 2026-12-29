"""
Content Angle Automator (C3)
Analyzes content uniqueness and differentiation opportunities.
"""

from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field
import re

from duckduckgo_search import DDGS

from ..base_automator import BaseAutomator, AutomatorResult


@dataclass
class ContentAngleResult:
    """Structured result for content angle analysis."""
    uniqueness_score: int
    unique_angles: List[str] = field(default_factory=list)
    common_angles: List[str] = field(default_factory=list)
    differentiation_suggestions: List[str] = field(default_factory=list)


class ContentAngleAutomator(BaseAutomator):
    """
    C3: Content Angle / Uniqueness Scoring
    
    Analyzes content against competitor landscape to identify
    unique angles and differentiation opportunities.
    """
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        super().__init__(config)
        self.max_search_results = self.config.get("max_search_results", 10)
    
    def _extract_key_phrases(self, content: str) -> List[str]:
        """Extract key phrases from content for comparison."""
        # Clean content
        content = re.sub(r'<[^>]+>', '', content)  # Remove HTML
        content = re.sub(r'[^\w\s]', ' ', content)  # Remove punctuation
        
        words = content.lower().split()
        
        # Filter stop words and short words
        stop_words = {
            'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for',
            'of', 'with', 'by', 'from', 'as', 'is', 'was', 'are', 'were', 'been',
            'be', 'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would',
            'could', 'should', 'may', 'might', 'must', 'shall', 'can', 'need',
            'this', 'that', 'these', 'those', 'it', 'its', 'they', 'them', 'their'
        }
        
        filtered = [w for w in words if w not in stop_words and len(w) > 3]
        
        # Get unique phrases (simplified - just words for now)
        return list(set(filtered))[:50]
    
    def _search_competitor_content(self, topic: str) -> List[Dict[str, str]]:
        """Search for competitor content on the topic."""
        results = []
        try:
            with DDGS() as ddgs:
                search_results = ddgs.text(topic, max_results=self.max_search_results)
                for r in search_results:
                    results.append({
                        "title": r.get("title", ""),
                        "snippet": r.get("body", ""),
                        "url": r.get("href", "")
                    })
        except Exception as e:
            self.logger.warning(f"Search failed: {e}")
        
        return results
    
    def _extract_angles_from_results(self, results: List[Dict[str, str]]) -> List[str]:
        """Extract content angles from search results."""
        angles = []
        for result in results:
            title = result.get("title", "").lower()
            snippet = result.get("snippet", "").lower()
            
            # Look for angle indicators in titles
            angle_patterns = [
                r'how to (.+?)(?:\s*-|\s*–|\s*\||$)',
                r'(\d+)\s+(?:best|top|ways|tips)',
                r'why (.+?) matters',
                r'guide to (.+?)(?:\s*-|\s*–|\s*\||$)',
                r'(.+?) explained',
                r'ultimate (.+?)(?:\s*-|\s*–|\s*\||$)'
            ]
            
            for pattern in angle_patterns:
                matches = re.findall(pattern, title + " " + snippet)
                angles.extend(matches)
        
        return list(set(angles))[:20]
    
    def _calculate_uniqueness(
        self, 
        content_phrases: List[str], 
        competitor_angles: List[str]
    ) -> int:
        """Calculate uniqueness score (0-100)."""
        if not competitor_angles:
            return 85  # Default if no competitor data
        
        # Check how many of our phrases appear in competitor angles
        competitor_text = " ".join(competitor_angles).lower()
        
        matches = 0
        for phrase in content_phrases:
            if phrase in competitor_text:
                matches += 1
        
        if not content_phrases:
            return 50
        
        overlap_ratio = matches / len(content_phrases)
        uniqueness = int((1 - overlap_ratio) * 100)
        
        return max(0, min(100, uniqueness))
    
    def _identify_unique_angles(
        self, 
        content_phrases: List[str], 
        competitor_angles: List[str]
    ) -> List[str]:
        """Identify angles unique to our content."""
        competitor_text = " ".join(competitor_angles).lower()
        unique = []
        
        for phrase in content_phrases:
            if phrase not in competitor_text and len(phrase) > 5:
                unique.append(phrase.title())
        
        return unique[:10]
    
    def _identify_common_angles(
        self, 
        content_phrases: List[str], 
        competitor_angles: List[str]
    ) -> List[str]:
        """Identify angles covered by competitors."""
        competitor_text = " ".join(competitor_angles).lower()
        common = []
        
        for phrase in content_phrases:
            if phrase in competitor_text:
                common.append(phrase.title())
        
        return common[:10]
    
    def _generate_differentiation_suggestions(
        self,
        unique_angles: List[str],
        common_angles: List[str],
        competitor_angles: List[str]
    ) -> List[str]:
        """Generate suggestions for content differentiation."""
        suggestions = []
        
        if len(common_angles) > len(unique_angles):
            suggestions.append(
                "Consider adding more unique perspectives - high overlap with competitors"
            )
        
        # Check for missing angle types
        competitor_text = " ".join(competitor_angles).lower()
        
        if "case study" not in competitor_text:
            suggestions.append("Add case studies - not commonly covered by competitors")
        
        if "expert interview" not in competitor_text:
            suggestions.append("Include expert interviews for authority")
        
        if "data" not in competitor_text and "statistics" not in competitor_text:
            suggestions.append("Add original data or statistics to stand out")
        
        if "step by step" not in competitor_text:
            suggestions.append("Create detailed step-by-step guides")
        
        if not suggestions:
            suggestions.append("Content has good differentiation potential")
        
        return suggestions[:5]
    
    def analyze(
        self,
        content: str,
        topic: str,
        competitor_content: Optional[List[str]] = None
    ) -> AutomatorResult:
        """
        Analyze content uniqueness and angles.
        
        Args:
            content: The content to analyze
            topic: The main topic/keyword
            competitor_content: Optional list of competitor content snippets
        
        Returns:
            AutomatorResult with uniqueness analysis
        """
        self.logger.info(f"Analyzing content angles for topic: {topic}")
        
        # Extract key phrases from our content
        content_phrases = self._extract_key_phrases(content)
        
        # Get competitor data
        competitor_angles = []
        
        if competitor_content:
            # Use provided competitor content
            for cc in competitor_content:
                angles = self._extract_key_phrases(cc)
                competitor_angles.extend(angles)
        else:
            # Search for competitor content
            search_results = self._search_competitor_content(topic)
            competitor_angles = self._extract_angles_from_results(search_results)
        
        # Calculate metrics
        uniqueness_score = self._calculate_uniqueness(content_phrases, competitor_angles)
        unique_angles = self._identify_unique_angles(content_phrases, competitor_angles)
        common_angles = self._identify_common_angles(content_phrases, competitor_angles)
        suggestions = self._generate_differentiation_suggestions(
            unique_angles, common_angles, competitor_angles
        )
        
        result_data = {
            "uniqueness_score": uniqueness_score,
            "unique_angles": unique_angles,
            "common_angles": common_angles,
            "differentiation_suggestions": suggestions
        }
        
        return AutomatorResult(
            success=True,
            data=result_data,
            metadata={
                "topic": topic,
                "content_phrases_analyzed": len(content_phrases),
                "competitor_angles_found": len(competitor_angles)
            }
        )
