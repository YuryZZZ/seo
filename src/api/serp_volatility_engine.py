"""Real-Time SERP Volatility, Algorithm Fluctuation & Rank Anomaly Engine (TASK-092).

Analyzes keyword ranking deltas, computes macro SERP turbulence indices (0.0 - 10.0),
detects statistical ranking anomalies via Z-score and IQR analysis, attributes fluctuations
to algorithmic updates vs site-wide technical defects vs SERP feature mutations,
and generates prioritized recovery recommendations.
"""

from datetime import datetime, timezone
import math
from typing import Any, Dict, List, Optional, Tuple

from src.api.schemas import (
    AnomalyAttribution,
    KeywordRankSnapshot,
    RankAnomalyItem,
    RankChangeType,
    SerpVolatilityAnalyzeRequest,
    SerpVolatilityAnalyzeResponse,
    SerpVolatilityThresholdsResponse,
    VolatilitySeverity,
)


class SerpVolatilityEngine:
    """Core mathematical engine for SERP turbulence tracking and rank anomaly detection."""

    @staticmethod
    def compute_delta(previous: Optional[int], current: Optional[int]) -> int:
        """Compute numeric position delta where positive is improvement and negative is decline."""
        if previous is not None and current is not None:
            return previous - current  # e.g., was 10, now 3 -> 10 - 3 = +7 improvement
        if previous is None and current is not None:
            # Newly entered top 100
            return max(1, 101 - current)
        if previous is not None and current is None:
            # Dropped out of top 100
            return -max(1, 101 - previous)
        return 0

    @staticmethod
    def classify_movement(snapshot: KeywordRankSnapshot, delta: int) -> RankChangeType:
        """Classify ranking shift into qualitative movement category."""
        if snapshot.ai_overview_displaced and delta <= 0:
            return RankChangeType.AI_DISPLACED
        if snapshot.previous_rank is None and snapshot.current_rank is not None:
            return RankChangeType.NEW_ENTRANT
        if snapshot.previous_rank is not None and snapshot.current_rank is None:
            return RankChangeType.LOST_FROM_TOP_100
        if delta >= 3:
            return RankChangeType.IMPROVED
        if delta <= -3:
            return RankChangeType.DECLINED
        return RankChangeType.STABLE

    @classmethod
    def calculate_volatility_score(
        cls,
        snapshots: List[KeywordRankSnapshot],
        deltas: List[int],
        include_serp_features: bool = True,
    ) -> Tuple[float, VolatilitySeverity]:
        """Compute composite 0.0 - 10.0 macro turbulence score and map to severity tier."""
        total = len(snapshots)
        if total == 0:
            return 0.0, VolatilitySeverity.CALM

        # Mean absolute position change
        abs_deltas = [abs(d) for d in deltas]
        mean_abs_delta = sum(abs_deltas) / total

        # Proportion of volatile keywords (shifted by 3+ positions or entered/dropped)
        volatile_count = sum(1 for d in abs_deltas if d >= 3)
        volatile_ratio = volatile_count / total

        # Severe shifts (shifted by 10+ positions or lost completely)
        severe_count = sum(1 for d in abs_deltas if d >= 10)
        severe_ratio = severe_count / total

        # AI Overview prevalence penalty if enabled
        ai_boost = 0.0
        if include_serp_features:
            ai_present_count = sum(1 for s in snapshots if s.ai_overview_present)
            ai_ratio = ai_present_count / total
            ai_displaced_count = sum(1 for s in snapshots if s.ai_overview_displaced)
            displaced_ratio = ai_displaced_count / total
            ai_boost = (ai_ratio * 0.8) + (displaced_ratio * 1.5)

        # Base composite formula:
        # 1. Mean delta contribution (0 to 4.0 points)
        delta_component = min(4.0, (mean_abs_delta / 12.0) * 4.0)
        # 2. Volatile ratio contribution (0 to 3.5 points)
        ratio_component = min(3.5, volatile_ratio * 3.5)
        # 3. Severe ratio contribution (0 to 2.5 points)
        severe_component = min(2.5, severe_ratio * 3.5)

        raw_score = delta_component + ratio_component + severe_component + ai_boost
        score = max(0.0, min(10.0, round(raw_score, 1)))

        if score >= 8.0:
            severity = VolatilitySeverity.STORMY
        elif score >= 5.0:
            severity = VolatilitySeverity.HIGH
        elif score >= 3.0:
            severity = VolatilitySeverity.MODERATE
        else:
            severity = VolatilitySeverity.CALM

        return score, severity

    @classmethod
    def attribute_macro_cause(
        cls,
        snapshots: List[KeywordRankSnapshot],
        deltas: List[int],
        improved: int,
        declined: int,
        lost: int,
        ai_displaced: int,
    ) -> AnomalyAttribution:
        """Infer primary macro driver of portfolio-wide rank movements."""
        total = len(snapshots)
        if total == 0:
            return AnomalyAttribution.ISOLATED_PAGE_REGRESSION

        # Check if AI Overview displacement dominates drops
        if ai_displaced >= max(2, int((declined + lost + 1) * 0.40)):
            return AnomalyAttribution.SERP_LAYOUT_MUTATION

        # Check if drops are overwhelmingly site-wide (>65% of all moved keywords dropped, with few/no gains)
        moved_count = improved + declined + lost
        if moved_count > 0:
            drop_ratio = (declined + lost) / moved_count
            if drop_ratio >= 0.75 and (declined + lost) >= max(3, int(total * 0.35)):
                return AnomalyAttribution.SITE_WIDE_TECHNICAL_DROP

        # Check if fluctuations are widespread with both winners and losers
        if (improved >= 2 and (declined + lost) >= 2) or moved_count >= max(4, int(total * 0.40)):
            return AnomalyAttribution.MACRO_ALGORITHMIC_UPDATE

        return AnomalyAttribution.ISOLATED_PAGE_REGRESSION

    @classmethod
    def detect_anomalies(
        cls,
        snapshots: List[KeywordRankSnapshot],
        deltas: List[int],
        z_threshold: float = 2.0,
        macro_cause: AnomalyAttribution = AnomalyAttribution.MACRO_ALGORITHMIC_UPDATE,
    ) -> List[RankAnomalyItem]:
        """Detect statistical outliers and critical ranking collapses using Z-scores and heuristics."""
        total = len(snapshots)
        if total == 0:
            return []

        # Calculate mean and sample standard deviation of deltas
        mean = sum(deltas) / total
        variance = sum((d - mean) ** 2 for d in deltas) / max(1, total - 1)
        stdev = math.sqrt(variance) if variance > 0 else 0.0

        anomalies: List[RankAnomalyItem] = []

        for snapshot, delta in zip(snapshots, deltas):
            # Compute Z-score
            z_score = round((delta - mean) / stdev, 2) if stdev > 0 else 0.0
            change_type = cls.classify_movement(snapshot, delta)

            # Check if this keyword qualifies as an anomaly
            is_anomaly = False
            anomaly_severity = VolatilitySeverity.MODERATE
            action = "Monitor ranking stability over the next 48 hours."
            desc = f"Observed position shift of {delta:+d} positions."

            # Scenario 1: AI Overview Displaced
            if change_type == RankChangeType.AI_DISPLACED:
                is_anomaly = True
                anomaly_severity = VolatilitySeverity.HIGH
                attr = AnomalyAttribution.SERP_LAYOUT_MUTATION
                desc = f"Keyword '{snapshot.keyword}' was displaced below the fold by Google AI Overview insertion."
                action = "Optimize for concise direct-answer BLUF summaries and structured data to earn AI Overview citation inclusion."

            # Scenario 2: Complete drop-off from top 100
            elif change_type == RankChangeType.LOST_FROM_TOP_100:
                is_anomaly = True
                anomaly_severity = VolatilitySeverity.STORMY
                attr = macro_cause
                desc = f"Keyword '{snapshot.keyword}' dropped completely out of top 100 (previously rank #{snapshot.previous_rank})."
                action = "Inspect URL HTTP response codes, canonical tags, noindex robots directives, and search console manual actions."

            # Scenario 3: Significant drop >= 10 positions
            elif delta <= -10:
                is_anomaly = True
                anomaly_severity = VolatilitySeverity.HIGH if delta > -20 else VolatilitySeverity.STORMY
                attr = macro_cause
                desc = f"Severe rank drop of {delta} positions (from #{snapshot.previous_rank} to #{snapshot.current_rank})."
                action = "Perform content diff against newly promoted top 3 competitors to identify missing semantic subtopics or user intent shifts."

            # Scenario 4: Statistical outlier by Z-score (declines only)
            elif z_score <= -z_threshold and delta < 0:
                is_anomaly = True
                anomaly_severity = VolatilitySeverity.HIGH
                attr = macro_cause
                desc = f"Statistical rank outlier (Z-score: {z_score:.2f}, delta: {delta}). Movement deviates significantly from portfolio baseline."
                action = "Audit target page Core Web Vitals, internal link equity, and search intent alignment."

            # Scenario 5: Extreme positive leap (+15 or more)
            elif delta >= 15:
                is_anomaly = True
                anomaly_severity = VolatilitySeverity.HIGH
                attr = AnomalyAttribution.MACRO_ALGORITHMIC_UPDATE
                desc = f"Breakthrough ranking surge of +{delta} positions (from #{snapshot.previous_rank or 'Unranked'} to #{snapshot.current_rank})."
                action = "Fortify ranking page with supplemental internal links and ensure freshness to preserve algorithmic gains."

            if is_anomaly:
                anomalies.append(
                    RankAnomalyItem(
                        keyword=snapshot.keyword,
                        url=snapshot.url,
                        previous_rank=snapshot.previous_rank,
                        current_rank=snapshot.current_rank,
                        rank_delta=delta,
                        z_score=z_score,
                        change_type=change_type,
                        attribution=attr,
                        severity=anomaly_severity,
                        description=desc,
                        recommended_action=action,
                    )
                )

        # Sort anomalies by magnitude of negative delta first (most critical first)
        anomalies.sort(key=lambda a: a.rank_delta)
        return anomalies

    @classmethod
    def compute_distribution(cls, deltas: List[int]) -> Dict[str, int]:
        """Group numeric deltas into standard reporting distribution buckets."""
        buckets = {
            "+10+": 0,
            "+4 to +9": 0,
            "+1 to +3": 0,
            "stable (0)": 0,
            "-1 to -3": 0,
            "-4 to -9": 0,
            "-10+": 0,
        }
        for d in deltas:
            if d >= 10:
                buckets["+10+"] += 1
            elif 4 <= d <= 9:
                buckets["+4 to +9"] += 1
            elif 1 <= d <= 3:
                buckets["+1 to +3"] += 1
            elif d == 0:
                buckets["stable (0)"] += 1
            elif -3 <= d <= -1:
                buckets["-1 to -3"] += 1
            elif -9 <= d <= -4:
                buckets["-4 to -9"] += 1
            else:
                buckets["-10+"] += 1
        return buckets

    @classmethod
    def generate_recommendations(
        cls,
        volatility_score: float,
        severity: VolatilitySeverity,
        macro_cause: AnomalyAttribution,
        anomalies: List[RankAnomalyItem],
        ai_displaced_count: int,
    ) -> List[str]:
        """Synthesize prioritized, actionable strategic recommendations."""
        recs: List[str] = []

        if severity == VolatilitySeverity.STORMY:
            recs.append(
                "CRITICAL: Unprecedented SERP turbulence detected (Score >= 8.0). "
                "Freeze production sitewide structural or URL changes while search engine indices settle."
            )
        elif severity == VolatilitySeverity.HIGH:
            recs.append(
                "HIGH VOLATILITY: Major ranking fluctuations in progress. "
                "Verify server uptime, DNS resolution, and Google Search Console crawl errors immediately."
            )

        if macro_cause == AnomalyAttribution.SITE_WIDE_TECHNICAL_DROP:
            recs.append(
                "URGENT TECHNICAL AUDIT: Pattern indicates systemic site-wide decline rather than broad algorithm rollout. "
                "Check for recent deployment issues: canonical tag mutations, unintended noindex directives, or robots.txt disallows."
            )
        elif macro_cause == AnomalyAttribution.MACRO_ALGORITHMIC_UPDATE:
            recs.append(
                "ALGORITHM UPDATE RECOVERY: Symmetrical multi-URL volatility suggests Google Core or Helpful Content update rollout. "
                "Audit E-E-A-T credentials, primary author attributions, and purge shallow unhelpful programmatic content."
            )
        elif macro_cause == AnomalyAttribution.SERP_LAYOUT_MUTATION:
            recs.append(
                "SERP LAYOUT ADAPTATION: Traffic and rank loss are driven by generative AI Overview expansions pushing organic results down. "
                "Format core conclusions into high-visibility BLUF blocks, data tables, and FAQ schemas to capture AI citations."
            )

        if ai_displaced_count > 0:
            recs.append(
                f"AI OVERVIEW DEFENSE: {ai_displaced_count} key terms experienced pixel displacement. "
                "Restructure top sections with bulleted answers directly answering informational intent."
            )

        if any(a.change_type == RankChangeType.LOST_FROM_TOP_100 for a in anomalies):
            recs.append(
                "DEINDEXATION RESCUE: One or more tracked keywords completely fell off the top 100. "
                "Run URL Inspection API via Google Search Console to verify whether target URLs remain indexed."
            )

        if not recs:
            recs.append("ORGANIC SERP EQUILIBRIUM: Rankings are stable within normal baseline variance. Maintain active content publishing schedule.")

        return recs

    @classmethod
    def analyze(cls, request: SerpVolatilityAnalyzeRequest) -> SerpVolatilityAnalyzeResponse:
        """Execute full SERP volatility computation and anomaly identification."""
        snapshots = request.snapshots
        deltas = [cls.compute_delta(s.previous_rank, s.current_rank) for s in snapshots]

        improved_count = sum(1 for d in deltas if d >= 3)
        declined_count = sum(1 for d in deltas if d <= -3)
        stable_count = sum(1 for d in deltas if -2 <= d <= 2)
        new_entrants_count = sum(1 for s in snapshots if s.previous_rank is None and s.current_rank is not None)
        lost_count = sum(1 for s in snapshots if s.previous_rank is not None and s.current_rank is None)
        ai_displaced_count = sum(1 for s in snapshots if s.ai_overview_displaced)

        score, severity = cls.calculate_volatility_score(
            snapshots,
            deltas,
            include_serp_features=request.include_serp_features,
        )

        macro_cause = cls.attribute_macro_cause(
            snapshots=snapshots,
            deltas=deltas,
            improved=improved_count,
            declined=declined_count,
            lost=lost_count,
            ai_displaced=ai_displaced_count,
        )

        anomalies = cls.detect_anomalies(
            snapshots=snapshots,
            deltas=deltas,
            z_threshold=request.z_score_threshold,
            macro_cause=macro_cause,
        )

        distribution = cls.compute_distribution(deltas)

        recommendations = cls.generate_recommendations(
            volatility_score=score,
            severity=severity,
            macro_cause=macro_cause,
            anomalies=anomalies,
            ai_displaced_count=ai_displaced_count,
        )

        return SerpVolatilityAnalyzeResponse(
            volatility_score=score,
            severity=severity,
            total_keywords_tracked=len(snapshots),
            improved_count=improved_count,
            declined_count=declined_count,
            stable_count=stable_count,
            new_entrants_count=new_entrants_count,
            lost_count=lost_count,
            ai_displaced_count=ai_displaced_count,
            macro_attribution=macro_cause,
            anomalies=anomalies,
            distribution_summary=distribution,
            recommendations=recommendations,
            analyzed_at=datetime.now(timezone.utc),
        )

    @staticmethod
    def get_thresholds() -> SerpVolatilityThresholdsResponse:
        """Return reference dictionary for volatility bands and diagnostic rules."""
        bands = {
            "calm": {
                "score_range": "0.0 - 2.9",
                "label": "Calm Baseline",
                "description": "Minimal organic rank shifts; normal search index variance (<15% of keywords shifted).",
            },
            "moderate": {
                "score_range": "3.0 - 4.9",
                "label": "Moderate Flux",
                "description": "Typical day-to-day search movements across competing domains (15% - 35% of keywords shifted).",
            },
            "high": {
                "score_range": "5.0 - 7.9",
                "label": "High Turbulence",
                "description": "Significant algorithmic testing or ongoing search core rollout (35% - 60% of keywords shifted).",
            },
            "stormy": {
                "score_range": "8.0 - 10.0",
                "label": "Stormy / Unprecedented",
                "description": "Massive systemic upheaval across organic SERPs; major Google Core update or severe site-wide penalty (>60% shifted).",
            },
        }

        classification_rules = {
            "improved": "Position improved by 3 or more ranks (delta >= +3).",
            "declined": "Position dropped by 3 or more ranks (delta <= -3).",
            "stable": "Position shifted by -2 to +2 ranks inclusive.",
            "new_entrant": "Keyword unranked in previous cycle that appeared in top 100.",
            "lost_from_top_100": "Keyword previously in top 100 that dropped beyond rank 100.",
            "ai_displaced": "Organic position maintained or lowered while newly inserted Google AI Overview pushes page below the fold.",
        }

        attribution_criteria = {
            "site_wide_technical_drop": "Over 75% of ranking movements are negative across diverse URLs without corresponding positive gains.",
            "macro_algorithmic_update": "Widespread two-way volatility with both significant gains and losses across multiple topic clusters.",
            "serp_layout_mutation": "Rankings drop is dominated by AI Overview or SERP feature block insertions displacing organic snippets.",
            "isolated_page_regression": "Ranking drops are confined to a single URL or isolated content page while overall portfolio remains steady.",
        }

        return SerpVolatilityThresholdsResponse(
            severity_bands=bands,
            change_classification_rules=classification_rules,
            attribution_criteria=attribution_criteria,
        )
