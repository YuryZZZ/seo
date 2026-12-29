"""Section K: AI Authenticity Automators"""

__all__ = []

try:
    from .author_persona_consistency_automator import AuthorPersonaConsistencyAutomator

    __all__.append("AuthorPersonaConsistencyAutomator")
except ImportError:
    pass

try:
    from .fact_verification_automator import FactVerificationAutomator

    __all__.append("FactVerificationAutomator")
except ImportError:
    pass

try:
    from .ai_authenticity_score_automator import AIAuthenticityScoreAutomator

    __all__.append("AIAuthenticityScoreAutomator")
except ImportError:
    pass
