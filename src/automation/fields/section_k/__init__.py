from .ai_authenticity_automators import K1_AIAuthenticityScore, K2_HumanPatternDetector, K3_OriginalityScore
from ...fields.base_automator import register_automator

register_automator('K1', K1_AIAuthenticityScore())
register_automator('K2', K2_HumanPatternDetector())
register_automator('K3', K3_OriginalityScore())
