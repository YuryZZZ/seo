"""
Micro Content Automator for SEO/GEO Framework

Creates and tables of contents and FAQs content blocks for SEO optimization.
"""

import re
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field
import logging

from ..base_automator import BaseAutomator, AutomatorResult

logger = logging.getLogger(__name__)


@dataclass
class MicroContent:
    """Represents a piece of micro content."""

    content_type: str
    word_count: int
    focus_keywords: List[str]
    related_topics: List[str]
    call_to_action: Optional[str] = None


class MicroContentAutomator(BaseAutomator):
    """Analyzes and creates micro content for SEO."""

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        super().__init__(config)

    def analyze(
        self,
        content: str,
        topic: str,
        target_word_count: Optional[int] = None,
        focus_keywords: Optional[List[str]] = None,
    ) -> AutomatorResult:
        """
        Analyze content and identify micro content opportunities.

        Args:
            content: The content to analyze
            topic: Main topic/keyword
            target_word_count: Target word count for each micro content piece
            focus_keywords: Optional list of focus keywords to filter by

        Returns:
            AutomatorResult with micro content suggestions
        """
        self.logger.info(f"Analyzing micro content for topic: {topic}")

        if focus_keywords is None:
            focus_keywords = []

        # Extract headings
        headings = self._extract_headings(content)

        # Extract paragraphs
        paragraphs = self._extract_paragraphs(content)

        # Extract lists
        lists = self._extract_lists(content)

        # Extract tables
        tables = self._extract_tables(content)

        # Generate FAQ pieces from headings
        faq_pieces = []

        for h_idx in range(0, min(len(headings), 10)):
            heading = headings[h_idx]
            heading_text = heading if isinstance(heading, str) else heading.get("text", "")

            keywords = self._extract_keywords(heading_text)

            if len(keywords) == 0:
                continue

            word_count = len(heading_text.split())
            if target_word_count and word_count > target_word_count:
                continue

            # Check focus keywords
            matches_focus = False
            if focus_keywords:
                for kw in focus_keywords:
                    if kw.lower() in heading_text.lower():
                        matches_focus = True
                        break

            # Create micro content piece
            mc = MicroContent(
                content_type="faq",
                word_count=word_count,
                focus_keywords=keywords[:3],
                related_topics=keywords[3:6] if len(keywords) > 3 else [],
                call_to_action="Learn more" if matches_focus else None,
            )
            faq_pieces.append(mc)

        # Generate summary
        summary = f"Found {len(faq_pieces)} potential FAQ pieces from {len(headings)} headings"

        # Generate recommendations
        recommendations = [
            f"Consider adding {len(faq_pieces)} FAQ sections",
            "Use FAQ schema markup for better search visibility",
            "Focus on questions users commonly ask",
        ]

        result_data = {
            "faq_pieces": [
                {
                    "content_type": mc.content_type,
                    "word_count": mc.word_count,
                    "focus_keywords": mc.focus_keywords,
                    "related_topics": mc.related_topics,
                    "call_to_action": mc.call_to_action,
                }
                for mc in faq_pieces
            ],
            "summary": summary,
            "total_pieces": len(faq_pieces),
            "recommendations": recommendations,
        }

        return AutomatorResult(
            success=True,
            data=result_data,
            metadata={
                "topic": topic,
                "target_word_count": target_word_count,
                "headings_count": len(headings),
                "paragraphs_count": len(paragraphs),
            },
        )

    def _extract_headings(self, content: str) -> List[str]:
        """Extract headings from content."""
        headings = []
        if not content:
            return headings
        lines = content.split("\n")
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("#"):
                headings.append(stripped.lstrip("#").strip())
        return headings

    def _extract_paragraphs(self, content: str) -> List[str]:
        """Extract paragraphs from content."""
        if not content:
            return []
        paragraphs = []
        for para in content.split("\n\n"):
            stripped = para.strip()
            if stripped and not stripped.startswith("#") and len(stripped) > 50:
                paragraphs.append(stripped)
        return paragraphs

    def _extract_lists(self, content: str) -> List[List[str]]:
        """Extract lists from content."""
        if not content:
            return []
        lists = []
        current_list = []
        lines = content.split("\n")
        for line in lines:
            stripped = line.strip()
            if stripped.startswith(("- ", "* ", "• ")):
                current_list.append(stripped[2:])
            elif current_list:
                lists.append(current_list)
                current_list = []
        if current_list:
            lists.append(current_list)
        return lists

    def _extract_tables(self, content: str) -> List[List[str]]:
        """Extract tables from content."""
        if not content:
            return []
        tables = []
        current_table = []
        lines = content.split("\n")
        for line in lines:
            if "|" in line and not line.strip().startswith("---"):
                cells = [c.strip() for c in line.split("|") if c.strip()]
                if cells:
                    current_table.append(cells)
            elif current_table:
                if len(current_table) > 1:
                    tables.append(current_table)
                current_table = []
        if len(current_table) > 1:
            tables.append(current_table)
        return tables

    def _extract_keywords(self, text: str) -> List[str]:
        """Extract keywords from text."""
        if not text:
            return []
        # Simple keyword extraction
        words = re.findall(r"\b[a-z]{3,}\b", text.lower())
        # Remove common words
        stop_words = {
            "the",
            "a",
            "an",
            "and",
            "or",
            "but",
            "in",
            "on",
            "at",
            "to",
            "for",
            "which",
            "that",
            "those",
            "it",
            "its",
            "they",
            "them",
            "their",
            "is",
            "was",
            "were",
            "been",
            "be",
            "have",
            "has",
            "had",
            "do",
            "does",
            "did",
            "will",
            "would",
            "could",
            "should",
            "may",
            "might",
            "must",
            "shall",
            "can",
            "need",
            "with",
            "this",
            "from",
            "are",
        }
        filtered = [w for w in words if w not in stop_words and len(w) > 2]
        return list(dict.fromkeys(filtered))[:15]  # Remove duplicates, keep order
