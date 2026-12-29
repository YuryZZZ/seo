"""
Real-Time SERP Competitor Diffing & Structural Gap Analysis Engine.
Part of the Enterprise SEO/GEO Framework (TASK-081).

Provides pure standard-library analytical engine for benchmarking a candidate/target
page against top-ranking SERP competitors across word count, topical heading coverage,
GEO/schema features, informational gain, and structural gap scoring.
"""

from __future__ import annotations

import math
import re
import statistics
from typing import Dict, List, Optional, Set, Tuple

from src.api.schemas import (
    CompetitorDiffPriority,
    CompetitorDiffReport,
    CompetitorDiffRequest,
    CompetitorPageSnapshot,
    CompetitorRecommendation,
    FeatureMatrixGap,
    HeadingGapItem,
    TargetPageSnapshot,
    WordCountBenchmark,
    WordCountBenchmarkStatus,
)

# Core english stopwords for heading tokenization & topic clustering
STOPWORDS: Set[str] = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and",
    "any", "are", "aren't", "as", "at", "be", "because", "been", "before", "being",
    "below", "between", "both", "but", "by", "can", "can't", "cannot", "could",
    "couldn't", "did", "didn't", "do", "does", "doesn't", "doing", "don't", "down",
    "during", "each", "few", "for", "from", "further", "had", "hadn't", "has",
    "hasn't", "have", "haven't", "having", "he", "her", "here", "hers", "herself",
    "him", "himself", "his", "how", "i", "if", "in", "into", "is", "isn't", "it",
    "it's", "its", "itself", "let's", "me", "more", "most", "mustn't", "my",
    "myself", "no", "nor", "not", "of", "off", "on", "once", "only", "or", "other",
    "ought", "our", "ours", "ourselves", "out", "over", "own", "same", "shan't",
    "she", "should", "shouldn't", "so", "some", "such", "than", "that", "the",
    "their", "theirs", "them", "themselves", "then", "there", "these", "they",
    "this", "those", "through", "to", "too", "under", "until", "up", "very", "was",
    "wasn't", "we", "were", "weren't", "what", "when", "where", "which", "while",
    "who", "whom", "why", "with", "won't", "would", "wouldn't", "you", "your",
    "yours", "yourself", "yourselves", "vs", "versus", "guide", "complete", "overview",
}


