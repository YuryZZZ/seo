"""
Predictive Ranking Research Module
Analyzes factors that influence future ranking potential.
"""
from typing import Dict, Any, List
from dataclasses import dataclass
from .base import BaseResearcher, ResearchResult

@dataclass
class RankingPredictionSignals:
    current_position: int
    predicted_position_7d: int
    predicted_position_30d: int
    ranking_velocity: float
    competition_score: float
    content_quality_score: float
    technical_seo_score: float
    backlink_velocity: float

class PredictiveRankingResearcher(BaseResearcher):
    topic = "predictive_ranking"
    
    # Ranking factors weights (2025)
    RANKING_WEIGHTS = {
        "content_quality": 0.25,
        "technical_seo": 0.20,
        "backlinks": 0.20,
        "user_experience": 0.15,
        "freshness": 0.10,
        "entity_relevance": 0.10
    }
    
    def run(self, row: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        """Predict future ranking positions."""
        
        current_pos = row.get("rank_position_current", 50)
        
        # Calculate factor scores
        content_score = self._score_content(row)
        technical_score = self._score_technical(row)
        backlink_score = self._score_backlinks(row)
        ux_score = self._score_ux(row)
        freshness_score = self._score_freshness(row)
        entity_score = self._score_entity(row)
        
        # Weighted average
        weighted_score = (
            content_score * self.RANKING_WEIGHTS["content_quality"] +
            technical_score * self.RANKING_WEIGHTS["technical_seo"] +
            backlink_score * self.RANKING_WEIGHTS["backlinks"] +
            ux_score * self.RANKING_WEIGHTS["user_experience"] +
            freshness_score * self.RANKING_WEIGHTS["freshness"] +
            entity_score * self.RANKING_WEIGHTS["entity_relevance"]
        )
        
        # Predict positions
        velocity = self._calculate_velocity(current_pos, weighted_score)
        pred_7d = max(1, int(current_pos - (velocity * 7)))
        pred_30d = max(1, int(current_pos - (velocity * 30)))
        
        signals = RankingPredictionSignals(
            current_position=current_pos,
            predicted_position_7d=pred_7d,
            predicted_position_30d=pred_30d,
            ranking_velocity=velocity,
            competition_score=row.get("keyword_difficulty", 50) / 100,
            content_quality_score=content_score / 100,
            technical_seo_score=technical_score / 100,
            backlink_velocity=row.get("backlink_growth_rate", 0.0)
        )
        
        recommendations = self._generate_recommendations(signals)
        
        return ResearchResult(
            topic=self.topic,
            status="predicted",
            signals=signals.__dict__,
            recommendations=recommendations,
            sources=[{"type": "ranking_prediction_model", "version": "2025"}]
        ).to_dict()
    
    def _score_content(self, row: Dict) -> int:
        score = 50
        word_count = row.get("word_count", 0)
        if word_count >= 1500:
            score += 20
        elif word_count >= 1000:
            score += 10
        if row.get("has_bluf", False):
            score += 10
        if row.get("has_faq_schema", False):
            score += 10
        return min(100, score)
    
    def _score_technical(self, row: Dict) -> int:
        score = 50
        if row.get("is_https", True):
            score += 15
        if row.get("is_mobile_friendly", True):
            score += 15
        if row.get("page_speed_score", 0) >= 90:
            score += 20
        return min(100, score)
    
    def _score_backlinks(self, row: Dict) -> int:
        backlinks = row.get("backlinks_count", 0)
        return min(100, backlinks // 2)
    
    def _score_ux(self, row: Dict) -> int:
        score = 50
        cwv = row.get("core_web_vitals_pass", False)
        if cwv:
            score += 30
        bounce = row.get("bounce_rate", 50)
        score += int((100 - bounce) * 0.2)
        return min(100, score)
    
    def _score_freshness(self, row: Dict) -> int:
        import datetime
        updated = row.get("last_updated", "")
        if updated:
            try:
                days_old = (datetime.datetime.now() - datetime.datetime.fromisoformat(updated)).days
                if days_old < 30:
                    return 100
                elif days_old < 90:
                    return 80
                elif days_old < 180:
                    return 60
                else:
                    return 40
            except:
                pass
        return 50
    
    def _score_entity(self, row: Dict) -> int:
        entities = row.get("entity_count", 0)
        has_kg = row.get("has_knowledge_graph_entry", False)
        score = min(100, entities * 5)
        if has_kg:
            score = min(100, score + 30)
        return score
    
    def _calculate_velocity(self, current_pos: int, weighted_score: float) -> float:
        # Higher score = faster improvement
        base_velocity = (weighted_score - 50) / 100
        # Lower positions improve faster
        position_multiplier = min(2.0, current_pos / 20)
        return base_velocity * position_multiplier
    
    def _generate_recommendations(self, signals: RankingPredictionSignals) -> List[str]:
        recs = []
        if signals.content_quality_score < 0.7:
            recs.append("Improve content depth and add BLUF section")
        if signals.technical_seo_score < 0.7:
            recs.append("Fix technical SEO issues and improve page speed")
        if signals.ranking_velocity < 0:
            recs.append("Content may be decaying - consider refresh or update")
        return recs
