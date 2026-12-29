"""Section J: Content Freshness Automators"""

__all__ = []

try:
    from .freshness_checker_automator import FreshnessCheckerAutomator

    __all__.append("FreshnessCheckerAutomator")
except ImportError:
    pass
