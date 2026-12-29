"""
Backlink Analysis Research Module
Research on backlink quality, link building strategies for 2025.
"""
from typing import Dict, Any, List
from dataclasses import dataclass

@dataclass
class BacklinkMetrics:
    referring_domains: int
    total_backlinks: int
    do_follow_ratio: float
    anchor_text_variety: float
    domain_authority_avg: float
    toxic_links: int

class BacklinkAnalysisResearcher:
    """
    Research module for Backlink Analysis.
    
    Key Statistics (2025):
    - 35-85 referring domains for top-ranking pages
    - Link velocity: 5-20/month (new), 50-200/month (established)
    - Anchor distribution: 40-50% branded, ≤5% exact match
    - Top strategies: Digital PR, Guest posting, HARO
    - Toxic indicators: TF/CF <0.3, Spam Score >70%
    """
    
    ANCHOR_TARGETS = {
        'branded': (40, 50),
        'naked_url': (15, 20),
        'generic': (15, 20),
        'partial_match': (10, 30),
        'exact_match': (0, 5)
    }
    
    LINK_VELOCITY_TARGETS = {
        'new_site': (5, 20),  # 0-6 months
        'growing': (20, 50),  # 6-18 months
        'established': (50, 200)  # 18+ months
    }
    
    def calculate_backlink_health(self, metrics: BacklinkMetrics) -> Dict[str, Any]:
        """Calculate backlink profile health score"""
        score = 100.0
        issues = []
        
        # Check referring domains
        if metrics.referring_domains < 10:
            score -= 30
            issues.append("Too few referring domains")
        elif metrics.referring_domains < 35:
            score -= 15
            issues.append("Below optimal referring domains (target: 35+)")
        
        # Check dofollow ratio
        if metrics.do_follow_ratio < 0.7:
            score -= 20
            issues.append(f"Low dofollow ratio: {metrics.do_follow_ratio:.1%}")
        
        # Check toxic links
        if metrics.toxic_links > 0:
            score -= 10 * min(metrics.toxic_links, 5)
            issues.append(f"Toxic links detected: {metrics.toxic_links}")
        
        # Check domain authority
        if metrics.domain_authority_avg < 30:
            score -= 15
            issues.append("Low average domain authority")
        
        return {
            'backlink_health_score': max(0, score),
            'issues': issues,
            'grade': 'A' if score >= 80 else 'B' if score >= 60 else 'C'
        }
    
    def is_toxic_link(self, tf_cf_ratio: float, spam_score: float,
                       has_traffic: bool, indexed: bool) -> Dict[str, Any]:
        """Determine if a link is toxic"""
        toxic_indicators = []
        is_toxic = False
        
        if tf_cf_ratio < 0.3:
            toxic_indicators.append("Low TF/CF ratio")
            is_toxic = True
        
        if spam_score > 70:
            toxic_indicators.append("High spam score")
            is_toxic = True
        
        if not has_traffic:
            toxic_indicators.append("No organic traffic")
            is_toxic = True
        
        if not indexed:
            toxic_indicators.append("Not indexed by Google")
            is_toxic = True
        
        return {
            'is_toxic': is_toxic,
            'indicators': toxic_indicators,
            'recommendation': "Disavow" if is_toxic else "Keep"
        }
    
    def get_link_building_strategies(self, site_age: str) -> List[Dict[str, Any]]:
        """Get recommended link building strategies by site age"""
        strategies = {
            'new': [
                {'strategy': 'HARO/Expert Quotes', 'timeline': '1-4 weeks', 'impact': 'High'},
                {'strategy': 'Local Citations', 'timeline': '1-2 weeks', 'impact': 'Medium'},
                {'strategy': 'Guest Posting (DA 40+)', 'timeline': '2-4 weeks', 'impact': 'High'}
            ],
            'growing': [
                {'strategy': 'Digital PR', 'timeline': '2-6 months', 'impact': 'Very High'},
                {'strategy': 'Link Intent Content', 'timeline': 'Ongoing', 'impact': 'High'},
                {'strategy': 'Guest Posting', 'timeline': '2-4 weeks', 'impact': 'High'}
            ],
            'established': [
                {'strategy': 'Digital PR Campaigns', 'timeline': '2-6 months', 'impact': 'Very High'},
                {'strategy': 'Original Research', 'timeline': '1-3 months', 'impact': 'Very High'},
                {'strategy': 'Expert Roundups', 'timeline': '2-4 weeks', 'impact': 'High'}
            ]
        }
        
        return strategies.get(site_age, strategies['new'])