class CompetitorDiffEngine:
    """
    Analytical engine for diffing candidate page against SERP competitors.
    Zero external dependencies; fully deterministic and high-performance.
    """

    @classmethod
    def normalize_text(cls, text: str) -> str:
        """Lowercases text, strips punctuation, and normalizes whitespaces."""
        if not text:
            return ""
        cleaned = re.sub(r"[^\w\s]", " ", text.lower())
        return re.sub(r"\s+", " ", cleaned).strip()

    @classmethod
    def tokenize(cls, text: str, remove_stopwords: bool = True) -> List[str]:
        """Tokenize text into alphanumeric words, filtering stopwords."""
        normalized = cls.normalize_text(text)
        if not normalized:
            return []
        tokens = [t for t in normalized.split() if len(t) > 1 and not t.isnumeric()]
        if remove_stopwords:
            tokens = [t for t in tokens if t not in STOPWORDS]
        return tokens

    @classmethod
    def compute_jaccard_similarity(cls, set1: Set[str], set2: Set[str]) -> float:
        """Compute Jaccard similarity coefficient between two token sets."""
        if not set1 or not set2:
            return 0.0
        intersection = len(set1.intersection(set2))
        union = len(set1.union(set2))
        if union == 0:
            return 0.0
        return round(intersection / union, 4)

    @classmethod
    def benchmark_word_count(
        cls, target_wc: int, competitor_wcs: List[int]
    ) -> WordCountBenchmark:
        """
        Compute word count benchmark statistics and status vs competitors.
        """
        if not competitor_wcs:
            return WordCountBenchmark(
                target_word_count=target_wc,
                competitor_avg=float(target_wc),
                competitor_median=float(target_wc),
                competitor_min=target_wc,
                competitor_max=target_wc,
                delta_vs_median=0,
                status=WordCountBenchmarkStatus.OPTIMAL,
            )

        avg_wc = round(sum(competitor_wcs) / len(competitor_wcs), 1)
        median_wc = round(float(statistics.median(competitor_wcs)), 1)
        min_wc = min(competitor_wcs)
        max_wc = max(competitor_wcs)
        delta = target_wc - int(median_wc)

        # Status:
        # Deficit if target is >20% below competitor median
        # Excess if target is >40% above competitor median
        # Otherwise optimal
        if median_wc > 0:
            pct_diff = delta / median_wc
            if pct_diff < -0.20:
                status = WordCountBenchmarkStatus.DEFICIT
            elif pct_diff > 0.40:
                status = WordCountBenchmarkStatus.EXCESS
            else:
                status = WordCountBenchmarkStatus.OPTIMAL
        else:
            status = WordCountBenchmarkStatus.OPTIMAL

        return WordCountBenchmark(
            target_word_count=target_wc,
            competitor_avg=avg_wc,
            competitor_median=median_wc,
            competitor_min=min_wc,
            competitor_max=max_wc,
            delta_vs_median=delta,
            status=status,
        )

    @classmethod
    def extract_heading_gaps(
        cls,
        target_headings: List[str],
        competitors: List[CompetitorPageSnapshot],
    ) -> Tuple[List[HeadingGapItem], List[str]]:
        """
        Analyze heading clusters across competitors.
        Returns:
            - missing_subtopics: Subtopics present in >= 2 competitors (or >= 50%) that target misses.
            - unique_target_angles: Headings in target that competitors lack.
        """
        if not competitors:
            return [], target_headings[:]

        # 1. Pre-tokenize target headings
        target_token_sets = [
            set(cls.tokenize(h, remove_stopwords=True)) for h in target_headings
        ]
        target_all_tokens: Set[str] = set()
        for s in target_token_sets:
            target_all_tokens.update(s)

        # 2. Cluster competitor headings across all competitors
        # Each cluster: {"representative": str, "competitors": Set[int], "headings": List[str], "tokens": Set[str]}
        clusters: List[Dict[str, Any]] = []

        for comp_idx, comp in enumerate(competitors):
            for h in comp.headings:
                h_tokens = set(cls.tokenize(h, remove_stopwords=True))
                if not h_tokens:
                    continue

                best_cluster = None
                best_sim = 0.0

                for cluster in clusters:
                    sim = cls.compute_jaccard_similarity(h_tokens, cluster["tokens"])
                    if sim > best_sim:
                        best_sim = sim
                        best_cluster = cluster

                # Merge into cluster if similarity >= 0.35
                if best_cluster is not None and best_sim >= 0.35:
                    best_cluster["competitors"].add(comp_idx)
                    best_cluster["headings"].append(h)
                    best_cluster["tokens"].update(h_tokens)
                else:
                    clusters.append({
                        "representative": h,
                        "competitors": {comp_idx},
                        "headings": [h],
                        "tokens": h_tokens,
                    })

        # Threshold frequency: >= 2 competitors (or >= 1 if only 1 competitor)
        threshold = 2 if len(competitors) >= 2 else 1

        missing_subtopics: List[HeadingGapItem] = []

        for cluster in clusters:
            freq = len(cluster["competitors"])
            if freq >= threshold:
                # Check if target covers this cluster
                covered = False
                for t_set in target_token_sets:
                    sim = cls.compute_jaccard_similarity(t_set, cluster["tokens"])
                    if sim >= 0.30:
                        covered = True
                        break

                if not covered:
                    missing_subtopics.append(
                        HeadingGapItem(
                            topic=cluster["representative"],
                            competitor_frequency=freq,
                            sample_headings=cluster["headings"][:3],
                            recommendation=(
                                f"Add an H2 section addressing '{cluster['representative']}' "
                                f"covered by {freq} top competitors to prevent topical search gaps."
                            ),
                        )
                    )

        # Sort missing subtopics descending by competitor frequency
        missing_subtopics.sort(key=lambda x: x.competitor_frequency, reverse=True)

        # 3. Identify unique target angles
        unique_target_angles: List[str] = []
        comp_all_headings: List[str] = []
        for c in competitors:
            comp_all_headings.extend(c.headings)

        comp_token_sets = [
            set(cls.tokenize(ch, remove_stopwords=True)) for ch in comp_all_headings
        ]

        for h in target_headings:
            h_tokens = set(cls.tokenize(h, remove_stopwords=True))
            if not h_tokens:
                continue

            max_overlap = 0.0
            for c_tokens in comp_token_sets:
                sim = cls.compute_jaccard_similarity(h_tokens, c_tokens)
                if sim > max_overlap:
                    max_overlap = sim

            # Unique angle if maximum similarity to any competitor heading is under 0.20
            if max_overlap < 0.20:
                unique_target_angles.append(h)

        return missing_subtopics, unique_target_angles

    @classmethod
    def evaluate_feature_matrix_gap(
        cls,
        target: TargetPageSnapshot,
        competitors: List[CompetitorPageSnapshot],
    ) -> FeatureMatrixGap:
        """
        Evaluate adoption rates of FAQ, data tables, BLUF, and Schema.org markup.
        """
        total = len(competitors)
        if total == 0:
            return FeatureMatrixGap(
                faq_coverage_competitors_pct=0.0,
                target_has_faq=target.has_faq,
                tables_coverage_competitors_pct=0.0,
                target_has_tables=target.has_tables,
                bluf_coverage_competitors_pct=0.0,
                target_has_bluf=target.has_bluf,
                missing_schema_types=[],
            )

        faq_count = sum(1 for c in competitors if c.has_faq)
        tables_count = sum(1 for c in competitors if c.has_tables)
        bluf_count = sum(1 for c in competitors if c.has_bluf)

        faq_pct = round((faq_count / total) * 100.0, 1)
        tables_pct = round((tables_count / total) * 100.0, 1)
        bluf_pct = round((bluf_count / total) * 100.0, 1)

        # Schema frequency across competitors
        schema_freq: Dict[str, int] = {}
        for c in competitors:
            for s in set(c.schema_types):
                schema_freq[s] = schema_freq.get(s, 0) + 1

        target_schemas = set(target.schema_types)
        missing_schemas = [
            st for st, count in schema_freq.items()
            if (count / total) >= 0.30 and st not in target_schemas
        ]
        missing_schemas.sort()

        return FeatureMatrixGap(
            faq_coverage_competitors_pct=faq_pct,
            target_has_faq=target.has_faq,
            tables_coverage_competitors_pct=tables_pct,
            target_has_tables=target.has_tables,
            bluf_coverage_competitors_pct=bluf_pct,
            target_has_bluf=target.has_bluf,
            missing_schema_types=missing_schemas,
        )

    @classmethod
    def compute_structural_gap_score(
        cls,
        benchmark: WordCountBenchmark,
        missing_subtopics: List[HeadingGapItem],
        feature_gap: FeatureMatrixGap,
        unique_angles: List[str],
        total_clusters_found: int,
    ) -> float:
        """
        Compute composite structural competitiveness score (0.0 to 100.0).
        Weights:
            - Word Count Alignment: 25 pts
            - Topical Subtopic Coverage: 35 pts
            - GEO / Feature & Schema Parity: 25 pts
            - Unique Informational Gain: 15 pts
        """
        # 1. Word count score (25 pts)
        if benchmark.status == WordCountBenchmarkStatus.OPTIMAL:
            wc_score = 25.0
        elif benchmark.status == WordCountBenchmarkStatus.EXCESS:
            wc_score = 20.0
        else:
            # Deficit: scaled proportionally
            if benchmark.competitor_median > 0:
                ratio = min(1.0, benchmark.target_word_count / benchmark.competitor_median)
                wc_score = round(ratio * 25.0, 1)
            else:
                wc_score = 25.0

        # 2. Topical subtopic coverage (35 pts)
        if total_clusters_found == 0:
            topic_score = 35.0
        else:
            covered_count = max(0, total_clusters_found - len(missing_subtopics))
            topic_score = round((covered_count / total_clusters_found) * 35.0, 1)

        # 3. Feature & Schema parity (25 pts)
        feat_score = 0.0

        # FAQ (9 pts)
        if feature_gap.target_has_faq:
            feat_score += 9.0
        elif feature_gap.faq_coverage_competitors_pct < 40.0:
            feat_score += 7.0  # Not widespread in SERP, minor impact
        else:
            feat_score += 2.0  # Missing common FAQ

        # Tables (8 pts)
        if feature_gap.target_has_tables:
            feat_score += 8.0
        elif feature_gap.tables_coverage_competitors_pct < 40.0:
            feat_score += 6.0
        else:
            feat_score += 2.0

        # Schema (8 pts)
        if not feature_gap.missing_schema_types:
            feat_score += 8.0
        else:
            penalty = len(feature_gap.missing_schema_types) * 3.0
            feat_score += max(0.0, 8.0 - penalty)

        # 4. Unique Informational Gain (15 pts)
        # Each unique angle grants 5 pts up to a max of 15 pts
        gain_score = min(15.0, len(unique_angles) * 5.0)

        total_score = wc_score + topic_score + feat_score + gain_score
        return round(min(100.0, max(0.0, total_score)), 1)

    @classmethod
    def generate_recommendations(
        cls,
        benchmark: WordCountBenchmark,
        missing_subtopics: List[HeadingGapItem],
        feature_gap: FeatureMatrixGap,
        unique_angles: List[str],
    ) -> List[CompetitorRecommendation]:
        """
        Synthesize prioritized recommendations from diff results.
        """
        recs: List[CompetitorRecommendation] = []

        # 1. Word count recommendation
        if benchmark.status == WordCountBenchmarkStatus.DEFICIT:
            recs.append(
                CompetitorRecommendation(
                    category="Content Depth",
                    priority=CompetitorDiffPriority.HIGH,
                    title="Expand Comprehensive Depth",
                    action=(
                        f"Target word count is {abs(benchmark.delta_vs_median)} words below "
                        f"competitor median ({int(benchmark.competitor_median)} words). "
                        "Expand coverage across core sections to match SERP depth expectations."
                    ),
                )
            )
        elif benchmark.status == WordCountBenchmarkStatus.EXCESS:
            recs.append(
                CompetitorRecommendation(
                    category="Content Efficiency",
                    priority=CompetitorDiffPriority.LOW,
                    title="Audit Content Conciseness",
                    action=(
                        f"Target content ({benchmark.target_word_count} words) is {benchmark.delta_vs_median} words "
                        f"above competitor median ({int(benchmark.competitor_median)} words). "
                        "Ensure no fluff or repetitive text impairs reading experience."
                    ),
                )
            )

        # 2. Missing Subtopics
        for gap in missing_subtopics[:4]:
            prio = (
                CompetitorDiffPriority.HIGH
                if gap.competitor_frequency >= 3
                else CompetitorDiffPriority.MEDIUM
            )
            recs.append(
                CompetitorRecommendation(
                    category="Topical Coverage",
                    priority=prio,
                    title=f"Cover Subtopic: {gap.topic}",
                    action=gap.recommendation,
                )
            )

        # 3. Schema Markup
        for schema in feature_gap.missing_schema_types:
            recs.append(
                CompetitorRecommendation(
                    category="Technical Schema",
                    priority=CompetitorDiffPriority.HIGH,
                    title=f"Implement {schema} Schema Markup",
                    action=(
                        f"Top competitors implement Schema.org/{schema}. Add JSON-LD {schema} "
                        "markup to qualify for rich snippet enhancements in search results."
                    ),
                )
            )

        # 4. Feature Matrix: FAQ
        if not feature_gap.target_has_faq and feature_gap.faq_coverage_competitors_pct >= 40.0:
            recs.append(
                CompetitorRecommendation(
                    category="GEO Readiness",
                    priority=CompetitorDiffPriority.MEDIUM,
                    title="Add FAQ Section with Schema",
                    action=(
                        f"{int(feature_gap.faq_coverage_competitors_pct)}% of competitors feature dedicated "
                        "FAQ sections. Include 3-5 structured FAQs to capture People Also Ask (PAA) boxes."
                    ),
                )
            )

        # 5. Feature Matrix: Comparison Tables
        if not feature_gap.target_has_tables and feature_gap.tables_coverage_competitors_pct >= 40.0:
            recs.append(
                CompetitorRecommendation(
                    category="Snippet Bait",
                    priority=CompetitorDiffPriority.MEDIUM,
                    title="Add Structured Comparison Table",
                    action=(
                        f"{int(feature_gap.tables_coverage_competitors_pct)}% of competitors display tables. "
                        "Add a data comparison or summary matrix to target table snippet positions."
                    ),
                )
            )

        # 6. Informational Gain
        if not unique_angles:
            recs.append(
                CompetitorRecommendation(
                    category="Information Gain",
                    priority=CompetitorDiffPriority.MEDIUM,
                    title="Introduce Original Perspectives or Data",
                    action=(
                        "All target headings match existing competitor outlines. Introduce original data, "
                        "proprietary benchmarks, or a unique expert angle to maximize Google Information Gain score."
                    ),
                )
            )

        return recs

    @classmethod
    def diff_competitors(cls, request: CompetitorDiffRequest) -> CompetitorDiffReport:
        """
        Execute full real-time SERP competitor diffing and return structured report.
        """
        target = request.target
        competitors = sorted(request.competitors, key=lambda c: c.rank_position)

        # 1. Word count benchmarking
        competitor_wcs = [c.word_count for c in competitors]
        wc_benchmark = cls.benchmark_word_count(target.word_count, competitor_wcs)

        # 2. Heading gap analysis & unique angles
        missing_subtopics, unique_angles = cls.extract_heading_gaps(
            target.headings, competitors
        )

        # 3. Feature matrix gap
        feature_gap = cls.evaluate_feature_matrix_gap(target, competitors)

        # 4. Calculate total topical clusters detected
        total_clusters = len(missing_subtopics)
        # Add clusters that were covered by target
        # Estimate covered clusters based on target headings not marked as unique
        covered_count = max(0, len(target.headings) - len(unique_angles))
        total_clusters_found = total_clusters + covered_count

        # 5. Composite structural gap score
        structural_score = cls.compute_structural_gap_score(
            benchmark=wc_benchmark,
            missing_subtopics=missing_subtopics,
            feature_gap=feature_gap,
            unique_angles=unique_angles,
            total_clusters_found=total_clusters_found,
        )

        # 6. Synthesize recommendations
        recommendations = cls.generate_recommendations(
            benchmark=wc_benchmark,
            missing_subtopics=missing_subtopics,
            feature_gap=feature_gap,
            unique_angles=unique_angles,
        )

        return CompetitorDiffReport(
            target_title=target.title,
            target_keyword=target.focus_keyword,
            competitors_analyzed=len(competitors),
            structural_gap_score=structural_score,
            word_count_benchmark=wc_benchmark,
            missing_subtopics=missing_subtopics,
            unique_target_angles=unique_angles,
            feature_matrix_gap=feature_gap,
            recommendations=recommendations,
        )
