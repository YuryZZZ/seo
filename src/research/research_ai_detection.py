"""
AI Content Detection Research Module
Research on AI detection patterns, evasion strategies, and and2025-2026.
"""
from typing import Dict, Any, List
from dataclasses import dataclass

@dataclass
class AIDContentMetrics:
    ai_score: float
    human_score: float
    hybrid_ratio: float
    detection_risk: str  # 'low', 'medium', 'high'

class AIDetectionResearcher:
    """
    Research module for AI Content Detection and Evasion.
    
    Key Statistics (2025):
    - Detection accuracy: 26-76% across all detectors
    - Only 5 of 14 tested detectors scored above 70%
    - Top performers claim 85-99% accuracy
    - Optimal human-AI ratio: 60-70% human
    - AI tells to avoid: "comprehensive", "unlock", "leverage"
    """
    
    # High-risk AI phrases
    AI_TELL_PHRASES = [
        "In today's digital landscape...",
        "It's important to note that...",
        "Furthermore...", "Moreover...", "Additionally...",
        "In conclusion...", "To summarize...",
        "This comprehensive guide...",
        "Unlock the power of...", "Leverage the potential...",
        "In the realm of...", "In the world of...",
        "It goes without saying...",
        "At the end of the day...",
        "Game-changing...", "Revolutionary...", "Cutting-edge..."
    ]
    
    # Overused AI vocabulary
    AI_VOCABULARY = [
        "comprehensive", "extensive", "thorough",
        "enhance", "optimize", "streamline",
        "facilitate", "leverage", "utilize",
        "robust", "seamless", "intuitive",
        "unlock", "empower", "transform",
        "elevate", "amplify", "maximize"
    ]
    
    # Humanization techniques
    HUMANIZATION_TECHNIQUES = [
        "Add personal anecdotes and real examples",
        "Include industry-specific jargon",
        "Use contractions and colloquialisms",
        "Vary sentence and paragraph lengths",
        "Include recent events and timely references",
        "Add subjective opinions and controversial takes"
    ]
    
    def calculate_ai_risk_score(self, content: Dict[str, Any]) -> float:
        """Calculate AI detection risk score"""
        score = 0.0
        
        # Check for AI phrases
        content_lower = content.lower()
        for phrase in self.AI_TELL_PHRASES:
            if phrase.lower() in content_lower:
                score += 15.0
        
        # Check for AI vocabulary
        for word in self.AI_VOCABULARY:
            if word in content_lower:
                score += 5.0
        
        # Check for humanization
        has_human_elements = False
        for technique in self.HUMANIZATION_TECHNIQUES:
            if technique[0] in content_lower or technique[1] in content_lower:
                has_human_elements = True
                score -= 10.0
        
        # Sentence variety
        sentences = content.split('.')
        avg_length = sum(len(s.split()) for s in sentences) / len(sentences)
        if avg_length > 25:
            score += 10.0  # More human-like variety
        
        risk = 'low' if score < 30 else 'medium' if score < 60 else 'high'
        
        return min(100.0, score), {
            'ai_risk_score': score,
            'detection_risk': risk,
            'has_human_elements': has_human_elements
        }
    
    def get_humanization_recommendations(self, ai_risk_score: float) -> List[str]:
        """Get recommendations to humanize content"""
        recs = []
        
        if ai_risk_score > 60:
            recs.extend([
                "Add personal anecdotes and first-hand examples",
                "Use contractions and conversational tone",
                "Include specific statistics and data points",
                "Vary sentence structure - mix short and long sentences",
                "Add controversial opinions or unique perspectives"
            ])
        elif ai_risk_score > 40:
            recs.extend([
                "Include more industry-specific terminology",
                "Add recent references or examples",
                "Break up predictable patterns with tangents"
            ])
        
        return recs
    
    def get_optimal_workflow(self) -> Dict[str, Any]:
        """Get optimal content creation workflow"""
        return {
            'phase_1_human': {
                'percentage': 10,
                'actions': ["Define topic, angle, unique perspective"]
            },
            'phase_2_ai': {
                'percentage': 20,
                'actions': ["Research, outline, initial draft"]
            },
            'phase_3_human': {
                'percentage': 40,
                'actions': ["Rewrite, add expertise, personal examples"]
            },
            'phase_4_ai': {
                'percentage': 10,
                'actions': ["Check grammar, suggest improvements"]
            },
            'phase_5_human': {
                'percentage': 20,
                'actions': ["Final edit, add voice, optimize for SEO"]
            }
        }
