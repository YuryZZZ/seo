"""
Content Gap Automator for SEO/GEO Framework

Identifies gaps between competitor content and current page.
"""

from typing import Dict, List, Any, Optional, Set
from dataclasses import dataclass, field
import logging
import re

from ..base_automator import BaseAutomator, AutomatorResult

logger = logging.getLogger(__name__)


@dataclass
class ContentGap:
    """Represents a content gap between competitors."""

    gap_type: str  # "missing", "covered_completely", "partially_covered"
    topic: str
    keywords: List[str]
    opportunity_score: float  # 0-1, higher = better
    recommendations: List[str] = field(default_factory=list)


class ContentGapAutomator(BaseAutomator):
    """Identifies content gaps between competitors."""

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        super().__init__(config)

    def analyze(
        self, content: str, topic: str, competitor_content: Optional[List[str]] = None
    ) -> AutomatorResult:
        """
        Analyze content gaps.

        Args:
            content: Content to analyze
            topic: Main topic/keyword
            competitor_content: Optional list of competitor content snippets

        Returns:
            AutomatorResult with gap analysis
        """
        self.logger.info(f"Analyzing content gaps for topic: {topic}")

        # Handle None competitor_content
        if competitor_content is None:
            competitor_content = []

        # Parse content into sections
        sections = self._parse_sections(content)

        # Analyze competitor content
        gaps = []
        covered_topics = set()
        missing_topics = set()
        partially_covered = set()

        # Extract topics from our content
        our_topics = self._extract_topics(content)

        for cc in competitor_content:
            cc_topics = self._extract_topics(cc)

            for t in cc_topics:
                if t.lower() in [x.lower() for x in our_topics]:
                    covered_topics.add(t)
                else:
                    missing_topics.add(t)

        # Create gap objects
        for t in missing_topics:
            gap = ContentGap(
                gap_type="missing",
                topic=t,
                keywords=[t],
                opportunity_score=0.9,
                recommendations=[f"Create comprehensive content about '{t}'"],
            )
            gaps.append(gap)

        for t in partially_covered:
            gap = ContentGap(
                gap_type="partially_covered",
                topic=t,
                keywords=[t],
                opportunity_score=0.5,
                recommendations=[f"Expand coverage of '{t}'"],
            )
            gaps.append(gap)

        # Calculate opportunity scores
        for gap in gaps:
            gap.opportunity_score = self._calculate_opportunity_score(gap, covered_topics)

        # Generate recommendations
        recommendations = self._generate_recommendations(gaps, covered_topics, missing_topics)

        result_data = {
            "gaps": [
                {
                    "gap_type": g.gap_type,
                    "topic": g.topic,
                    "keywords": g.keywords,
                    "opportunity_score": g.opportunity_score,
                    "recommendations": g.recommendations,
                }
                for g in gaps
            ],
            "total_gaps": len(gaps),
            "covered_topics": list(covered_topics),
            "missing_topics": list(missing_topics),
            "partially_covered_topics": list(partially_covered),
            "recommendations": recommendations,
        }

        return AutomatorResult(
            success=True,
            data=result_data,
            metadata={
                "topic": topic,
                "sections_analyzed": len(sections),
                "competitor_content_count": len(competitor_content),
            },
        )

    def _parse_sections(self, content: str) -> List[str]:
        """Parse content into logical sections."""
        sections = []
        if not content:
            return sections

        # Simple section parsing by headers
        lines = content.split("\n")
        current_section = None

        for line in lines:
            # Check for headers (##, ###)
            header = line.strip()
            if header.startswith("#"):
                section_title = header.lstrip("#").strip()
                if section_title:
                    sections.append(section_title)
                    current_section = section_title
            elif len(line.strip()) > 100 and current_section:
                # Content under a section
                pass

        return sections

    def _extract_topics(self, content: str) -> Set[str]:
        """Extract topics from content."""
        topics = set()

        if not content:
            return topics

        # Simple keyword-based topic extraction
        # Look for capitalized phrases and key terms
        patterns = [
            r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)\b",  # Capitalized phrases
            r"\b([a-z]+ing)\b",  # -ing words
        ]

        for pattern in patterns:
            matches = re.findall(pattern, content)
            for match in matches:
                topic = match.strip()
                if len(topic) > 3:  # Skip short words
                    topics.add(topic.lower())

        return topics

    def _calculate_opportunity_score(self, gap: ContentGap, covered_topics: Set[str]) -> float:
        """Calculate opportunity score for content gap (0-1, higher = better)."""
        # Higher score if topic is missing
        if gap.topic.lower() not in [t.lower() for t in covered_topics]:
            return 0.9

        # Lower score if well-covered
        return 0.3

    def _generate_recommendations(
        self, gaps: List[ContentGap], covered_topics: Set[str], missing_topics: Set[str]
    ) -> List[str]:
        """Generate recommendations based on gap analysis."""
        recommendations = []

        # Top priority: missing topics
        if missing_topics:
            recommendations.append("Priority: Create comprehensive content for missing topics")

        # Tertiary: Cover gaps in competitor content
        for gap in gaps:
            if gap.gap_type == "missing":
                recommendations.append(f"Topic '{gap.topic}' is not covered - high opportunity")
            elif gap.gap_type == "partially_covered":
                recommendations.append(f"Expand '{gap.topic}' with unique angles or data")

        return recommendations
