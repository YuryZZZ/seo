"""
Local SEO Research Module
Research on Google Business Profile, NAP consistency, and local ranking factors for 2025-2026.
"""
from typing import Dict, Any, List
from dataclasses import dataclass

@dataclass
class LocalSEOMetrics:
    """Local SEO performance metrics"""
    gbp_optimization_score: float
    nap_consistency: float
    review_count: int
    review_rating: float
    local_backlinks: int

class LocalSEOResearcher:
    """
    Research module for Local SEO optimization.
    
    Key Statistics (2025):
    - GBP signals = 32% of local ranking factors
    - 93% more actions for top 3 local pack positions
    - 520% more calls with 100+ GBP images
    - 47 average reviews for top-ranking businesses
    - 4.5★ minimum rating benchmark
    - 46% of searches have local intent
    - 149 total ranking factors Google evaluates
    """
    
    # Ranking factor weights
    RANKING_WEIGHTS = {
        'prominence': 0.60,
        'relevance': 0.25,
        'proximity': 0.15
    }
    
    # Local pack factor weights
    LOCAL_PACK_WEIGHTS = {
        'gbp_signals': 0.32,
        'on_page': 0.36,
        'link_signals': 0.26,
        'review_signals': 0.16,
        'behavioral': 0.09
    }
    
    def calculate_local_seo_score(self, business_data: Dict[str, Any]) -> Dict[str, Any]:
        """Calculate comprehensive Local SEO score"""
        score = 0.0
        factors = {}
        
        # GBP optimization
        gbp_score = self._calculate_gbp_score(business_data)
        score += gbp_score * 0.35
        factors['gbp_score'] = gbp_score
        
        # NAP consistency
        nap_score = business_data.get('nap_consistency_score', 0)
        score += nap_score * 0.25
        factors['nap_consistency'] = nap_score
        
        # Reviews
        review_count = business_data.get('review_count', 0)
        review_rating = business_data.get('review_rating', 0)
        review_score = self._calculate_review_score(review_count, review_rating)
        score += review_score * 0.20
        factors['review_score'] = review_score
        
        # Local backlinks
        local_links = business_data.get('local_backlink_count', 0)
        link_score = min(100, local_links * 2)
        score += link_score * 0.20
        factors['local_link_score'] = link_score
        
        return {
            'local_seo_score': round(score, 2),
            'factors': factors,
            'local_pack_eligible': self._check_local_pack_eligible(business_data),
            'recommendations': self._get_recommendations(score, factors)
        }
    
    def _calculate_gbp_score(self, data: Dict) -> float:
        """Calculate GBP optimization score"""
        score = 0.0
        
        if data.get('gbp_claimed'):
            score += 15.0
        if data.get('gbp_category_primary'):
            score += 15.0
        if data.get('gbp_photos_count', 0) >= 100:
            score += 20.0
        elif data.get('gbp_photos_count', 0) >= 50:
            score += 15.0
        if data.get('gbp_posts_weekly'):
            score += 15.0
        if data.get('gbp_hours_current'):
            score += 10.0
        if data.get('gbp_qa_populated'):
            score += 10.0
        if data.get('gbp_description_filled'):
            score += 15.0
        
        return min(100.0, score)
    
    def _calculate_review_score(self, count: int, rating: float) -> float:
        """Calculate review score based on count and rating"""
        score = 0.0
        
        # Count score (target: 47 for top ranking)
        if count >= 100:
            score += 40.0
        elif count >= 47:
            score += 30.0
        elif count >= 25:
            score += 20.0
        elif count >= 10:
            score += 10.0
        
        # Rating score (target: 4.5+)
        if rating >= 4.8:
            score += 40.0
        elif rating >= 4.5:
            score += 30.0
        elif rating >= 4.0:
            score += 20.0
        elif rating >= 3.5:
            score += 10.0
        
        return min(100.0, score)
    
    def _check_local_pack_eligible(self, data: Dict) -> bool:
        """Check if business is eligible for local pack"""
        return (
            data.get('gbp_claimed', False) and
            data.get('gbp_category_primary') and
            data.get('nap_consistency_score', 0) >= 70 and
            data.get('review_count', 0) >= 5
        )
    
    def _get_recommendations(self, score: float, factors: Dict) -> List[str]:
        """Get optimization recommendations"""
        recs = []
        
        if factors.get('gbp_score', 0) < 70:
            recs.append("Optimize GBP: Add 100+ photos, post weekly, complete all fields")
        if factors.get('nap_consistency', 0) < 90:
            recs.append("Fix NAP inconsistencies across all citations")
        if factors.get('review_score', 0) < 60:
            recs.append("Increase review count to 47+ and maintain 4.5+ rating")
        if factors.get('local_link_score', 0) < 50:
            recs.append("Build local backlinks from chambers, news sites, partners")
        
        return recs
    
    def get_gbp_optimization_checklist(self) -> List[str]:
        """Get GBP optimization checklist"""
        return [
            "Claim and verify GBP listing",
            "Select most specific primary category",
            "Complete all business information",
            "Upload 100+ high-quality photos",
            "Post updates weekly (hyperlocal content)",
            "Respond to all reviews within 24 hours",
            "Keep hours and information current",
            "Populate Q&A section",
            "Add products/services",
            "Enable messaging"
        ]
    
    def get_nap_requirements(self) -> Dict[str, str]:
        """Get NAP consistency requirements"""
        return {
            'display_locations': "Contact page, Footer, About page, Location pages",
            'format': "Identical format across ALL platforms",
            'schema': "Implement LocalBusiness schema markup",
            'tools': "Use Moz Local, BrightLocal, or Yext for management",
            'audit_frequency': "Quarterly audit recommended"
        }
