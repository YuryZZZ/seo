"""
Factual Accuracy Scorer for SEO/GEO Framework

Analyzes content for factual claims and accuracy indicators.
"""

from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field
import logging
import re

from ..base_automator import BaseAutomator, AutomatorResult

logger = logging.getLogger(__name__)


class FactualAccuracyScorer(BaseAutomator):
    """Scores content factual accuracy indicators (1-10 scale)."""

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        super().__init__(config)

    def score(self, content: str, claims: Optional[List[str]] = None) -> AutomatorResult:
        """
        Score content factual accuracy.

        Args:
            content: The content to analyze
            claims: Optional list of specific claims to verify

        Returns:
            AutomatorResult with accuracy_score (1-10), claim_analysis
        """
        self.logger.info("Scoring content factual accuracy")

        if not content:
            return AutomatorResult(
                success=False,
                data={"accuracy_score": 0, "issues": ["Empty content"]},
                recommendations=["Provide content to analyze"],
            )

        issues = []
        scores = []

        # Hedging language (indicates uncertainty)
        hedging_words = [
            "may",
            "might",
            "could",
            "possibly",
            "perhaps",
            "allegedly",
            "reportedly",
            "supposedly",
            "some say",
            "it is believed",
            "appears to",
            "seems to",
            "suggests that",
        ]

        hedging_count = 0
        content_lower = content.lower()
        for hedge in hedging_words:
            hedging_count += len(
                re.findall(r"\b" + hedge.replace(" ", r"\s+") + r"\b", content_lower)
            )

        # High hedging = lower score
        word_count = len(content.split())
        hedging_ratio = hedging_count / (word_count / 100) if word_count > 0 else 0

        if hedging_ratio < 1:
            scores.append(9)
        elif hedging_ratio < 3:
            scores.append(7)
        elif hedging_ratio < 5:
            scores.append(5)
            issues.append("High use of hedging language")
        else:
            scores.append(3)
            issues.append("Excessive hedging - content may lack confidence")

        # Check for citations/references
        citation_patterns = [
            r"\[\d+\]",  # [1], [2], etc.
            r"\(.*?,?\s*\d{4}\)",  # (Author, 2023)
            r"according to",
            r"study shows",
            r"research indicates",
            r"source:",
            r"ref:",
        ]

        citation_count = 0
        for pattern in citation_patterns:
            citation_count += len(re.findall(pattern, content_lower))

        if citation_count >= 3:
            scores.append(9)
        elif citation_count >= 1:
            scores.append(7)
        else:
            scores.append(5)
            issues.append("No citations or references detected")

        # Check for specific facts (numbers, dates, names)
        number_pattern = r"\b\d+(?:\.\d+)?(?:%|percent|million|billion|thousand)?\b"
        date_pattern = r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}\b"

        numbers = len(re.findall(number_pattern, content))
        dates = len(re.findall(date_pattern, content, re.IGNORECASE))

        factual_elements = numbers + dates

        if factual_elements >= 5:
            scores.append(8)
        elif factual_elements >= 2:
            scores.append(6)
        else:
            scores.append(4)
            issues.append("Few specific facts or figures")

        # Opinion indicators (lower factual content)
        opinion_phrases = [
            "i think",
            "i believe",
            "in my opinion",
            "personally",
            "feel that",
            "seems to me",
        ]

        opinion_count = 0
        for phrase in opinion_phrases:
            opinion_count += len(re.findall(phrase, content_lower))

        if opinion_count > 3:
            scores.append(4)
            issues.append("Content appears to be opinion-heavy")
        elif opinion_count > 0:
            scores.append(6)
        else:
            scores.append(8)

        # Calculate final score
        accuracy_score = int(sum(scores) / len(scores)) if scores else 5

        result_data = {
            "accuracy_score": accuracy_score,
            "hedging_count": hedging_count,
            "citation_count": citation_count,
            "factual_elements": factual_elements,
            "opinion_indicators": opinion_count,
            "issues": issues,
            "recommendations": [],
        }

        if accuracy_score < 7:
            result_data["recommendations"].append("Add more citations and references")
        if accuracy_score < 5:
            result_data["recommendations"].append("Reduce hedging language and add specific facts")

        return AutomatorResult(
            success=True,
            data=result_data,
            metadata={"scorer": "FactualAccuracyScorer", "scale": "1-10"},
        )
