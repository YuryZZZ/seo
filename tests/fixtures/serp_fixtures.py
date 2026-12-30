"""
SERP (Search Engine Results Page) Test Fixtures.

Provides fixtures for testing SERP-related functionality including:
- Individual search result entries
- Full SERP response pages
- SERP feature detection
- Ranking data and competitor analysis

Usage:
    def test_serp_analysis(google_serp_result):
        assert google_serp_result["position"] == 1
"""
import pytest
from datetime import datetime, timezone
from typing import Dict, List, Any, Optional


@pytest.fixture
def google_serp_result() -> Dict[str, Any]:
    """
    Standard Google SERP result entry.
    
    Returns:
        Dict with position, title, url, snippet, rich_snippet, and features.
    
    Example:
        >>> result = google_serp_result()
        >>> result["position"]
        1
    """
    return {
        "position": 1,
        "title": "Example Title - Complete Guide to SEO",
        "url": "https://example.com/seo-guide",
        "displayed_url": "example.com › seo-guide",
        "snippet": "Example snippet with comprehensive SEO information...",
        "rich_snippet": {
            "type": "featured",
            "rating": {"value": 4.8, "count": 1250},
            "price": None,
        },
        "features": {
            "knowledge_graph": True,
            "featured_snippet": False,
            "people_also_ask": True,
            "image_pack": False,
            "video_carousel": True,
            "local_pack": False,
        },
        "date": "2024-01-15",
        "cached_url": "https://webcache.googleusercontent.com/example",
    }


@pytest.fixture
def bing_serp_result() -> Dict[str, Any]:
    """
    Standard Bing SERP result entry.
    
    Returns:
        Dict with Bing-specific fields and structure.
    """
    return {
        "position": 2,
        "title": "Bing Example Result",
        "url": "https://example.com/bing-page",
        "displayed_url": "example.com/bing-page",
        "snippet": "Bing search result snippet...",
        "rich_snippet": {
            "type": "deep_links",
            "links": [
                {"title": "About Us", "url": "https://example.com/about"},
                {"title": "Products", "url": "https://example.com/products"},
            ],
        },
        "features": {
            "entity_info": True,
            "related_searches": True,
            "image_preview": False,
        },
    }


@pytest.fixture
def serp_response_page():
    """
    Factory fixture for creating SERP response pages.
    
    Args:
        keyword: The search keyword used.
        results_count: Number of results to generate (default 10).
        engine: Search engine name (default "google").
    
    Returns:
        Callable that generates SERP response data.
    
    Example:
        >>> page = serp_response_page("python seo", results_count=5)
        >>> len(page["results"])
        5
    """
    def _factory(
        keyword: str,
        results_count: int = 10,
        engine: str = "google",
        has_features: bool = True,
    ) -> Dict[str, Any]:
        results = []
        for i in range(1, results_count + 1):
            results.append({
                "position": i,
                "title": f"Result {i} for {keyword}",
                "url": f"https://example{i}.com/{keyword.replace(' ', '-')}",
                "snippet": f"Snippet for result {i} about {keyword}...",
                "rich_snippet": {"type": "standard"} if i > 3 else {"type": "featured"},
            })
        
        features = {}
        if has_features:
            features = {
                "featured_snippet": results_count >= 1,
                "people_also_ask": results_count >= 3,
                "image_pack": results_count >= 5,
                "video_carousel": results_count >= 7,
                "local_pack": False,
                "knowledge_panel": results_count >= 1,
                "related_searches": ["related keyword 1", "related keyword 2"],
            }
        
        return {
            "keyword": keyword,
            "engine": engine,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "results": results,
            "total": results_count,
            "features": features,
            "metadata": {
                "search_time_ms": 245,
                "location": "United States",
                "language": "en",
                "device": "desktop",
            },
        }
    
    return _factory


@pytest.fixture
def serp_feature_snapshot() -> Dict[str, Any]:
    """
    Complete SERP feature snapshot for a keyword.
    
    Returns:
        Dict with all detected SERP features and their properties.
    """
    return {
        "keyword": "best seo tools 2024",
        "snapshot_date": "2024-01-15T10:30:00Z",
        "features": {
            "featured_snippet": {
                "present": True,
                "type": "paragraph",
                "source_url": "https://example.com/seo-tools",
                "title": "Top 10 SEO Tools for 2024",
            },
            "people_also_ask": {
                "present": True,
                "questions": [
                    "What are the best free SEO tools?",
                    "How do I choose an SEO tool?",
                    "What is the most accurate SEO tool?",
                    "Are SEO tools worth it?",
                ],
            },
            "knowledge_panel": {
                "present": True,
                "entity_type": "Software",
                "title": "SEO Software",
            },
            "image_pack": {
                "present": True,
                "image_count": 6,
                "position": 4,
            },
            "video_carousel": {
                "present": True,
                "video_count": 4,
                "top_video": {
                    "title": "Best SEO Tools Review",
                    "duration": "12:45",
                    "source": "YouTube",
                },
            },
            "local_pack": {
                "present": False,
            },
            "shopping_results": {
                "present": True,
                "product_count": 5,
            },
            "twitter_carousel": {
                "present": False,
            },
            "top_stories": {
                "present": True,
                "story_count": 3,
            },
        },
        "organic_results_count": 10,
        "ads_count": 3,
    }


