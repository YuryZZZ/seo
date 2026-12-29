"""
Freshness Checker Automator for SEO/GEO Framework

Checks content freshness and provides recommendations for updates.
"""

from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging

from ..base_automator import BaseAutomator, AutomatorResult

logger = logging.getLogger(__name__)


class FreshnessCheckerAutomator(BaseAutomator):
    """Checks content freshness and update recommendations."""

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        super().__init__(config)

    def check(
        self,
        content: str,
        publish_date: Optional[str] = None,
        last_updated: Optional[str] = None,
        content_type: str = "article",
    ) -> AutomatorResult:
        """
        Check content freshness.

        Args:
            content: The content to check
            publish_date: Original publish date (ISO format)
            last_updated: Last update date (ISO format)
            content_type: Type of content (article, guide, news, etc.)

        Returns:
            AutomatorResult with freshness score and recommendations
        """
        self.logger.info(f"Checking content freshness for {content_type}")

        now = datetime.now()

        # Parse dates
        pub_date = None
        update_date = None

        if publish_date:
            try:
                pub_date = datetime.fromisoformat(publish_date.replace("Z", "+00:00"))
            except (ValueError, TypeError):
                pass

        if last_updated:
            try:
                update_date = datetime.fromisoformat(last_updated.replace("Z", "+00:00"))
            except (ValueError, TypeError):
                pass

        # Calculate age
        effective_date = update_date or pub_date
        age_days = 0
        freshness_score = 10

        if effective_date:
            age_days = (now - effective_date.replace(tzinfo=None)).days

            # Calculate freshness score based on content type
            if content_type == "news":
                # News: very time-sensitive
                if age_days <= 1:
                    freshness_score = 10
                elif age_days <= 7:
                    freshness_score = 7
                elif age_days <= 30:
                    freshness_score = 4
                else:
                    freshness_score = 1
            elif content_type == "guide":
                # Guides: moderately time-sensitive
                if age_days <= 90:
                    freshness_score = 10
                elif age_days <= 180:
                    freshness_score = 7
                elif age_days <= 365:
                    freshness_score = 4
                else:
                    freshness_score = 2
            else:
                # Articles: standard decay
                if age_days <= 30:
                    freshness_score = 10
                elif age_days <= 90:
                    freshness_score = 8
                elif age_days <= 180:
                    freshness_score = 5
                elif age_days <= 365:
                    freshness_score = 3
                else:
                    freshness_score = 1

        # Generate recommendations
        recommendations = []

        if freshness_score < 5:
            recommendations.append("Content is stale - consider updating with current information")
        if age_days > 365:
            recommendations.append("Content is over a year old - review for accuracy")
        if not last_updated and pub_date and age_days > 30:
            recommendations.append("Add 'last updated' date to show content maintenance")

        # Check for dated references in content
        year_patterns = [
            f"{now.year - 2}",
            f"{now.year - 3}",
        ]
        for year in year_patterns:
            if year in content:
                recommendations.append(f"Review references to {year} - may need updating")

        result_data = {
            "freshness_score": freshness_score,
            "age_days": age_days,
            "content_type": content_type,
            "has_been_updated": update_date is not None,
            "recommendations": recommendations,
        }

        return AutomatorResult(
            success=True,
            data=result_data,
            metadata={
                "publish_date": publish_date,
                "last_updated": last_updated,
                "checked_at": now.isoformat(),
            },
        )
