"""
Google AI Overviews Research Module
Research on optimizing content for Google AI Overviews (43% of queries as of March 2025)
"""

from typing import Dict, Any, List
from dataclasses import dataclass

@dataclass
class AIOverviewInsight:
    """AI Overview research insight"""
    metric: str
    value: float
    source: str
    date: str

class GoogleAIOverviewsResearcher:
    """
    Research module for Google AI Overviews optimization.
    
    Key Statistics (2025):
    - 43% of search queries show AI Overviews
    - Top 5 organic results cited 89% of the time
    - FAQPage schema 2.3x more likely to be cited
    - 36% more likely in AI summaries with comprehensive schema
    """
    
    def __init__(self):
        self.insights: List[AIOverviewInsight] = []
        self._load_research()
    
    def _load_research(self):
        """Load research insights"""
        self.insights = [
            AIOverviewInsight("ai_overview_coverage", 43.0, "Google Internal", "2025-03"),
            AIOverviewInsight("top5_citation_rate", 89.0, "SERP Analysis", "2025-02"),
            AIOverviewInsight("faqpage_citation_multiplier", 2.3, "Schema Study", "2025-01"),
            AIOverviewInsight("schema_ai_summary_boost", 36.0, "HTTP Archive", "2025-01"),
            AIOverviewInsight("llm_training_jsonld_rate", 41.0, "AI Training Study", "2024-12"),
        ]
    
    def calculate_ai_overview_eligibility(self, content: Dict[str, Any]) -> float:
        """
        Calculate AI Overview eligibility score (0-100).
        
        Factors:
        - Schema completeness (25%)
        - E-E-A-T signals (25%)
        - Content depth (20%)
        - Citation worthiness (15%)
        - Technical optimization (15%)
        """
        score = 0.0
        
        # Schema completeness
        schema_score = self._evaluate_schema(content.get('schema_markup', {}))
        score += schema_score * 0.25
        
        # E-E-A-T signals
        eeat_score = content.get('e_e_a_t_score', 0)
        score += eeat_score * 0.25
        
        # Content depth
        depth_score = self._evaluate_depth(content.get('word_count', 0))
        score += depth_score * 0.20
        
        # Citation worthiness
        citation_score = self._evaluate_citation_worthiness(content)
        score += citation_score * 0.15
        
        # Technical optimization
        tech_score = content.get('page_experience_score', 0)
        score += tech_score * 0.15
        
        return min(100.0, score)
    
    def _evaluate_schema(self, schema: Dict) -> float:
        """Evaluate schema completeness for AI Overview eligibility"""
        if not schema:
            return 0.0
        
        score = 50.0  # Base score for having schema
        
        # Bonus for FAQPage schema
        if 'FAQPage' in str(schema):
            score += 23.0
        
        # Bonus for Article schema
        if 'Article' in str(schema):
            score += 10.0
        
        # Bonus for Person/Organization schema
        if 'Person' in str(schema) or 'Organization' in str(schema):
            score += 10.0
        
        return min(100.0, score)
    
    def _evaluate_depth(self, word_count: int) -> float:
        """Evaluate content depth based on word count"""
        if word_count >= 2000:
            return 100.0
        elif word_count >= 1500:
            return 85.0
        elif word_count >= 1000:
            return 70.0
        elif word_count >= 500:
            return 50.0
        else:
            return 25.0
    
    def _evaluate_citation_worthiness(self, content: Dict) -> float:
        """Evaluate how likely content is to be cited"""
        score = 50.0
        
        # Has unique data/research
        if content.get('information_gain_score', 0) > 70:
            score += 20.0
        
        # Has citations/references
        if len(content.get('external_links_out', [])) >= 3:
            score += 15.0
        
        # Has author credentials
        if content.get('author_bio'):
            score += 15.0
        
        return min(100.0, score)
    
    def get_optimization_recommendations(self, content: Dict) -> List[str]:
        """Get recommendations for improving AI Overview eligibility"""
        recommendations = []
        
        eligibility = self.calculate_ai_overview_eligibility(content)
        
        if eligibility < 50:
            recommendations.append("Add comprehensive JSON-LD schema markup")
            recommendations.append("Include FAQPage schema for Q&A content")
        
        if content.get('e_e_a_t_score', 0) < 70:
            recommendations.append("Strengthen E-E-A-T signals with author credentials")
            recommendations.append("Add trustworthiness indicators")
        
        if content.get('word_count', 0) < 1500:
            recommendations.append("Expand content depth to 1500+ words")
        
        if len(content.get('external_links_out', [])) < 3:
            recommendations.append("Add authoritative external citations")
        
        return recommendations
