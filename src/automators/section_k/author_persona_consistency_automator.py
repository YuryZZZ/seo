"""
Author Persona Consistency Automator (K2)
Verifies author persona consistency across content for AI authenticity scoring.

Indicators:
- author_consistency_score: Overall consistency score (0-100)
- persona_analysis: Detailed breakdown of persona elements
"""

import re
from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
from enum import Enum

from ..base_automator import BaseAutomator, AutomatorResult


class PronounType(Enum):
    FIRST_PERSON = "first_person"
    SECOND_PERSON = "second_person"
    THIRD_PERSON = "third_person"


class ToneType(Enum):
    FORMAL = "formal"
    CASUAL = "casual"
    MIXED = "mixed"


class ExpertiseLevel(Enum):
    TECHNICAL = "technical"
    GENERAL = "general"
    BEGINNER = "beginner"


@dataclass
class PersonaAnalysis:
    """Detailed breakdown of persona elements."""

    pronoun_distribution: Dict[str, int] = field(default_factory=dict)
    dominant_pronoun_type: Optional[str] = None
    tone_type: str = "mixed"
    tone_confidence: float = 0.0
    expertise_level: str = "general"
    expertise_score: float = 0.0
    perspective_consistency: float = 0.0
    formal_indicators: List[str] = field(default_factory=list)
    casual_indicators: List[str] = field(default_factory=list)
    expertise_indicators: List[str] = field(default_factory=list)
    issues: List[str] = field(default_factory=list)


