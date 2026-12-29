"""Mock implementations for external APIs and services.

This package provides mock classes for testing SEO/GEO framework
without making actual external API calls.
"""

from .serp_api_mock import MockSERPAPI
from .crawler_mock import MockWebCrawler
from .analytics_mock import MockGoogleAnalytics

__all__ = ['MockSERPAPI', 'MockWebCrawler', 'MockGoogleAnalytics']
