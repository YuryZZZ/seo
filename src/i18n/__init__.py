"""
Internationalization module for SEO/GEO Framework.
Provides hreflang generation, locale management, and multilingual SEO support.
"""

from .alternate_link import AlternateLink
from .hreflang_generator import HreflangGenerator

__all__ = ["AlternateLink", "HreflangGenerator"]
