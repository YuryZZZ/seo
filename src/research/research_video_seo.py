"""
Video SEO Research Module
Research on YouTube algorithm, video captions, and video optimization for 2025-2026.
"""
from typing import Dict, Any, List
from dataclasses import dataclass

@dataclass
class VideoSEOMetrics:
    """Video SEO performance metrics"""
    caption_coverage: float  # 93.7% for top 3
    average_retention: float  # 23.7% average
    ctr: float  # 4-6% average, 10%+ excellent
    watch_time_minutes: float
    engagement_velocity: float

class VideoSEOResearcher:
    """
    Research module for Video SEO optimization.
    
    Key Statistics (2025):
    - 93.7% of top 3 videos have captions
    - 70% of views from recommendations (not search)
    - First 48 hours = make-or-break for engagement velocity
    - Shorts = separate algorithm (90B daily views)
    - Custom thumbnails used by 90% of top videos
    - MrBeast invests $10,000 per thumbnail
    """
    
    # Retention benchmarks by content type
    RETENTION_BENCHMARKS = {
        'educational_howto': 42.1,
        'entertainment': 31.5,
        'vlogs': 21.5,
        'average': 23.7
    }
    
    # CTR benchmarks
    CTR_BENCHMARKS = {
        'average': (4, 6),
        'good': (7, 10),
        'excellent': (10, 20)
    }
    
    def calculate_video_seo_score(self, video_data: Dict[str, Any]) -> Dict[str, Any]:
        """Calculate comprehensive Video SEO score"""
        score = 0.0
        factors = {}
        
        # Caption presence (critical - 93.7% of top videos)
        if video_data.get('has_captions'):
            score += 20.0
            factors['captions'] = True
        
        # Custom thumbnail (90% of top videos)
        if video_data.get('has_custom_thumbnail'):
            score += 15.0
            factors['custom_thumbnail'] = True
        
        # Retention rate
        retention = video_data.get('average_retention', 0)
        if retention >= 70:
            score += 25.0
        elif retention >= 50:
            score += 15.0
        elif retention >= 30:
            score += 10.0
        factors['retention'] = retention
        
        # CTR
        ctr = video_data.get('ctr', 0)
        if ctr >= 10:
            score += 20.0
        elif ctr >= 7:
            score += 15.0
        elif ctr >= 4:
            score += 10.0
        factors['ctr'] = ctr
        
        # VideoObject schema
        if video_data.get('has_video_schema'):
            score += 10.0
            factors['schema'] = True
        
        # Transcript available
        if video_data.get('has_transcript'):
            score += 10.0
            factors['transcript'] = True
        
        return {
            'video_seo_score': min(100.0, score),
            'factors': factors,
            'grade': self._grade_score(score)
        }
    
    def get_thumbnail_recommendations(self) -> List[str]:
        """Get thumbnail optimization recommendations"""
        return [
            "Use 1280x720px, 16:9 aspect ratio, ≤2MB",
            "Include faces with emotion (+20-30% CTR)",
            "Use high contrast colors (+20-30% CTR)",
            "Add text overlay (title/hook)",
            "Maintain consistent branding (+15% retention)",
            "Test multiple variants"
        ]
    
    def get_caption_optimization_tips(self) -> List[str]:
        """Get caption/transcript optimization tips"""
        return [
            "Upload custom SRT files (not auto-generated)",
            "Say keywords within first 30 seconds",
            "Add timestamps (+64% engagement)",
            "Include multi-language subtitles for global reach",
            "Transcript pages get 6.26% more traffic",
            "Captions boost search impressions 20-30%"
        ]
    
    def calculate_engagement_velocity(self, views_48h: int, total_views: int) -> float:
        """Calculate engagement velocity score (first 48 hours critical)"""
        if total_views == 0:
            return 0.0
        
        velocity_ratio = views_48h / total_views
        
        if velocity_ratio >= 0.5:
            return 100.0  # Excellent - half views in 48h
        elif velocity_ratio >= 0.3:
            return 75.0
        elif velocity_ratio >= 0.2:
            return 50.0
        else:
            return 25.0
    
    def _grade_score(self, score: float) -> str:
        if score >= 90:
            return 'A+'
        elif score >= 80:
            return 'A'
        elif score >= 70:
            return 'B'
        elif score >= 60:
            return 'C'
        else:
            return 'D'
    
    def get_video_schema_template(self) -> Dict[str, Any]:
        """Get VideoObject JSON-LD template"""
        return {
            "@context": "https://schema.org",
            "@type": "VideoObject",
            "name": "Video Title",
            "description": "Video description (160+ chars recommended)",
            "thumbnailUrl": "https://example.com/thumbnail.jpg",
            "uploadDate": "2025-01-15T00:00:00+00:00",
            "duration": "PT10M30S",
            "contentUrl": "https://example.com/video.mp4",
            "embedUrl": "https://www.youtube.com/embed/VIDEO_ID",
            "transcript": "Full video transcript here"
        }
