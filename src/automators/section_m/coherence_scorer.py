"""
Coherence Scorer for SEO/GEO Framework

Analyzes content coherence and logical flow.
"""

from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field
import logging
import re

from ..base_automator import BaseAutomator, AutomatorResult

logger = logging.getLogger(__name__)


class CoherenceScorer(BaseAutomator):
    """Scores content coherence and logical flow (1-10 scale)."""

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        super().__init__(config)

    def score(self, content: str) -> AutomatorResult:
        """
        Score content coherence.

        Args:
            content: The content to analyze

        Returns:
            AutomatorResult with coherence_score (1-10), transition_quality, issues
        """
        self.logger.info("Scoring content coherence")

        if not content:
            return AutomatorResult(
                success=False,
                data={"coherence_score": 0, "issues": ["Empty content"]},
                recommendations=["Provide content to analyze"],
            )

        # Split into paragraphs
        paragraphs = [p.strip() for p in content.split("\n\n") if p.strip()]

        issues = []
        scores = []

        # Check paragraph count
        if len(paragraphs) < 2:
            issues.append("Content has fewer than 2 paragraphs - hard to assess coherence")
            scores.append(5)

        # Check transition words
        transition_words = [
            "however",
            "therefore",
            "moreover",
            "furthermore",
            "additionally",
            "consequently",
            "meanwhile",
            "similarly",
            "conversely",
            "thus",
            "hence",
            "nevertheless",
            "accordingly",
            "besides",
            "instead",
            "first",
            "second",
            "third",
            "finally",
            "next",
            "then",
            "also",
        ]

        transition_count = 0
        for word in transition_words:
            transition_count += len(re.findall(r"\b" + word + r"\b", content.lower()))

        # Score transitions
        if len(paragraphs) > 1:
            expected_transitions = len(paragraphs) - 1
            transition_ratio = (
                transition_count / expected_transitions if expected_transitions > 0 else 0
            )
            if transition_ratio >= 0.5:
                scores.append(9)
            elif transition_ratio >= 0.25:
                scores.append(7)
            elif transition_ratio > 0:
                scores.append(5)
            else:
                scores.append(3)
                issues.append("Few or no transition words detected")

        # Check paragraph length consistency
        if paragraphs:
            lengths = [len(p.split()) for p in paragraphs]
            avg_length = sum(lengths) / len(lengths)
            variance = sum((l - avg_length) ** 2 for l in lengths) / len(lengths)
            std_dev = variance**0.5

            # Lower score for high variance
            if std_dev < avg_length * 0.5:
                scores.append(8)
            elif std_dev < avg_length:
                scores.append(6)
            else:
                scores.append(4)
                issues.append("Inconsistent paragraph lengths detected")

        # Check for topic consistency (simple keyword overlap)
        if len(paragraphs) >= 2:
            # Get keywords from first and last paragraphs
            first_words = set(re.findall(r"\b[a-z]{4,}\b", paragraphs[0].lower()))
            last_words = set(re.findall(r"\b[a-z]{4,}\b", paragraphs[-1].lower()))

            if first_words and last_words:
                overlap = len(first_words & last_words) / min(len(first_words), len(last_words))
                if overlap >= 0.2:
                    scores.append(8)
                elif overlap >= 0.1:
                    scores.append(6)
                else:
                    scores.append(4)
                    issues.append("Beginning and end of content may not be well connected")

        # Calculate final score
        coherence_score = int(sum(scores) / len(scores)) if scores else 5

        result_data = {
            "coherence_score": coherence_score,
            "transition_count": transition_count,
            "paragraph_count": len(paragraphs),
            "issues": issues,
            "recommendations": [],
        }

        if coherence_score < 7:
            result_data["recommendations"].append("Add more transition words between paragraphs")
        if coherence_score < 5:
            result_data["recommendations"].append("Review logical flow and topic connections")

        return AutomatorResult(
            success=True, data=result_data, metadata={"scorer": "CoherenceScorer", "scale": "1-10"}
        )
