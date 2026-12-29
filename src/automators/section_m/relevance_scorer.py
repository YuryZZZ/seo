"""Relevance Scorer for Section M - Content relevance analysis."""

from typing import Dict, Any, List
import re
from dataclasses import dataclass, field

from ..base_automator import BaseAutomator, AutomatorResult


@dataclass
class RelevanceScore:
    """Detailed relevance scoring breakdown."""
    relevance_score: float  # 1-10 scale
    keyword_coverage: float  # 0-1 percentage
    topic_alignment: float  # 0-1 percentage
    matched_keywords: List[str] = field(default_factory=list)
    missing_keywords: List[str] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)


class RelevanceScorer(BaseAutomator):
    """
    Analyzes content relevance against a target query/topic.
    
    Provides scoring based on:
    - Keyword coverage (how many query terms appear in content)
    - Topic alignment (semantic relevance patterns)
    - Overall relevance score (weighted combination)
    """
    
    def __init__(self):
        super().__init__()
        self.field_name = "relevance_score"
        self.stop_words = {
            'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for',
            'of', 'with', 'by', 'from', 'as', 'is', 'was', 'are', 'were', 'been',
            'be', 'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would',
            'could', 'should', 'may', 'might', 'must', 'shall', 'can', 'need',
            'this', 'that', 'these', 'those', 'it', 'its', 'they', 'them', 'their'
        }
    
    def run(self, content: str = "", query: str = "", **kwargs) -> AutomatorResult:
        """
        Execute relevance scoring.
        
        Args:
            content: The content to analyze
            query: The target query/topic to compare against
            **kwargs: Additional parameters
            
        Returns:
            AutomatorResult with relevance analysis
        """
        if not content or not query:
            return AutomatorResult(
                success=False,
                field_name=self.field_name,
                value=None,
                metadata={"error": "Both content and query are required"}
            )
        
        try:
            score_data = self.score(content, query)
            return AutomatorResult(
                success=True,
                field_name=self.field_name,
                value=score_data.relevance_score,
                metadata={
                    "keyword_coverage": score_data.keyword_coverage,
                    "topic_alignment": score_data.topic_alignment,
                    "matched_keywords": score_data.matched_keywords,
                    "missing_keywords": score_data.missing_keywords,
                    "recommendations": score_data.recommendations
                }
            )
        except Exception as e:
            return AutomatorResult(
                success=False,
                field_name=self.field_name,
                value=None,
                metadata={"error": str(e)}
            )
    
    def score(self, content: str, query: str) -> RelevanceScore:
        """
        Calculate comprehensive relevance score.
        
        Args:
            content: The content to analyze
            query: The target query/topic
            
        Returns:
            RelevanceScore with detailed breakdown
        """
        # Extract keywords from query
        query_keywords = self._extract_keywords(query)
        
        # Extract keywords from content
        content_keywords = self._extract_keywords(content)
        content_lower = content.lower()
        
        # Calculate keyword coverage
        matched = []
        missing = []
        for kw in query_keywords:
            if kw in content_lower:
                matched.append(kw)
            else:
                missing.append(kw)
        
        keyword_coverage = len(matched) / len(query_keywords) if query_keywords else 0.0
        
        # Calculate topic alignment using phrase matching
        topic_alignment = self._calculate_topic_alignment(content, query)
        
        # Calculate overall relevance score (1-10 scale)
        # Weight: keyword_coverage 60%, topic_alignment 40%
        relevance_score = (
            keyword_coverage * 6.0 +  # Max 6 points
            topic_alignment * 4.0     # Max 4 points
        )
        
        # Generate recommendations
        recommendations = self._generate_recommendations(
            relevance_score, keyword_coverage, topic_alignment, missing
        )
        
        return RelevanceScore(
            relevance_score=round(relevance_score, 1),
            keyword_coverage=round(keyword_coverage, 3),
            topic_alignment=round(topic_alignment, 3),
            matched_keywords=matched,
            missing_keywords=missing,
            recommendations=recommendations
        )
    
    def _extract_keywords(self, text: str) -> List[str]:
        """Extract meaningful keywords from text."""
        # Remove punctuation and convert to lowercase
        text = re.sub(r'[^\w\s]', ' ', text.lower())
        words = text.split()
        
        # Filter out stop words and short words
        keywords = [
            word for word in words
            if word not in self.stop_words and len(word) > 2
        ]
        
        return list(set(keywords))
    
    def _calculate_topic_alignment(self, content: str, query: str) -> float:
        """Calculate semantic topic alignment score."""
        content_lower = content.lower()
        query_lower = query.lower()
        
        # Check for phrase presence (2-3 word combinations)
        query_words = query_lower.split()
        if len(query_words) < 2:
            return 1.0 if query_lower in content_lower else 0.0
        
        # Check for exact phrase match
        if query_lower in content_lower:
            return 1.0
        
        # Check for partial phrase matches
        phrase_matches = 0
        total_phrases = 0
        
        for i in range(len(query_words) - 1):
            phrase = f"{query_words[i]} {query_words[i+1]}"
            total_phrases += 1
            if phrase in content_lower:
                phrase_matches += 1
        
        # Also check for 3-word phrases
        for i in range(len(query_words) - 2):
            phrase = f"{query_words[i]} {query_words[i+1]} {query_words[i+2]}"
            if phrase in content_lower:
                phrase_matches += 0.5  # Bonus for longer phrase matches
        
        return min(1.0, phrase_matches / max(1, total_phrases))
    
    def _generate_recommendations(
        self, 
        relevance_score: float,
        keyword_coverage: float,
        topic_alignment: float,
        missing_keywords: List[str]
    ) -> List[str]:
        """Generate actionable recommendations."""
        recommendations = []
        
        if relevance_score < 5.0:
            recommendations.append(
                "Low relevance score. Consider rewriting content to better match the target query."
            )
        
        if keyword_coverage < 0.5:
            recommendations.append(
                f"Keyword coverage is low ({keyword_coverage:.0%}). "
                "Include more query terms naturally in the content."
            )
        
        if topic_alignment < 0.3:
            recommendations.append(
                "Topic alignment is weak. Use more phrases and combinations "
                "from the target query."
            )
        
        if missing_keywords:
            if len(missing_keywords) <= 5:
                recommendations.append(
                    f"Consider including these missing keywords: {', '.join(missing_keywords)}"
                )
            else:
                recommendations.append(
                    f"Missing {len(missing_keywords)} keywords from the query. "
                    "Review and include relevant terms."
                )
        
        if relevance_score >= 8.0:
            recommendations.append(
                "Excellent relevance! Content is well-aligned with the target query."
            )
        elif relevance_score >= 6.0:
            recommendations.append(
                "Good relevance score. Minor improvements could boost ranking potential."
            )
        
        return recommendations
