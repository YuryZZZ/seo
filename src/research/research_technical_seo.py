"""
Technical SEO Research Module
Analyzes technical SEO factors and site health.
"""
from typing import Dict, Any, List
from dataclasses import dataclass
from .base import BaseResearcher, ResearchResult

@dataclass
class TechnicalSEOSignals:
    https_enabled: bool
    mobile_friendly: bool
    page_speed_score: int
    core_web_vitals_pass: bool
    has_sitemap: bool
    has_robots_txt: bool
    canonicalized: bool
    structured_data_valid: bool
    indexability_score: float
    technical_seo_score: float

class TechnicalSEOResearcher(BaseResearcher):
    topic = "technical_seo"
    
    # Technical SEO factor weights
    FACTOR_WEIGHTS = {
        "https": 15,
        "mobile_friendly": 15,
        "page_speed": 20,
        "core_web_vitals": 20,
        "sitemap": 10,
        "robots_txt": 5,
        "canonical": 10,
        "structured_data": 5
    }
    
    def run(self, row: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        """Analyze technical SEO factors."""
        
        url = row.get("canonical_url", "")
        
        # Check each factor
        https = url.startswith("https")
        mobile = row.get("is_mobile_friendly", False)
        speed = row.get("page_speed_score", 0)
        cwv = row.get("core_web_vitals_pass", False)
        sitemap = row.get("has_sitemap", False)
        robots = row.get("has_robots_txt", False)
        canonical = row.get("has_canonical", False)
        schema = row.get("schema_valid", False)
        
        # Calculate scores
        score = 0
        if https:
            score += self.FACTOR_WEIGHTS["https"]
        if mobile:
            score += self.FACTOR_WEIGHTS["mobile_friendly"]
        score += int(speed / 100 * self.FACTOR_WEIGHTS["page_speed"])
        if cwv:
            score += self.FACTOR_WEIGHTS["core_web_vitals"]
        if sitemap:
            score += self.FACTOR_WEIGHTS["sitemap"]
        if robots:
            score += self.FACTOR_WEIGHTS["robots_txt"]
        if canonical:
            score += self.FACTOR_WEIGHTS["canonical"]
        if schema:
            score += self.FACTOR_WEIGHTS["structured_data"]
        
        # Indexability score
        indexability = self._calculate_indexability(row)
        
        signals = TechnicalSEOSignals(
            https_enabled=https,
            mobile_friendly=mobile,
            page_speed_score=speed,
            core_web_vitals_pass=cwv,
            has_sitemap=sitemap,
            has_robots_txt=robots,
            canonicalized=canonical,
            structured_data_valid=schema,
            indexability_score=round(indexability, 2),
            technical_seo_score=round(score / 100, 2)
        )
        
        recommendations = self._generate_recommendations(signals)
        
        return ResearchResult(
            topic=self.topic,
            status="analyzed",
            signals=signals.__dict__,
            recommendations=recommendations,
            sources=[{"type": "technical_seo_audit", "url": url}]
        ).to_dict()
    
    def _calculate_indexability(self, row: Dict) -> float:
        """Calculate how easily the page can be indexed."""
        score = 1.0
        
        # Deduct for indexability issues
        if row.get("meta_robots_noindex", False):
            score -= 0.5
        if row.get("canonical_to_other", False):
            score -= 0.3
        if row.get("blocked_by_robots", False):
            score -= 0.5
        if row.get("has_redirect_chain", False):
            score -= 0.1
        if row.get("has_duplicate_content", False):
            score -= 0.2
        
        return max(0, score)
    
    def _generate_recommendations(self, signals: TechnicalSEOSignals) -> List[str]:
        recs = []
        
        if not signals.https_enabled:
            recs.append("Migrate to HTTPS for security and ranking boost")
        
        if not signals.mobile_friendly:
            recs.append("Implement responsive design for mobile-friendliness")
        
        if signals.page_speed_score < 90:
            recs.append(f"Improve page speed score from {signals.page_speed_score} to 90+")
        
        if not signals.core_web_vitals_pass:
            recs.append("Fix Core Web Vitals: optimize LCP, CLS, and INP")
        
        if not signals.has_sitemap:
            recs.append("Create and submit XML sitemap")
        
        if not signals.has_robots_txt:
            recs.append("Add robots.txt file")
        
        if not signals.canonicalized:
            recs.append("Add canonical URL to prevent duplicate content")
        
        if not signals.structured_data_valid:
            recs.append("Fix structured data validation errors")
        
        if signals.indexability_score < 1.0:
            recs.append(f"Fix indexability issues (current score: {signals.indexability_score})")
        
        return recs
