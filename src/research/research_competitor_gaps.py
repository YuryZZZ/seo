"""
Competitor Gaps Research Module
Identifies content opportunities competitors are missing.
"""
from typing import Dict, Any, List
from dataclasses import dataclass
from .base import BaseResearcher, ResearchResult

@dataclass
class CompetitorGapSignals:
    total_gaps_found: int
    keyword_gaps: List[str]
    content_gaps: List[str]
    entity_gaps: List[str]
    question_gaps: List[str]
    opportunity_score: float
    top_competitors_analyzed: int

class CompetitorGapsResearcher(BaseResearcher):
    topic = "competitor_gaps"
    
    def run(self, row: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        """Analyze competitor content gaps."""
        
        competitors = row.get("competitor_data", [])
        our_keywords = set(row.get("target_keywords", []))
        our_entities = set(row.get("entities", []))
        
        keyword_gaps = []
        content_gaps = []
        entity_gaps = []
        question_gaps = []
        
        # Analyze each competitor
        for comp in competitors:
            # Keyword gaps - keywords competitors rank for but we don't
            comp_keywords = set(comp.get("keywords", []))
            keyword_gaps.extend(list(comp_keywords - our_keywords))
            
            # Content gaps - topics competitors cover
            comp_topics = comp.get("topics_covered", [])
            for topic in comp_topics:
                if topic not in row.get("topics_covered", []):
                    content_gaps.append(topic)
            
            # Entity gaps
            comp_entities = set(comp.get("entities", []))
            entity_gaps.extend(list(comp_entities - our_entities))
            
            # Question gaps - PAA questions competitors answer
            comp_questions = comp.get("paa_questions_answered", [])
            for q in comp_questions:
                if q not in row.get("paa_questions_answered", []):
                    question_gaps.append(q)
        
        # Deduplicate
        keyword_gaps = list(set(keyword_gaps))[:20]
        content_gaps = list(set(content_gaps))[:15]
        entity_gaps = list(set(entity_gaps))[:10]
        question_gaps = list(set(question_gaps))[:10]
        
        total_gaps = len(keyword_gaps) + len(content_gaps) + len(entity_gaps) + len(question_gaps)
        
        # Calculate opportunity score
        opportunity = min(1.0, total_gaps / 50)  # Max at 50 gaps
        
        signals = CompetitorGapSignals(
            total_gaps_found=total_gaps,
            keyword_gaps=keyword_gaps,
            content_gaps=content_gaps,
            entity_gaps=entity_gaps,
            question_gaps=question_gaps,
            opportunity_score=round(opportunity, 2),
            top_competitors_analyzed=len(competitors)
        )
        
        recommendations = self._generate_recommendations(signals)
        
        return ResearchResult(
            topic=self.topic,
            status="analyzed",
            signals=signals.__dict__,
            recommendations=recommendations,
            sources=[{"type": "competitor_analysis", "competitors": len(competitors)}]
        ).to_dict()
    
    def _generate_recommendations(self, signals: CompetitorGapSignals) -> List[str]:
        recs = []
        if signals.keyword_gaps:
            recs.append(f"Target {len(signals.keyword_gaps)} keyword opportunities competitors rank for")
        if signals.content_gaps:
            recs.append(f"Expand content to cover {len(signals.content_gaps)} missing topics")
        if signals.entity_gaps:
            recs.append(f"Include {len(signals.entity_gaps)} missing entities for better topical coverage")
        if signals.question_gaps:
            recs.append(f"Answer {len(signals.question_gaps)} PAA questions competitors address")
        if signals.opportunity_score > 0.5:
            recs.append("High opportunity - prioritize gap content creation")
        return recs
