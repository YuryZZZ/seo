"""
Decay Predictor Module
Predicts content decay and recommends refresh timing.
"""
from typing import Dict, Any, List
from dataclasses import dataclass
from datetime import datetime, timedelta

@dataclass
class DecayPrediction:
    current_freshness_score: float
    decay_rate: float  # Monthly decay percentage
    predicted_traffic_loss_30d: float
    predicted_traffic_loss_90d: float
    recommended_refresh_date: str
    refresh_priority: str  # high, medium, low
    decay_signals: List[str]
    content_age_days: int

class DecayPredictor:
    """
    Predicts content decay based on multiple signals.
    
    Decay factors:
    - Content age
    - Traffic trends
    - SERP position changes
    - Competitor updates
    - Topic volatility
    """
    
    # Industry decay rates by content type
    DECAY_RATES = {
        "news": 0.30,      # 30% monthly decay
        "tech_tutorial": 0.08,
        "evergreen": 0.02,
        "product_review": 0.05,
        "statistical_data": 0.12,
        "opinion": 0.10,
        "default": 0.05
    }
    
    # Refresh priority thresholds
    PRIORITY_THRESHOLDS = {
        "high": 0.15,     # >15% monthly decay
        "medium": 0.08,   # 8-15% monthly decay
        "low": 0.08       # <8% monthly decay
    }
    
    def predict(self, content: Dict[str, Any], 
                traffic_history: List[Dict] = None) -> DecayPrediction:
        """Predict content decay and recommend refresh timing."""
        
        # Calculate content age
        published_date = content.get("published_date", "")
        content_age_days = self._calculate_age(published_date)
        
        # Get base decay rate by content type
        content_type = content.get("content_type", "default")
        base_decay = self.DECAY_RATES.get(content_type, self.DECAY_RATES["default"])
        
        # Calculate actual decay from traffic history
        actual_decay = self._calculate_actual_decay(traffic_history)
        
        # Use higher of base or actual decay
        decay_rate = max(base_decay, actual_decay)
        
        # Calculate freshness score (1.0 = fresh, 0.0 = stale)
        freshness = self._calculate_freshness(content_age_days, decay_rate)
        
        # Predict traffic loss
        current_traffic = content.get("monthly_traffic", 1000)
        loss_30d = current_traffic * (1 - (1 - decay_rate) ** 1)
        loss_90d = current_traffic * (1 - (1 - decay_rate) ** 3)
        
        # Determine refresh priority
        priority = self._determine_priority(decay_rate, freshness)
        
        # Calculate recommended refresh date
        refresh_date = self._calculate_refresh_date(content_age_days, decay_rate, priority)
        
        # Identify decay signals
        signals = self._identify_decay_signals(content, traffic_history)
        
        return DecayPrediction(
            current_freshness_score=round(freshness, 2),
            decay_rate=round(decay_rate, 4),
            predicted_traffic_loss_30d=round(loss_30d),
            predicted_traffic_loss_90d=round(loss_90d),
            recommended_refresh_date=refresh_date,
            refresh_priority=priority,
            decay_signals=signals,
            content_age_days=content_age_days
        )
    
    def _calculate_age(self, published_date: str) -> int:
        """Calculate content age in days."""
        if not published_date:
            return 365  # Default to 1 year
        try:
            pub = datetime.fromisoformat(published_date.replace("Z", "+00:00"))
            return (datetime.now(pub.tzinfo) - pub).days
        except:
            return 365
    
    def _calculate_actual_decay(self, traffic_history: List[Dict]) -> float:
        """Calculate decay rate from traffic history."""
        if not traffic_history or len(traffic_history) < 2:
            return 0.0
        
        # Compare last two months
        recent = traffic_history[-1].get("traffic", 0)
        previous = traffic_history[-2].get("traffic", 0)
        
        if previous == 0:
            return 0.0
        
        decay = (previous - recent) / previous
        return max(0, decay)
    
    def _calculate_freshness(self, age_days: int, decay_rate: float) -> float:
        """Calculate freshness score."""
        # Age factor (fresh content scores higher)
        age_factor = max(0, 1 - (age_days / 730))  # Decay over 2 years
        
        # Decay factor
        decay_factor = 1 - (decay_rate * 3)  # 3 months of decay
        
        return max(0, min(1, (age_factor + decay_factor) / 2))
    
    def _determine_priority(self, decay_rate: float, freshness: float) -> str:
        """Determine refresh priority."""
        if decay_rate >= self.PRIORITY_THRESHOLDS["high"] or freshness < 0.3:
            return "high"
        elif decay_rate >= self.PRIORITY_THRESHOLDS["medium"] or freshness < 0.5:
            return "medium"
        else:
            return "low"
    
    def _calculate_refresh_date(self, age_days: int, decay_rate: float, 
                                priority: str) -> str:
        """Calculate recommended refresh date."""
        if priority == "high":
            days_until_refresh = 7
        elif priority == "medium":
            days_until_refresh = 30
        else:
            days_until_refresh = 90
        
        refresh_date = datetime.now() + timedelta(days=days_until_refresh)
        return refresh_date.strftime("%Y-%m-%d")
    
    def _identify_decay_signals(self, content: Dict, 
                                traffic_history: List[Dict]) -> List[str]:
        """Identify signals indicating content decay."""
        signals = []
        
        # Check content age
        age_days = self._calculate_age(content.get("published_date", ""))
        if age_days > 365:
            signals.append(f"Content is {age_days} days old")
        elif age_days > 180:
            signals.append(f"Content is {age_days} days old - consider refresh")
        
        # Check for outdated statistics
        if content.get("has_statistics", False):
            stat_date = content.get("statistics_date", "")
            if stat_date:
                stat_age = self._calculate_age(stat_date)
                if stat_age > 180:
                    signals.append(f"Statistics are {stat_age} days old")
        
        # Check traffic trend
        if traffic_history and len(traffic_history) >= 3:
            recent_trend = sum(h.get("traffic", 0) for h in traffic_history[-3:])
            older_trend = sum(h.get("traffic", 0) for h in traffic_history[-6:-3])
            if older_trend > 0 and recent_trend < older_trend * 0.8:
                signals.append("Traffic declining over last 3 months")
        
        # Check competitor updates
        if content.get("competitor_updated_more_recently", False):
            signals.append("Competitors have fresher content")
        
        # Check SERP position decline
        pos_change = content.get("position_change_30d", 0)
        if pos_change < -5:
            signals.append(f"SERP position declined by {abs(pos_change)} positions")
        
        return signals
