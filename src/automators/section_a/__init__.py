"""
Section A: Foundation Automators (A1)
Core SEO automators for slug generation and keyword analysis.
"""

__all__ = []

try:
    from .slug_automator import SlugAutomator

    __all__.append("SlugAutomator")
except ImportError:
    pass

try:
    from .keyword_density_automator import KeywordDensityAutomator

    __all__.append("KeywordDensityAutomator")
except ImportError:
    pass
