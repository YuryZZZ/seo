"""
Section D: Technical SEO Automators
"""

__all__ = []

try:
    from .robots_txt_automator import RobotsTxtAutomator

    __all__.append("RobotsTxtAutomator")
except ImportError:
    pass

try:
    from .schema_markup_automator import SchemaMarkupAutomator

    __all__.append("SchemaMarkupAutomator")
except ImportError:
    pass

try:
    from .xml_sitemap_automator import XMLSitemapAutomator

    __all__.append("XMLSitemapAutomator")
except ImportError:
    pass

try:
    from .canonical_url_automator import CanonicalURLAutomator

    __all__.append("CanonicalURLAutomator")
except ImportError:
    pass

try:
    from .canonicalization_automator import CanonicalizationAutomator

    __all__.append("CanonicalizationAutomator")
except ImportError:
    pass

try:
    from .robots_directives_automator import RobotsDirectivesAutomator

    __all__.append("RobotsDirectivesAutomator")
except ImportError:
    pass

try:
    from .amp_status_automator import AMPStatusAutomator

    __all__.append("AMPStatusAutomator")
except ImportError:
    pass