class AuthorPersonaConsistencyAutomator(BaseAutomator):
    """
    Analyzes author persona consistency across content.

    Examines:
    - Pronoun usage patterns (first/second/third person)
    - Tone consistency (formal vs casual)
    - Expertise level indicators
    - Perspective consistency throughout content
    """

    # Pronoun patterns by type
    FIRST_PERSON_PRONOUNS = [
        "i",
        "me",
        "my",
        "mine",
        "myself",
        "we",
        "us",
        "our",
        "ours",
        "ourselves",
    ]

    SECOND_PERSON_PRONOUNS = ["you", "your", "yours", "yourself", "yourselves"]

    THIRD_PERSON_PRONOUNS = [
        "he",
        "him",
        "his",
        "himself",
        "she",
        "her",
        "hers",
        "herself",
        "it",
        "its",
        "itself",
        "they",
        "them",
        "their",
        "theirs",
        "themselves",
    ]

    # Tone indicators
    FORMAL_INDICATORS = [
        "therefore",
        "consequently",
        "furthermore",
        "moreover",
        "nevertheless",
        "nonetheless",
        "hence",
        "thus",
        "accordingly",
        "subsequently",
        "hereby",
        "wherein",
        "aforementioned",
        "notwithstanding",
        "albeit",
    ]

    CASUAL_INDICATORS = [
        "gonna",
        "wanna",
        "kinda",
        "sorta",
        "gotta",
        "ain't",
        "y'all",
        "dunno",
        "lemme",
        "gimme",
        "cuz",
        "tho",
        "aight",
        "lol",
        "omg",
        "btw",
    ]

    # Expertise indicators
    EXPERTISE_INDICATORS = [
        "significantly",
        "substantially",
        "demonstrates",
        "indicates",
        "corroborates",
        "substantiates",
        "elucidates",
        "exemplifies",
        "empirical",
        "methodology",
        "quantitative",
        "qualitative",
        "hypothesis",
        "paradigm",
        "theoretical",
        "framework",
        "systematic",
        "comprehensive",
        "analytical",
        "longitudinal",
        "statistical",
        "correlation",
        "causation",
        "inference",
    ]

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """Initialize the automator with optional configuration."""
        super().__init__(config)
        self.name = "author_persona_consistency"

    def analyze(self, content: str) -> AutomationResult:
        """
        Analyze content for author persona consistency.

        Args:
            content: The text content to analyze

        Returns:
            AutomationResult with consistency score and detailed analysis
        """
        if not content or not content.strip():
            return AutomationResult(
                success=False,
                score=0.0,
                data={"error": "Empty content provided"},
                metadata={"automator": self.name},
            )

        # Perform all analyses
        pronoun_analysis = self._detect_pronoun_patterns(content)
        tone_analysis = self._analyze_tone(content)
        expertise_analysis = self._analyze_expertise_level(content)

        # Build persona analysis object
        persona_analysis = PersonaAnalysis(
            pronoun_distribution=pronoun_analysis["distribution"],
            dominant_pronoun_type=pronoun_analysis["dominant_type"],
            tone_type=tone_analysis["tone_type"],
            tone_confidence=tone_analysis["confidence"],
            expertise_level=expertise_analysis["level"],
            expertise_score=expertise_analysis["score"],
            perspective_consistency=self._calculate_perspective_consistency(pronoun_analysis),
            formal_indicators=tone_analysis["formal_found"],
            casual_indicators=tone_analysis["casual_found"],
            expertise_indicators=expertise_analysis["indicators_found"],
            issues=self._identify_issues(pronoun_analysis, tone_analysis, expertise_analysis),
        )

        # Calculate overall consistency score
        consistency_score = self._calculate_consistency_score(
            pronoun_analysis, tone_analysis, expertise_analysis
        )

        return AutomationResult(
            success=True,
            score=consistency_score / 100.0,  # Normalize to 0-1
            data={
                "author_consistency_score": consistency_score,
                "persona_analysis": {
                    "pronoun_distribution": persona_analysis.pronoun_distribution,
                    "dominant_pronoun_type": persona_analysis.dominant_pronoun_type,
                    "tone_type": persona_analysis.tone_type,
                    "tone_confidence": persona_analysis.tone_confidence,
                    "expertise_level": persona_analysis.expertise_level,
                    "expertise_score": persona_analysis.expertise_score,
                    "perspective_consistency": persona_analysis.perspective_consistency,
                    "formal_indicators_count": len(persona_analysis.formal_indicators),
                    "casual_indicators_count": len(persona_analysis.casual_indicators),
                    "expertise_indicators_count": len(persona_analysis.expertise_indicators),
                    "issues": persona_analysis.issues,
                },
            },
            metadata={
                "automator": self.name,
                "word_count": len(content.split()),
                "pronoun_count": sum(pronoun_analysis["distribution"].values()),
            },
        )

    def _detect_pronoun_patterns(self, text: str) -> Dict[str, Any]:
        """
        Detect and count pronoun patterns in text.

        Args:
            text: Content to analyze

        Returns:
            Dictionary with pronoun distribution and dominant type
        """
        # Normalize text for matching
        text_lower = text.lower()
        words = re.findall(r"\b[a-z]+\b", text_lower)

        distribution = {"first_person": 0, "second_person": 0, "third_person": 0}

        for word in words:
            if word in self.FIRST_PERSON_PRONOUNS:
                distribution["first_person"] += 1
            elif word in self.SECOND_PERSON_PRONOUNS:
                distribution["second_person"] += 1
            elif word in self.THIRD_PERSON_PRONOUNS:
                distribution["third_person"] += 1

        # Determine dominant type
        total = sum(distribution.values())
        if total == 0:
            dominant_type = None
        else:
            dominant_type = max(distribution.keys(), key=lambda k: distribution[k])
            # Check for tie or mixed usage
            max_count = distribution[dominant_type]
            other_types = [v for k, v in distribution.items() if k != dominant_type]
            if any(v >= max_count * 0.7 for v in other_types if max_count > 0):
                dominant_type = "mixed"

        return {"distribution": distribution, "dominant_type": dominant_type, "total_count": total}

    def _analyze_tone(self, text: str) -> Dict[str, Any]:
        """
        Analyze tone consistency (formal vs casual).

        Args:
            text: Content to analyze

        Returns:
            Dictionary with tone type and confidence
        """
        text_lower = text.lower()

        # Find formal indicators
        formal_found = []
        for indicator in self.FORMAL_INDICATORS:
            count = len(re.findall(r"\b" + re.escape(indicator) + r"\b", text_lower))
            if count > 0:
                formal_found.extend([indicator] * count)

        # Find casual indicators
        casual_found = []
        for indicator in self.CASUAL_INDICATORS:
            count = len(re.findall(r"\b" + re.escape(indicator) + r"\b", text_lower))
            if count > 0:
                casual_found.extend([indicator] * count)

        formal_count = len(formal_found)
        casual_count = len(casual_found)
        total = formal_count + casual_count

        if total == 0:
            # No clear indicators found - analyze sentence structure
            sentences = re.split(r"[.!?]+", text)
            avg_sentence_length = sum(len(s.split()) for s in sentences if s.strip()) / max(
                len([s for s in sentences if s.strip()]), 1
            )

            if avg_sentence_length > 20:
                tone_type = "formal"
                confidence = 0.6
            elif avg_sentence_length < 12:
                tone_type = "casual"
                confidence = 0.6
            else:
                tone_type = "mixed"
                confidence = 0.5
        else:
            formal_ratio = formal_count / total

            if formal_ratio >= 0.7:
                tone_type = "formal"
                confidence = formal_ratio
            elif formal_ratio <= 0.3:
                tone_type = "casual"
                confidence = 1 - formal_ratio
            else:
                tone_type = "mixed"
                confidence = 0.5 + abs(0.5 - formal_ratio)

        return {
            "tone_type": tone_type,
            "confidence": round(confidence, 2),
            "formal_count": formal_count,
            "casual_count": casual_count,
            "formal_found": list(set(formal_found)),
            "casual_found": list(set(casual_found)),
        }

    def _analyze_expertise_level(self, text: str) -> Dict[str, Any]:
        """
        Analyze expertise level based on technical vocabulary.

        Args:
            text: Content to analyze

        Returns:
            Dictionary with expertise level and score
        """
        text_lower = text.lower()
        word_count = len(re.findall(r"\b[a-z]+\b", text_lower))

        # Find expertise indicators
        indicators_found = []
        for indicator in self.EXPERTISE_INDICATORS:
            count = len(re.findall(r"\b" + re.escape(indicator) + r"\b", text_lower))
            if count > 0:
                indicators_found.extend([indicator] * count)

        # Calculate expertise score (density of expertise terms)
        if word_count > 0:
            density = len(indicators_found) / word_count * 100
        else:
            density = 0

        # Normalize to 0-100 scale
        # Typical expertise density: 0.5-2% for technical content
        expertise_score = min(100, density * 50)  # Scale up density

        # Determine level
        if expertise_score >= 60:
            level = "technical"
        elif expertise_score >= 30:
            level = "general"
        else:
            level = "beginner"

        return {
            "level": level,
            "score": round(expertise_score, 1),
            "indicator_count": len(indicators_found),
            "indicators_found": list(set(indicators_found)),
        }

    def _calculate_perspective_consistency(self, pronoun_analysis: Dict[str, Any]) -> float:
        """
        Calculate how consistently a single perspective is maintained.

        Args:
            pronoun_analysis: Results from pronoun pattern detection

        Returns:
            Consistency score (0-100)
        """
        distribution = pronoun_analysis["distribution"]
        total = sum(distribution.values())

        if total == 0:
            return 50.0  # Neutral score if no pronouns found

        # Find the dominant perspective
        max_count = max(distribution.values())
        consistency = (max_count / total) * 100

        return round(consistency, 1)

    def _calculate_consistency_score(
        self,
        pronoun_analysis: Dict[str, Any],
        tone_analysis: Dict[str, Any],
        expertise_analysis: Dict[str, Any],
    ) -> float:
        """
        Calculate overall author persona consistency score.

        Weights:
        - Perspective consistency: 40%
        - Tone consistency: 35%
        - Expertise consistency: 25%

        Args:
            pronoun_analysis: Pronoun pattern results
            tone_analysis: Tone analysis results
            expertise_analysis: Expertise level results

        Returns:
            Overall consistency score (0-100)
        """
        # Perspective consistency (40%)
        perspective_score = self._calculate_perspective_consistency(pronoun_analysis)

        # Tone consistency (35%) - based on how definitive the tone is
        if tone_analysis["tone_type"] == "mixed":
            tone_score = tone_analysis["confidence"] * 50  # Mixed tone is less consistent
        else:
            tone_score = tone_analysis["confidence"] * 100

        # Expertise consistency (25%) - consistent terminology usage
        expertise_score = expertise_analysis["score"]

        # Weighted average
        overall_score = perspective_score * 0.40 + tone_score * 0.35 + expertise_score * 0.25

        return round(overall_score, 1)

    def _identify_issues(
        self,
        pronoun_analysis: Dict[str, Any],
        tone_analysis: Dict[str, Any],
        expertise_analysis: Dict[str, Any],
    ) -> List[str]:
        """
        Identify potential persona consistency issues.

        Args:
            pronoun_analysis: Pronoun pattern results
            tone_analysis: Tone analysis results
            expertise_analysis: Expertise level results

        Returns:
            List of identified issues
        """
        issues = []

        # Check perspective consistency
        perspective_consistency = self._calculate_perspective_consistency(pronoun_analysis)
        if perspective_consistency < 60:
            issues.append(
                f"Low perspective consistency ({perspective_consistency}%): pronoun usage varies significantly"
            )

        # Check for mixed tone with low confidence
        if tone_analysis["tone_type"] == "mixed" and tone_analysis["confidence"] < 0.7:
            issues.append("Inconsistent tone detected: formal and casual language mixed")

        # Check for conflicting tone indicators
        if tone_analysis["formal_count"] > 0 and tone_analysis["casual_count"] > 0:
            issues.append(
                f"Tone conflict: {tone_analysis['formal_count']} formal vs {tone_analysis['casual_count']} casual indicators"
            )

        # Check expertise level consistency
        if expertise_analysis["indicator_count"] > 0 and expertise_analysis["score"] < 20:
            issues.append("Technical terms present but sparse: expertise level unclear")

        # Check for no pronouns (impersonal content)
        total_pronouns = sum(pronoun_analysis["distribution"].values())
        if total_pronouns == 0:
            issues.append("No personal pronouns found: content appears impersonal")

        return issues
