"""
Rank Predictor Module
Predicts search ranking positions using ML models.
"""
from typing import Dict, Any, List, Tuple
from dataclasses import dataclass
from datetime import datetime, timedelta
import math

@dataclass
class RankPrediction:
    current_position: int
    predicted_7day: int
    predicted_30day: int
    confidence: float
    trend: str  # 'rising', 'falling', 'stable'
    factors: Dict[str, float]

class RankPredictor:
    """Predicts search ranking positions"""
    
    def __init__(self):
        self.feature_weights = {
            'content_quality': 0.25,
            'technical_seo': 0.20,
            'backlinks': 0.20,
            'user_signals': 0.15,
            'freshness': 0.10,
            'competition': 0.10
        }
    
    def predict(self, content: Dict[str, Any], historical_data: List[Dict] = None) -> RankPrediction:
        """Predict ranking positions"""
        
        current_pos = content.get('rank_position_current', 50)
        
        # Calculate feature scores
        features = self._calculate_features(content)
        
        # Calculate predicted position change
        position_delta = self._calculate_position_delta(features)
        
        # 7-day prediction (smaller changes)
        predicted_7day = max(1, round(current_pos + position_delta * 0.3))
        
        # 30-day prediction (larger changes)
        predicted_30day = max(1, round(current_pos + position_delta * 0.7))
        
        # Calculate confidence based on data quality
        confidence = self._calculate_confidence(content, historical_data)
        
        # Determine trend
        if predicted_7day < current_pos:
            trend = 'rising'
        elif predicted_7day > current_pos:
            trend = 'falling'
        else:
            trend = 'stable'
        
        return RankPrediction(
            current_position=current_pos,
            predicted_7day=predicted_7day,
            predicted_30day=predicted_30day,
            confidence=confidence,
            trend=trend,
            factors=features
        )
    
    def _calculate_features(self, content: Dict) -> Dict[str, float]:
        """Calculate feature scores for prediction"""
        features = {}
        
        # Content quality (0-100)
        content_score = (
            content.get('e_e_a_t_score', 50) * 0.3 +
            content.get('information_gain_score', 50) * 0.3 +
            min(100, content.get('word_count', 0) / 20) * 0.2 +
            content.get('content_freshness_score', 50) * 0.2
        )
        features['content_quality'] = content_score
        
        # Technical SEO (0-100)
        tech_score = (
            content.get('page_experience_score', 50) * 0.4 +
            content.get('mobile_first_score', 50) * 0.3 +
            (100 if content.get('schema_markup') else 0) * 0.3
        )
        features['technical_seo'] = tech_score
        
        # Backlinks (0-100)
        backlink_score = content.get('local_backlink_diversity_score', 5) * 10
        features['backlinks'] = min(100, backlink_score)
        
        # User signals (0-100)
        ctr = content.get('gsc_ctr', 0)
        user_score = min(100, ctr * 10)  # Assume CTR is 0-10%
        features['user_signals'] = user_score
        
        # Freshness (0-100)
        freshness_score = content.get('content_freshness_score', 50)
        features['freshness'] = freshness_score
        
        # Competition (inverse - higher is better)
        competition = 100 - content.get('keyword_difficulty_score', 50)
        features['competition'] = competition
        
        return features
    
    def _calculate_position_delta(self, features: Dict[str, float]) -> float:
        """Calculate predicted position change (negative = improvement)"""
        delta = 0.0
        
        for feature, weight in self.feature_weights.items():
            score = features.get(feature, 50)
            # Score > 50 means improvement (negative delta)
            # Score < 50 means decline (positive delta)
            feature_delta = (50 - score) * weight * 0.5
            delta += feature_delta
        
        return delta
    
    def _calculate_confidence(self, content: Dict, historical: List[Dict]) -> float:
        """Calculate prediction confidence"""
        confidence = 0.5  # Base confidence
        
        # More data = higher confidence
        if content.get('gsc_clicks'):
            confidence += 0.1
        if content.get('gsc_impressions'):
            confidence += 0.1
        if content.get('rank_position_current'):
            confidence += 0.1
        if historical and len(historical) >= 7:
            confidence += 0.2
        
        return min(0.95, confidence)
    
    def get_traffic_forecast(self, prediction: RankPrediction, 
                             current_traffic: int) -> Dict[str, int]:
        """Forecast traffic based on ranking predictions"""
        
        # CTR by position (approximate)
        ctr_by_position = {
            1: 0.276, 2: 0.156, 3: 0.105, 4: 0.073, 5: 0.056,
            6: 0.043, 7: 0.035, 8: 0.029, 9: 0.025, 10: 0.022
        }
        
        def get_ctr(pos: int) -> float:
            if pos <= 10:
                return ctr_by_position.get(pos, 0.022)
            elif pos <= 20:
                return 0.01
            else:
                return 0.005
        
        current_ctr = get_ctr(prediction.current_position)
        predicted_7d_ctr = get_ctr(prediction.predicted_7day)
        predicted_30d_ctr = get_ctr(prediction.predicted_30day)
        
        # Calculate traffic changes
        if current_ctr > 0:
            traffic_7d = round(current_traffic * (predicted_7d_ctr / current_ctr))
            traffic_30d = round(current_traffic * (predicted_30d_ctr / current_ctr))
        else:
            traffic_7d = current_traffic
            traffic_30d = current_traffic
        
        return {
            'current_monthly': current_traffic,
            'predicted_7day_monthly': traffic_7d,
            'predicted_30day_monthly': traffic_30d,
            'change_7day_pct': round((traffic_7d - current_traffic) / max(1, current_traffic) * 100, 1),
            'change_30day_pct': round((traffic_30d - current_traffic) / max(1, current_traffic) * 100, 1)
        }
