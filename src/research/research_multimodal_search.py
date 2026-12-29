"""
Multimodal Search Research Module
Analyzes optimization for image, video, and voice search.
"""
from typing import Dict, Any, List
from dataclasses import dataclass
from .base import BaseResearcher, ResearchResult

@dataclass
class MultimodalSearchSignals:
    image_search_optimized: bool
    video_search_optimized: bool
    voice_search_optimized: bool
    image_alt_coverage: float
    video_schema_present: bool
    speakable_schema_present: bool
    multimodal_score: float

class MultimodalSearchResearcher(BaseResearcher):
    topic = "multimodal_search"
    
    def run(self, row: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        """Analyze multimodal search optimization."""
        
        # Image search analysis
        images = row.get("images", [])
        images_with_alt = sum(1 for img in images if img.get("alt_text"))
        image_coverage = images_with_alt / len(images) if images else 0
        
        image_optimized = (
            image_coverage >= 0.9 and
            row.get("has_image_sitemap", False) and
            row.get("images_webp", False)
        )
        
        # Video search analysis
        video_optimized = (
            row.get("has_video", False) and
            row.get("has_video_schema", False) and
            row.get("has_video_transcript", False)
        )
        
        # Voice search analysis
        voice_optimized = (
            row.get("has_speakable_schema", False) and
            row.get("question_format_count", 0) >= 3 and
            row.get("avg_sentence_length", 25) <= 20
        )
        
        # Calculate overall score
        score = (
            (1.0 if image_optimized else image_coverage * 0.5) * 0.4 +
            (1.0 if video_optimized else 0.3) * 0.3 +
            (1.0 if voice_optimized else 0.3) * 0.3
        )
        
        signals = MultimodalSearchSignals(
            image_search_optimized=image_optimized,
            video_search_optimized=video_optimized,
            voice_search_optimized=voice_optimized,
            image_alt_coverage=round(image_coverage, 2),
            video_schema_present=row.get("has_video_schema", False),
            speakable_schema_present=row.get("has_speakable_schema", False),
            multimodal_score=round(score, 2)
        )
        
        recommendations = self._generate_recommendations(signals)
        
        return ResearchResult(
            topic=self.topic,
            status="analyzed",
            signals=signals.__dict__,
            recommendations=recommendations,
            sources=[{"type": "google_multimodal_guidelines", "version": "2025"}]
        ).to_dict()
    
    def _generate_recommendations(self, signals: MultimodalSearchSignals) -> List[str]:
        recs = []
        if signals.image_alt_coverage < 0.9:
            recs.append(f"Add alt text to remaining {int((1-signals.image_alt_coverage)*100)}% of images")
        if not signals.video_schema_present and signals.video_search_optimized:
            recs.append("Add VideoObject schema for video content")
        if not signals.speakable_schema_present:
            recs.append("Add Speakable schema for voice search optimization")
        if signals.multimodal_score < 0.7:
            recs.append("Improve multimodal content coverage for better search visibility")
        return recs
