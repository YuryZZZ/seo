"""
Core Web Vitals Research Module
Research on Google's Core Web Vitals 2.0 metrics (2025).
"""
from typing import Dict, Any, List
from dataclasses import dataclass

@dataclass
class CWVThresholds:
    """Core Web Vitals 2.0 thresholds"""
    metric: str
    good: float
    needs_improvement: float
    poor: float
    unit: str

class CoreWebVitalsResearcher:
    """
    Research module for Core Web Vitals 2.0.
    
    Key Statistics (2025):
    - INP replaced FID in March 2024
    - Only 55.7% of sites pass all three metrics
    - 1s delay = 7% conversion loss
    - LCP: 65% caused by images, 23% fonts, 12% CSS
    - CLS: 78% caused by images without dimensions
    """
    
    def __init__(self):
        self.thresholds = self._load_thresholds()
    
    def _load_thresholds(self) -> List[CWVThresholds]:
        return [
            CWVThresholds('LCP', 2500, 4000, 4000, 'ms'),
            CWVThresholds('INP', 200, 500, 500, 'ms'),
            CWVThresholds('CLS', 0.1, 0.25, 0.25, 'score'),
        ]
    
    def calculate_cwv_score(self, metrics: Dict[str, float]) -> Dict[str, Any]:
        """Calculate Core Web Vitals score from actual metrics"""
        scores = {}
        
        # LCP Score
        lcp = metrics.get('lcp', 9999)
        if lcp <= 2500:
            scores['lcp_score'] = 100
            scores['lcp_status'] = 'good'
        elif lcp <= 4000:
            scores['lcp_score'] = 50
            scores['lcp_status'] = 'needs_improvement'
        else:
            scores['lcp_score'] = 0
            scores['lcp_status'] = 'poor'
        
        # INP Score (replaces FID)
        inp = metrics.get('inp', 9999)
        if inp <= 200:
            scores['inp_score'] = 100
            scores['inp_status'] = 'good'
        elif inp <= 500:
            scores['inp_score'] = 50
            scores['inp_status'] = 'needs_improvement'
        else:
            scores['inp_score'] = 0
            scores['inp_status'] = 'poor'
        
        # CLS Score
        cls = metrics.get('cls', 999)
        if cls <= 0.1:
            scores['cls_score'] = 100
            scores['cls_status'] = 'good'
        elif cls <= 0.25:
            scores['cls_score'] = 50
            scores['cls_status'] = 'needs_improvement'
        else:
            scores['cls_score'] = 0
            scores['cls_status'] = 'poor'
        
        # Overall CWV Score
        scores['overall_cwv_score'] = (
            scores['lcp_score'] * 0.35 +
            scores['inp_score'] * 0.35 +
            scores['cls_score'] * 0.30
        )
        
        return scores
    
    def get_optimization_recommendations(self, metrics: Dict[str, float]) -> List[str]:
        """Get recommendations for improving Core Web Vitals"""
        recs = []
        
        lcp = metrics.get('lcp', 0)
        if lcp > 2500:
            recs.append("LCP: Optimize images (WebP, lazy loading, CDN)")
            recs.append("LCP: Preload critical fonts and CSS")
            recs.append("LCP: Use server-side rendering or static generation")
        
        inp = metrics.get('inp', 0)
        if inp > 200:
            recs.append("INP: Break up long JavaScript tasks (>50ms)")
            recs.append("INP: Use Web Workers for heavy computation")
            recs.append("INP: Optimize event handlers and reduce DOM complexity")
        
        cls = metrics.get('cls', 0)
        if cls > 0.1:
            recs.append("CLS: Add width/height attributes to images")
            recs.append("CLS: Reserve space for dynamic content")
            recs.append("CLS: Avoid inserting content above existing content")
        
        return recs
    
    def get_business_impact(self, cwv_score: float) -> Dict[str, Any]:
        """Calculate business impact of CWV performance"""
        impact = {
            'conversion_rate_change': 0,
            'bounce_rate_change': 0,
            'revenue_impact': 'neutral'
        }
        
        if cwv_score >= 90:
            impact['conversion_rate_change'] = '+8.4%'
            impact['bounce_rate_change'] = '-24%'
            impact['revenue_impact'] = 'positive'
        elif cwv_score >= 70:
            impact['conversion_rate_change'] = '+2.5%'
            impact['bounce_rate_change'] = '-10%'
            impact['revenue_impact'] = 'slightly_positive'
        elif cwv_score < 50:
            impact['conversion_rate_change'] = '-7%'
            impact['bounce_rate_change'] = '+32%'
            impact['revenue_impact'] = 'negative'
        
        return impact
