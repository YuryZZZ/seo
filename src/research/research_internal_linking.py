"""
Internal Linking Research Module
Research on hub-spoke linking, anchor text optimization for 2025.
"""
from typing import Dict, Any, List
from dataclasses import dataclass

@dataclass
class LinkingMetrics:
    internal_links: int
    avg_depth: int
    orphan_pages: int
    hub_pages: int
    spoke_pages: int
    exact_match_anchors: float  # Should be <5%

class InternalLinkingResearcher:
    """
    Research module for Internal Linking Strategy.
    
    Key Statistics (2025):
    - 3-click max = 9x more traffic
    - 95% of pages should be at depth ≤ 3
    - Exact match anchor text <5% (penalty risk >10%)
    - Optimal hub-spoke: 8-12 clusters
    - Cornerstone content: 2.5K-4K words
    - Spoke content: 1.5K-2.5K words
    - Nofollow evaporates PageRank equity
    """
    
    ANCHOR_DISTRIBUTION_TARGET = {
        'branded': (40, 50),
        'naked_url': (15, 20),
        'generic': (15, 20),
        'partial_match': (10, 30),
        'exact_match': (0, 5)  # Max 5%
    }
    
    def calculate_link_health(self, metrics: LinkingMetrics) -> Dict[str, Any]:
        """Calculate internal linking health score"""
        score = 100.0
        issues = []
        
        # Check anchor text distribution
        exact = metrics.exact_match_anchors
        if exact > 10:
            score -= 30
            issues.append(f"Exact match anchors too high: {exact}% (max 5%)")
        elif exact > 5:
            score -= 15
            issues.append(f"Exact match anchors elevated: {exact}%")
        
        # Check depth
        if metrics.avg_depth > 3:
            score -= 20
            issues.append(f"Average depth too high: {metrics.avg_depth} (max 3)")
        
        # Check orphan pages
        if metrics.orphan_pages > 0:
            score -= 10 * metrics.orphan_pages
            issues.append(f"Orphan pages detected: {metrics.orphan_pages}")
        
        # Check hub-spoke balance
        if metrics.hub_pages > 0 and metrics.spoke_pages > 0:
            ratio = metrics.spoke_pages / metrics.hub_pages
            if ratio < 5 or ratio > 15:
                issues.append(f"Hub-spoke ratio off: {ratio} (target 8-12 spokes per hub)")
        
        return {
            'link_health_score': max(0, score),
            'issues': issues,
            'grade': 'A' if score >= 80 else 'B' if score >= 60 else 'C' if score >= 40 else 'F'
        }
    
    def get_linking_recommendations(self, page_authority: float, current_links: int) -> List[str]:
        """Get linking recommendations based on page authority"""
        recs = []
        
        if page_authority > 70:
            recs.extend([
                "Link to cornerstone content in first 500 words",
                "Distribute PageRank to orphan pages",
                "Use descriptive anchor text (not exact match)",
                "Create hub-spoke cluster around this page"
            ])
        elif page_authority > 40:
            recs.extend([
                "Get more internal links from high-authority pages",
                "Link to related content within same topic cluster",
                "Use partial match anchor text"
            ])
        else:
            recs.extend([
                "Build authority before extensive linking",
                "Focus on getting linked FROM high-authority pages",
                "Create quality content to attract natural links"
            ])
        
        return recs
    
    def calculate_pagerank_flow(self, from_pr: float, out_links: int, nofollow: bool) -> float:
        """Estimate PageRank flow to a page"""
        if nofollow:
            return 0.0  # Nofollow evaporates equity
        
        if out_links == 0:
            return 0.0
        
        # Simplified PageRank flow calculation
        damping = 0 - 0.15  # Standard damping factor
        flow = (from_pr * damping) / out_links
        
        return flow
