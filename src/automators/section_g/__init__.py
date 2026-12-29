"""Section G: Local SEO Automators"""

__all__ = []

try:
    from .nap_validator_automator import NAPValidatorAutomator

    __all__.append("NAPValidatorAutomator")
except ImportError:
    pass

try:
    from .review_snippet_automator import ReviewSnippetAutomator

    __all__.append("ReviewSnippetAutomator")
except ImportError:
    pass