@pytest.fixture
def keyword_ranking_data() -> List[Dict[str, Any]]:
    """
    Historical keyword ranking data for trend analysis.
    
    Returns:
        List of ranking entries with dates and positions.
    """
    return [
        {
            "date": "2024-01-01",
            "position": 15,
            "url": "https://example.com/seo-guide",
            "impressions": 1250,
            "clicks": 45,
            "ctr": 0.036,
        },
        {
            "date": "2024-01-08",
            "position": 12,
            "url": "https://example.com/seo-guide",
            "impressions": 1580,
            "clicks": 72,
            "ctr": 0.046,
        },
        {
            "date": "2024-01-15",
            "position": 8,
            "url": "https://example.com/seo-guide",
            "impressions": 2100,
            "clicks": 126,
            "ctr": 0.060,
        },
        {
            "date": "2024-01-22",
            "position": 5,
            "url": "https://example.com/seo-guide",
            "impressions": 2850,
            "clicks": 199,
            "ctr": 0.070,
        },
        {
            "date": "2024-01-29",
            "position": 3,
            "url": "https://example.com/seo-guide",
            "impressions": 3400,
            "clicks": 306,
            "ctr": 0.090,
        },
    ]


@pytest.fixture
def competitor_serp_entry() -> Dict[str, Any]:
    """
    Competitor SERP entry with detailed analysis data.
    
    Returns:
        Dict with competitor information and SEO metrics.
    """
    return {
        "domain": "competitor.com",
        "url": "https://competitor.com/seo-article",
        "position": 2,
        "title": "Competitor SEO Article",
        "meta_description": "Learn SEO from the experts...",
        "metrics": {
            "domain_authority": 65,
            "page_authority": 55,
            "backlinks": 1250,
            "referring_domains": 245,
            "word_count": 2500,
            "keyword_density": 0.015,
        },
        "content_features": {
            "has_images": True,
            "image_count": 8,
            "has_video": True,
            "internal_links": 15,
            "external_links": 5,
            "has_schema": True,
            "schema_types": ["Article", "FAQPage"],
        },
        "on_page_score": 85,
        "technical_score": 92,
    }


@pytest.fixture
def serp_analysis_result() -> Dict[str, Any]:
    """
    Complete SERP analysis result with insights.
    
    Returns:
        Dict with full analysis including opportunities and recommendations.
    """
    return {
        "keyword": "seo best practices",
        "analysis_date": "2024-01-15T10:30:00Z",
        "difficulty_score": 68,
        "opportunity_score": 72,
        "intent": "informational",
        "serp_insights": {
            "avg_title_length": 52,
            "avg_meta_length": 148,
            "avg_word_count": 1850,
            "common_schema_types": ["Article", "FAQPage", "HowTo"],
            "avg_backlinks": 85,
        },
        "content_gaps": [
            {"topic": "mobile-first indexing", "frequency": 0},
            {"topic": "core web vitals optimization", "frequency": 2},
            {"topic": "ai content guidelines", "frequency": 1},
        ],
        "recommendations": [
            "Add FAQ schema to capture People Also Ask features",
            "Increase content length to 2000+ words",
            "Include video content for video carousel opportunity",
            "Optimize for featured snippet with clear definitions",
        ],
        "top_competitors": [
            {"domain": "moz.com", "position": 1, "strength": "high"},
            {"domain": "brave.com", "position": 3, "strength": "high"},
            {"domain": "perplexity.ai", "position": 5, "strength": "medium"},
        ],
    }


@pytest.fixture
def local_serp_result() -> Dict[str, Any]:
    """
    Local pack SERP result for location-based queries.
    
    Returns:
        Dict with local business information from local pack.
    """
    return {
        "position": 1,
        "type": "local_pack",
        "business_name": "Best SEO Agency NYC",
        "rating": 4.8,
        "review_count": 234,
        "address": "123 Main St, New York, NY 10001",
        "phone": "(212) 555-0123",
        "hours": "Mon-Fri: 9AM-6PM",
        "category": "Internet Marketing Service",
        "is_verified": True,
        "photos_count": 15,
        "coordinates": {"lat": 40.7128, "lng": -74.0060},
    }


@pytest.fixture
def serp_volatility_data() -> List[Dict[str, Any]]:
    """
    SERP volatility data for algorithm update detection.
    
    Returns:
        List of daily volatility scores.
    """
    return [
        {"date": "2024-01-10", "volatility_score": 3.2, "status": "normal"},
        {"date": "2024-01-11", "volatility_score": 4.1, "status": "normal"},
        {"date": "2024-01-12", "volatility_score": 7.8, "status": "high"},
        {"date": "2024-01-13", "volatility_score": 8.5, "status": "high"},
        {"date": "2024-01-14", "volatility_score": 6.2, "status": "elevated"},
        {"date": "2024-01-15", "volatility_score": 4.5, "status": "normal"},
    ]
