"""API module for SEO/GEO Framework.

Provides versioning and deprecation management.
"""
from src.api.base_client import BaseAPIClient
from src.api.rate_limiter import RateLimiter
from src.api.version import Version, VersionManager
from src.api.deprecation import DeprecationNotice, DeprecationManager
from src.api.perplexity_client import PerplexityClient
from src.api.google_search_client import GoogleSearchClient
from src.api.ahrefs_client import AhrefsClient

__all__ = [
    "BaseAPIClient",
    "RateLimiter",
    "Version",
    "VersionManager",
    "DeprecationNotice",
    "DeprecationManager",
    "PerplexityClient",
    "GoogleSearchClient",
    "AhrefsClient",
    "GoogleTrendsClient",
    "GoogleSheetsClient",
    "GoogleAnalyticsClient",
]


def __getattr__(name: str):
    if name == "GoogleTrendsClient":
        from src.google_integration.trends_client import GoogleTrendsClient
        return GoogleTrendsClient
    if name == "GoogleSheetsClient":
        from src.google_integration.sheets_client import GoogleSheetsClient
        return GoogleSheetsClient
    if name == "GoogleAnalyticsClient":
        from src.google_integration.analytics_client import GoogleAnalyticsClient
        return GoogleAnalyticsClient
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
