"""
Traffic Predictor Module
Predicts organic traffic based on ranking and search volume.
"""
from typing import Dict, Any, List
from dataclasses import dataclass
from datetime import datetime, timedelta

@dataclass
class TrafficPrediction:
    current_monthly_traffic: int
    predicted_7day_traffic: int
    predicted_30day_traffic: int
    predicted_90day_traffic: int
    confidence: float
    growth_rate: float
    factors: Dict[str, float]

class TrafficPredictor:
    """
    Predicts organic traffic based on multiple factors.
    
    Uses:
    - CTR by position curves
    - Search volume data
    - Seasonality factors
    - Content decay rates
    """
    
    # CTR by position (2025 data)
    CTR_BY_POSITION = {
        1: 0.276, 2: 0.156, 3: 0.105, 4: 0.073, 5: 0.056,
        6: 0.043, 7: 0.035, 8: 0.029, 9: 0.025, 10: 0.022,
        11: 0.015, 12: 0.012, 13: 0.010, 14: 0.008, 15: 0.006,
        16: 0.005, 17: 0.004, 18: 0.003, 19: 0.003, 20: 0.002
    }
    
    def predict(self, content: Dict[str, Any], 
                search_volume: int = 1000,
                current_traffic: int = None) -> TrafficPrediction:
        """Predict organic traffic"""
        
        current_position = content.get('rank_position_current', 50)
        
        # Get current CTR
        current_ctr = self._get_ctr(current_position)
        
        # Calculate current traffic if not provided
        if current_traffic is None:
            current_traffic = int(search_volume * current_ctr * 30)
        
        # Predict position changes
        rank_7d = content.get('rank_prediction_7day', current_position)
        rank_30d = content.get('rank_prediction_30day', current_position)
        rank_90d = max(1, rank_30d - 2)  # Assume continued improvement
        
        # Calculate predicted CTRs
        ctr_7d = self._get_ctr(rank_7d)
        ctr_30d = self._get_ctr(rank_30d)
        ctr_90d = self._get_ctr(rank_90d)
        
        # Calculate predicted traffic
        traffic_7d = int(search_volume * ctr_7d * 7)
        traffic_30d = int(search_volume * ctr_30d * 30)
        traffic_90d = int(search_volume * ctr_90d * 90)
        
        # Calculate growth rate
        if current_traffic > 0:
            growth_rate = ((traffic_30d / 30) - (current_traffic / 30)) / (current_traffic / 30) * 100
        else:
            growth_rate = 100.0
        
        # Calculate confidence
        confidence = self._calculate_confidence(content)
        
        # Identify factors
        factors = {
            'current_position': current_position,
            'current_ctr': round(current_ctr * 100, 2),
            'search_volume': search_volume,
            'seasonality_factor': content.get('seasonal_trend_factor', 1.0)
        }
        
        return TrafficPrediction(
            current_monthly_traffic=current_traffic,
            predicted_7day_traffic=traffic_7d,
            predicted_30day_traffic=traffic_30d,
            predicted_90day_traffic=traffic_90d,
            confidence=confidence,
            growth_rate=round(growth_rate, 1),
            factors=factors
        )
    
    def _get_ctr(self, position: int) -> float:
        """Get CTR for position"""
        if position <= 20:
            return self.CTR_BY_POSITION.get(position, 0.002)
        elif position <= 50:
            return 0.001
        else:
            return 0.0005
    
    def _calculate_confidence(self, content: Dict) -> float:
        """Calculate prediction confidence"""
        confidence = 0.5
        
        if content.get('gsc_clicks'):
            confidence += 0.15
        if content.get('gsc_impressions'):
            confidence += 0.15
        if content.get('rank_position_current'):
            confidence += 0.10
        if content.get('rank_prediction_7day'):
            confidence += 0.05
        
        return min(0.95, confidence)
    
    def predict_with_seasonality(self, content: Dict, 
                                  search_volume: int,
                                  month: int) -> Dict[str, int]:
        """Predict traffic with seasonal adjustment"""
        
        # Seasonal factors by month (1-12)
        seasonal_factors = {
            1: 0.85, 2: 0.90, 3: 1.00, 4: 1.05,
            5: 1.10, 6: 1.05, 7: 0.95, 8: 0.90,
            9: 1.00, 10: 1.10, 11: 1.15, 12: 0.95
        }
        
        base_prediction = self.predict(content, search_volume)
        seasonal_factor = seasonal_factors.get(month, 1.0)
        
        return {
            'base_monthly': base_prediction.predicted_30day_traffic,
            'seasonal_adjusted': int(base_prediction.predicted_30day_traffic * seasonal_factor),
            'seasonal_factor': seasonal_factor
        }
