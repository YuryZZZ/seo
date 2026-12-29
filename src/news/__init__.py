"""News SEO module for SEO/GEO Framework.

Provides Google News sitemap generation and headline analysis.
"""

from .sitemap_generator import NewsArticle, NewsSitemapGenerator
from .headline_analyzer import HeadlineAnalysis, HeadlineAnalyzer

__all__ = [
    "NewsArticle",
    "NewsSitemapGenerator",
    "HeadlineAnalysis",
    "HeadlineAnalyzer",
]
