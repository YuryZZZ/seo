"""
SERP Features Research Module
Analyzes search engine results page features and optimization opportunities.
"""
from typing import Dict, Any, List
from dataclasses import dataclass
from .base import BaseResearcher, ResearchResult

@dataclass
class SERPFeatureSignals:
    featured_snippet_opportunity: bool
    people_also_ask_count: int
    knowledge_panel_present: bool
    local_pack_present: bool
    image_pack_present: bool
    video_carousel_present: bool
    shopping_results_present: bool
    related_searches: List[str]
    serp_feature_score: float

class SERPFeaturesResearcher(BaseResearcher):
    topic = "serp_features"
    
    # SERP features and their values
    SERP_FEATURES = {
        "featured_snippet": 30,
        "people_also_ask": 15,
        "knowledge_panel": 10,
        "local_pack": 15,
        "image_pack": 10,
        "video_carousel": 10,
        "shopping_results": 5,
        "related_searches": 5
    }
    
    def run(self, row: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        """Analyze SERP features for the target keyword."""
        
        serp_data = row.get("serp_snapshot", {})
        
        # Check for each SERP feature
        featured_snippet = self._check_featured_snippet(serp_data)
        paa_count = len(serp_data.get("people_also_ask", []))
        knowledge_panel = serp_data.get("knowledge_panel", {}).get("present", False)
        local_pack = serp_data.get("local_pack", {}).get("present", False)
        image_pack = len(serp_data.get("image_results", [])) > 0
        video_carousel = len(serp_data.get("video_results", [])) > 0
        shopping = len(serp_data.get("shopping_results", [])) > 0
        related = serp_data.get("related_searches", [])
        
        # Calculate SERP feature score
        score = 0
        if featured_snippet:
            score += self.SERP_FEATURES["featured_snippet"]
        score += min(self.SERP_FEATURES["people_also_ask"], paa_count * 3)
        if knowledge_panel:
            score += self.SERP_FEATURES["knowledge_panel"]
        if local_pack:
            score += self.SERP_FEATURES["local_pack"]
        if image_pack:
            score += self.SERP_FEATURES["image_pack"]
        if video_carousel:
            score += self.SERP_FEATURES["video_carousel"]
        if shopping:
            score += self.SERP_FEATURES["shopping_results"]
        score += min(self.SERP_FEATURES["related_searches"], len(related))
        
        signals = SERPFeatureSignals(
            featured_snippet_opportunity=featured_snippet,
            people_also_ask_count=paa_count,
            knowledge_panel_present=knowledge_panel,
            local_pack_present=local_pack,
            image_pack_present=image_pack,
            video_carousel_present=video_carousel,
            shopping_results_present=shopping,
            related_searches=related[:10],
            serp_feature_score=round(score / 100, 2)
        )
        
        recommendations = self._generate_recommendations(signals, row)
        
        return ResearchResult(
            topic=self.topic,
            status="analyzed",
            signals=signals.__dict__,
            recommendations=recommendations,
            sources=[{"type": "serp_analysis", "keyword": row.get("focus_keyword", "")}]
        ).to_dict()
    
    def _check_featured_snippet(self, serp_data: Dict) -> bool:
        """Check if featured snippet opportunity exists."""
        snippet = serp_data.get("featured_snippet", {})
        if snippet.get("present", False):
            return True
        # Check if current content could win snippet
        if serp_data.get("snippet_type") in ["paragraph", "list", "table"]:
            return True
        return False
    
    def _generate_recommendations(self, signals: SERPFeatureSignals, row: Dict) -> List[str]:
        recs = []
        
        if signals.featured_snippet_opportunity:
            content_type = row.get("content_type", "article")
            if content_type == "how_to":
                recs.append("Structure as step-by-step guide with numbered list for featured snippet")
            else:
                recs.append("Add concise 40-60 word answer paragraph for featured snippet")
        
        if signals.people_also_ask_count > 0:
            recs.append(f"Create FAQ section answering {signals.people_also_ask_count} PAA questions")
        
        if signals.local_pack_present and not row.get("has_local_schema", False):
            recs.append("Add LocalBusiness schema to capture local pack")
        
        if signals.image_pack_present:
            recs.append("Optimize images with descriptive alt text for image pack inclusion")
        
        if signals.video_carousel_present and not row.get("has_video", False):
            recs.append("Add video content to compete in video carousel")
        
        if signals.related_searches:
            recs.append(f"Incorporate related searches: {', '.join(signals.related_searches[:5])}")
        
        return recs
