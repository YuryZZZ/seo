"""Section I - E-E-A-T Quality Automators"""

__all__ = []

try:
    from .source_citation_automator import SourceCitationAutomator

    __all__.append("SourceCitationAutomator")
except ImportError:
    pass

try:
    from .trust_signal_automator import TrustSignalAutomator

    __all__.append("TrustSignalAutomator")
except ImportError:
    pass
