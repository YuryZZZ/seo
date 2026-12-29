"""
Section C: Content Strategy Automators
Automators for content analysis, gaps, and structure.
"""

__all__ = []

try:
    from .content_angle_automator import ContentAngleAutomator

    __all__.append("ContentAngleAutomator")
except ImportError:
    pass

try:
    from .content_depth_automator import ContentDepthAutomator

    __all__.append("ContentDepthAutomator")
except ImportError:
    pass

try:
    from .content_gap_automator import ContentGapAutomator

    __all__.append("ContentGapAutomator")
except ImportError:
    pass

try:
    from .external_citations_automator import ExternalCitationsAutomator

    __all__.append("ExternalCitationsAutomator")
except ImportError:
    pass

try:
    from .internal_linking_automator import InternalLinkingAutomator

    __all__.append("InternalLinkingAutomator")
except ImportError:
    pass

try:
    from .micro_content_automator import MicroContentAutomator

    __all__.append("MicroContentAutomator")
except ImportError:
    pass

try:
    from .paa_automator import PAAAautomator

    __all__.append("PAAAautomator")
except ImportError:
    pass

try:
    from .serp_automator import SERPAutomator

    __all__.append("SERPAutomator")
except ImportError:
    pass

try:
    from .table_of_contents_automator import TableOfContentsAutomator

    __all__.append("TableOfContentsAutomator")
except ImportError:
    pass
