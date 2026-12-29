"""Section H: Off-Page SEO Automators
H1-H10: Backlinks, domain authority, social signals, trust metrics.
"""

__all__ = []

try:
    from .backlink_automators import (
        BacklinkCountAutomator,
        ReferringDomainsAutomator,
        BacklinkData,
    )
    __all__.extend(["BacklinkCountAutomator", "ReferringDomainsAutomator", "BacklinkData"])
except ImportError:
    pass

try:
    from .template_version_automator import TemplateVersionAutomator
    __all__.append("TemplateVersionAutomator")
except ImportError:
    pass
