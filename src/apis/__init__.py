"""API integrations for SEO/GEO Framework."""

from .service_registry import (
    SERVICE_REGISTRY,
    BudgetLimitExceeded,
    ServiceBudgetManager,
    enforce_service_budget,
    estimate_service_cost,
    get_service_contract,
    reset_service_budget,
)

__all__ = [
    "BraveSearchAPI",
    "GLMSearchAPI",
    "GoogleAnalyticsAPI",
    "GoogleAnalyticsClient",
    "GoogleCustomSearchAPI",
    "GoogleSearchConsoleAPI",
    "PerplexitySearchAPI",
    "TavilySearchAPI",
    "YouTubeDataAPI",
    "SERVICE_REGISTRY",
    "ServiceBudgetManager",
    "BudgetLimitExceeded",
    "get_service_contract",
    "estimate_service_cost",
    "enforce_service_budget",
    "reset_service_budget",
]


def __getattr__(name):
    if name == "BraveSearchAPI":
        from .brave_search import BraveSearchAPI

        return BraveSearchAPI
    if name == "GLMSearchAPI":
        from .glm_search import GLMSearchAPI

        return GLMSearchAPI
    if name in ("GoogleAnalyticsAPI", "GoogleAnalyticsClient"):
        from .google_analytics import GoogleAnalyticsClient

        return GoogleAnalyticsClient
    if name == "GoogleCustomSearchAPI":
        from .google_custom_search import GoogleCustomSearchAPI

        return GoogleCustomSearchAPI
    if name == "GoogleSearchConsoleAPI":
        from .google_search_console import GoogleSearchConsoleAPI

        return GoogleSearchConsoleAPI
    if name == "PerplexitySearchAPI":
        from .perplexity_search import PerplexitySearchAPI

        return PerplexitySearchAPI
    if name == "TavilySearchAPI":
        from .tavily_search import TavilySearchAPI

        return TavilySearchAPI
    if name == "YouTubeDataAPI":
        from .youtube import YouTubeDataAPI

        return YouTubeDataAPI
    raise AttributeError(name)
