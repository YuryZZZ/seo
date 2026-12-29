"""
Content Freshness Research Module
Research on content decay, refresh signals, and freshness optimization for 2025-2026.
"""
from typing import Dict, Any, List
from dataclasses import dataclass
from datetime import datetime, timedelta

@dataclass
class FreshnessMetrics:
    days_since_update: int
    traffic_trend: str  # 'growing', 'stable', 'declining'
    position_change: int
    last_significant_update: str

class ContentFreshnessResearcher:
    """
    Research module for Content Freshness Optimization.
    
    Key Statistics (2025):
    - Freshness ranking factor: 6% (up from <1%)
    - Traffic boost from refreshing: 106%
    - Position gain (annual update): +4.6 positions
    - Content lifespan before decay: 1 year 9 months
    - 12-18 month decay without updates: 30-40% traffic loss
    - ROI vs new content: 3-5x better
    """
    
    REFRESH_FREQUENCY = {
        'high_traffic': 90,  # days
        'cornerstone': 180,  # days
        'informational': 180,  # days
        'evergreen': 365  # days
    }
    
    DECAY_TIMELINE = {
        'warning': 90,  # 20%+ early decay
        'critical': 365,  # 30-40% decline
        'peak_traffic': 300  # ~10 months post-publication
    }
    
    def calculate_freshness_score(self, metrics: FreshnessMetrics) -> Dict[str, Any]:
        """Calculate content freshness score"""
        score = 100.0
        urgency = 'low'
        actions = []
        
        days = metrics.days_since_update
        
        if days > 365:
            score = 30.0
            urgency = 'critical'
            actions.append("URGENT: Content severely outdated - immediate refresh needed")
        elif days > 180:
            score = 50.0
            urgency = 'high'
            actions.append("HIGH: Content aging - schedule refresh within 30 days")
        elif days > 90:
            score = 70.0
            urgency = 'medium'
            actions.append("MEDIUM: Consider refreshing in next quarter")
        elif days > 60:
            score = 85.0
            urgency = 'low'
            actions.append("LOW: Monitor performance, refresh if declining")
        
        # Factor in traffic trend
        if metrics.traffic_trend == 'declining':
            score -= 20
            urgency = 'critical' if urgency != 'critical' else 'high'
        
        return {
            'freshness_score': score,
            'urgency': urgency,
            'recommended_actions': actions,
            'days_until_refresh': self._days_until_recommended_refresh(days)
        }
    
    def _days_until_recommended_refresh(self, days_since_update: int) -> int:
        """Calculate days until recommended refresh"""
        if days_since_update < 90:
            return 90 - days_since_update
        elif days_since_update < 180:
            return 180 - days_since_update
        else:
            return 0  # Refresh now
    
    def get_refresh_checklist(self) -> List[str]:
        """Get content refresh checklist"""
        return [
            "Update statistics with current data",
            "Add new examples or case studies",
            "Refresh screenshots and images",
            "Update internal links to newer content",
            "Add recent developments in the field",
            "Update author bio if credentials changed",
            "Check and fix broken external links",
            "Improve E-E-A-T signals if weak",
            "Add new FAQ entries if questions emerged",
            "Update meta description if needed"
        ]
    
    def calculate_refresh_roi(self, current_traffic: int, 
                               expected_boost: float = 1.06) -> Dict[str, Any]:
        """Calculate expected ROI from content refresh"""
        expected_traffic = int(current_traffic * expected_boost)
        traffic_gain = expected_traffic - current_traffic
        
        return {
            'current_monthly_traffic': current_traffic,
            'expected_monthly_traffic': expected_traffic,
            'traffic_gain': traffic_gain,
            'percentage_increase': round((expected_boost - 1) * 100, 1),
            'roi_multiple': 3.5  # Average 3-5x vs new content
        }
