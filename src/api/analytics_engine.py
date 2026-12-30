"""Enterprise SEO & GEO Analytics Engine (TASK-116).

Provides multi-source data harmonization between Google Search Console (GSC)
and Google Analytics 4 (GA4), Generative Engine Optimization (GEO) referral attribution,
statistical anomaly detection (Z-scores and IQR bounds), query opportunity quadrant
classification, and prioritized prescriptive remediations.
"""

from datetime import datetime, timezone
import math
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from src.api.schemas import (
    AnalyticsAuditRequest,
    AnalyticsAuditResponse,
    AnalyticsAnomalyRequest,
    AnalyticsAnomalyResponse,
    GeoAttributionRequest,
    GeoAttributionResponse,
    AnalyticsStandardsResponse,
    AnalyticsRecord,
    TimeSeriesMetric,
    ReferralRecord,
    AnalyticsAnomaly,
    QueryPerformanceSummary,
    PagePerformanceSummary,
    GeoEngineDetail,
    GeoAttributionSummary,
    ActionableRemediation,
    AnalyticsMetricType,
    AnomalySeverity,
    AnomalyType,
    PerformanceQuadrant,
    GeoEngineSource,
)


class EnterpriseAnalyticsEngine:
    """Core analytical intelligence engine for enterprise SEO & GEO performance."""

    # Authoritative Google SERP organic CTR benchmarks (Positions 1 through 10)
    SERP_CTR_BENCHMARKS: Dict[int, float] = {
        1: 0.320,  # 32.0%
        2: 0.160,  # 16.0%
        3: 0.100,  # 10.0%
        4: 0.070,  # 7.0%
        5: 0.050,  # 5.0%
        6: 0.035,  # 3.5%
        7: 0.025,  # 2.5%
        8: 0.020,  # 2.0%
        9: 0.015,  # 1.5%
        10: 0.012,  # 1.2%
    }

    # GA4 Engagement benchmarks by industry vertical
    INDUSTRY_ENGAGEMENT_BENCHMARKS: Dict[str, Dict[str, float]] = {
        "general": {"bounce_rate": 0.45, "engagement_time_sec": 75.0, "conversion_rate": 0.025},
        "ecommerce": {"bounce_rate": 0.40, "engagement_time_sec": 95.0, "conversion_rate": 0.028},
        "saas": {"bounce_rate": 0.48, "engagement_time_sec": 120.0, "conversion_rate": 0.032},
        "publishing": {"bounce_rate": 0.55, "engagement_time_sec": 60.0, "conversion_rate": 0.015},
        "b2b": {"bounce_rate": 0.50, "engagement_time_sec": 110.0, "conversion_rate": 0.020},
    }

    # Known AI engine domain signatures
    GEO_ENGINE_SIGNATURES: Dict[str, GeoEngineSource] = {
        "chatgpt.com": GeoEngineSource.CHATGPT,
        "chat.openai.com": GeoEngineSource.CHATGPT,
        "openai.com": GeoEngineSource.CHATGPT,
        "perplexity.ai": GeoEngineSource.PERPLEXITY,
        "claude.ai": GeoEngineSource.CLAUDE,
        "anthropic.com": GeoEngineSource.CLAUDE,
        "copilot.microsoft.com": GeoEngineSource.COPILOT,
        "bing.com/chat": GeoEngineSource.COPILOT,
        "gemini.google.com": GeoEngineSource.GEMINI,
        "bard.google.com": GeoEngineSource.GEMINI,
    }

    # AI bot user-agent pattern matchers
    AI_BOT_PATTERNS = [
        re.compile(r"PerplexityBot", re.IGNORECASE),
        re.compile(r"GPTBot", re.IGNORECASE),
        re.compile(r"ClaudeBot", re.IGNORECASE),
        re.compile(r"Claude-Web", re.IGNORECASE),
        re.compile(r"Applebot-Extended", re.IGNORECASE),
        re.compile(r"Google-Extended", re.IGNORECASE),
        re.compile(r"Amazonbot", re.IGNORECASE),
        re.compile(r"ByteSpider", re.IGNORECASE),
        re.compile(r"cohere-ai", re.IGNORECASE),
    ]

    @classmethod
    def audit_performance(cls, request: AnalyticsAuditRequest) -> AnalyticsAuditResponse:
        """Executes a full multi-channel SEO & GEO audit and correlation analysis."""
        records = request.records or []
        total_records = len(records)
        now_iso = datetime.now(timezone.utc).isoformat()

        if total_records == 0:
            return AnalyticsAuditResponse(
                site_url=request.site_url,
                audit_timestamp=now_iso,
                total_records_analyzed=0,
                total_clicks=0,
                total_impressions=0,
                overall_ctr=0.0,
                average_position=0.0,
                total_sessions=0,
                average_bounce_rate=0.0,
                average_engagement_time_sec=0.0,
                total_conversions=0,
                overall_conversion_rate=0.0,
                composite_analytics_score=50.0,
                health_rating="NEEDS_ATTENTION",
                quadrant_counts={},
                top_queries=[],
                top_pages=[],
                anomalies=[],
                geo_attribution=None,
                remediations=[
                    ActionableRemediation(
                        remediation_id="REM-NO-DATA",
                        priority=AnomalySeverity.MEDIUM,
                        category="DATA_INGESTION",
                        title="Connect GSC and GA4 Ingestion Streams",
                        action="No performance records were submitted. Ingest query and page data from GSC and GA4.",
                        target=request.site_url,
                        projected_impact="Enables full algorithmic diagnostics and opportunity discovery",
                    )
                ],
            )

        # 1. Aggregate GSC and GA4 totals
        total_clicks = sum(r.clicks for r in records)
        total_impressions = sum(r.impressions for r in records)
        overall_ctr = round(total_clicks / total_impressions, 4) if total_impressions > 0 else 0.0

        if total_impressions > 0:
            average_position = round(sum(r.position * r.impressions for r in records) / total_impressions, 2)
        else:
            average_position = round(sum(r.position for r in records) / total_records, 2)

        total_sessions = sum(r.sessions for r in records)
        if total_sessions > 0:
            average_bounce_rate = round(sum(r.bounce_rate * r.sessions for r in records) / total_sessions, 4)
            average_engagement_time_sec = round(sum(r.engagement_time_sec * r.sessions for r in records) / total_sessions, 1)
        else:
            average_bounce_rate = round(sum(r.bounce_rate for r in records) / total_records, 4)
            average_engagement_time_sec = round(sum(r.engagement_time_sec for r in records) / total_records, 1)

        total_conversions = sum(r.conversions for r in records)
        overall_conversion_rate = round(total_conversions / total_sessions, 4) if total_sessions > 0 else 0.0

        # 2. Query Opportunity Quadrant Analysis
        query_summaries: List[QueryPerformanceSummary] = []
        quadrant_counts = {
            PerformanceQuadrant.WINNER.value: 0,
            PerformanceQuadrant.CTR_QUICK_WIN.value: 0,
            PerformanceQuadrant.STRIKING_DISTANCE.value: 0,
            PerformanceQuadrant.UNDERPERFORMER.value: 0,
        }

        query_records = [r for r in records if r.query and r.query.strip()]
        for r in query_records:
            q_summary = cls._evaluate_query_quadrant(r)
            query_summaries.append(q_summary)
            quadrant_counts[q_summary.quadrant.value] += 1

        # Sort queries by opportunity score descending
        query_summaries.sort(key=lambda q: q.opportunity_score, reverse=True)

        # 3. Landing Page Performance Analysis
        page_summaries = cls._evaluate_page_performance(records, request.industry or "general")

        # 4. Anomaly Detection (Baseline comparison or statistical outliers)
        anomalies = cls._detect_audit_anomalies(records, request.baseline_records, request.anomaly_sensitivity)

        # 5. Generative AI & GEO Referral Attribution
        geo_attribution = None
        if request.referral_records:
            geo_req = GeoAttributionRequest(
                referrals=request.referral_records,
                total_organic_sessions=total_sessions,
            )
            geo_res = cls.attribute_geo_referrals(geo_req)
            geo_attribution = geo_res.summary

        # 6. Actionable Prescriptive Remediation Generation
        remediations = cls._generate_remediations(query_summaries, page_summaries, anomalies, geo_attribution)

        # 7. Composite Analytics Health Scoring
        composite_score, health_rating = cls._compute_composite_score(
            overall_ctr=overall_ctr,
            average_position=average_position,
            average_bounce_rate=average_bounce_rate,
            average_engagement_time=average_engagement_time_sec,
            anomalies=anomalies,
            industry=request.industry or "general",
        )

        return AnalyticsAuditResponse(
            site_url=request.site_url,
            audit_timestamp=now_iso,
            total_records_analyzed=total_records,
            total_clicks=total_clicks,
            total_impressions=total_impressions,
            overall_ctr=overall_ctr,
            average_position=average_position,
            total_sessions=total_sessions,
            average_bounce_rate=average_bounce_rate,
            average_engagement_time_sec=average_engagement_time_sec,
            total_conversions=total_conversions,
            overall_conversion_rate=overall_conversion_rate,
            composite_analytics_score=composite_score,
            health_rating=health_rating,
            quadrant_counts=quadrant_counts,
            top_queries=query_summaries[:25],
            top_pages=page_summaries[:25],
            anomalies=anomalies,
            geo_attribution=geo_attribution,
            remediations=remediations,
        )

    @classmethod
    def detect_anomalies(cls, request: AnalyticsAnomalyRequest) -> AnalyticsAnomalyResponse:
        """Performs Z-score and percentage deviation statistical anomaly detection on time-series metrics."""
        metrics_by_name: Dict[AnalyticsMetricType, List[TimeSeriesMetric]] = {}
        for m in request.metrics:
            metrics_by_name.setdefault(m.metric_name, []).append(m)

        detected_anomalies: List[AnalyticsAnomaly] = []
        statistical_summary: Dict[str, Any] = {}

        for metric_name, series in metrics_by_name.items():
            values = [m.value for m in series]
            count = len(values)

            mean_val = sum(values) / count
            variance = sum((v - mean_val) ** 2 for v in values) / count
            std_dev = math.sqrt(variance)

            statistical_summary[metric_name.value] = {
                "count": count,
                "mean": round(mean_val, 4),
                "std_dev": round(std_dev, 4),
                "min": round(min(values), 4),
                "max": round(max(values), 4),
            }

            # Check for outliers via Z-score
            for m in series:
                z_score = (m.value - mean_val) / std_dev if std_dev > 1e-9 else 0.0
                if abs(z_score) >= request.sensitivity:
                    deviation_pct = (
                        round(((m.value - mean_val) / mean_val) * 100.0, 2)
                        if abs(mean_val) > 1e-9
                        else 0.0
                    )
                    severity = (
                        AnomalySeverity.CRITICAL
                        if (abs(z_score) >= 3.0 or abs(deviation_pct) >= 80.0)
                        else (
                            AnomalySeverity.HIGH
                            if (abs(z_score) >= 2.5 or abs(deviation_pct) >= 50.0)
                            else AnomalySeverity.MEDIUM
                        )
                    )

                    anomaly_type = cls._classify_series_anomaly_type(metric_name, m.value, mean_val)
                    detected_anomalies.append(
                        AnalyticsAnomaly(
                            anomaly_id=f"ANOM-{metric_name.value.upper()}-{m.date}",
                            metric=metric_name,
                            anomaly_type=anomaly_type,
                            severity=severity,
                            detected_value=round(m.value, 4),
                            expected_value=round(mean_val, 4),
                            deviation_pct=deviation_pct,
                            z_score=round(z_score, 2),
                            description=f"Statistically significant {anomaly_type.value} on {m.date} ({round(m.value, 2)} vs expected {round(mean_val, 2)}, Z={round(z_score, 2)}).",
                            affected_dimension=f"date: {m.date}",
                            remediation_advice=cls._get_anomaly_remediation(anomaly_type, metric_name),
                        )
                    )

        # If baseline metrics are provided, perform cross-period deviation check
        if request.baseline_metrics:
            baseline_anomalies = cls._compare_series_to_baseline(
                request.metrics, request.baseline_metrics
            )
            detected_anomalies.extend(baseline_anomalies)

        has_critical = any(a.severity == AnomalySeverity.CRITICAL for a in detected_anomalies)

        return AnalyticsAnomalyResponse(
            anomalies_detected=len(detected_anomalies),
            has_critical_anomaly=has_critical,
            anomalies=detected_anomalies,
            statistical_summary=statistical_summary,
        )

    @classmethod
    def attribute_geo_referrals(cls, request: GeoAttributionRequest) -> GeoAttributionResponse:
        """Parses inbound referral visits, identifies AI/GEO search engines, and estimates GEO attribution."""
        referrals = request.referrals or []
        engine_buckets: Dict[GeoEngineSource, Dict[str, Any]] = {
            s: {
                "sessions": 0,
                "engagement_sum": 0.0,
                "conversions": 0,
            }
            for s in GeoEngineSource
        }

        top_landing_pages: Dict[str, int] = {}
        bot_agents: set = set()

        for ref in referrals:
            source = ref.source or cls._classify_referrer(ref.referrer_url)
            sessions = ref.sessions
            engine_buckets[source]["sessions"] += sessions
            engine_buckets[source]["engagement_sum"] += ref.avg_engagement_time_sec * sessions
            engine_buckets[source]["conversions"] += ref.conversions

            # Track cited landing pages
            if ref.target_url:
                top_landing_pages[ref.target_url] = top_landing_pages.get(ref.target_url, 0) + sessions

            # Inspect user agent
            if ref.user_agent:
                for pat in cls.AI_BOT_PATTERNS:
                    if pat.search(ref.user_agent):
                        bot_agents.add(pat.pattern)

        total_geo_sessions = sum(b["sessions"] for b in engine_buckets.values())
        total_organic = request.total_organic_sessions or total_geo_sessions
        geo_share_pct = round((total_geo_sessions / total_organic) * 100.0, 2) if total_organic > 0 else 0.0

        # Build engine details
        engine_details: List[GeoEngineDetail] = []
        for eng_source, data in engine_buckets.items():
            sess = data["sessions"]
            if sess > 0:
                share = round((sess / total_geo_sessions) * 100.0, 2) if total_geo_sessions > 0 else 0.0
                avg_eng = round(data["engagement_sum"] / sess, 1)
                convs = data["conversions"]
                conv_rate = round(convs / sess, 4)
                engine_details.append(
                    GeoEngineDetail(
                        engine=eng_source,
                        referral_sessions=sess,
                        share_pct=share,
                        avg_engagement_time_sec=avg_eng,
                        conversions=convs,
                        conversion_rate=conv_rate,
                    )
                )

        # Sort engines by sessions descending
        engine_details.sort(key=lambda d: d.referral_sessions, reverse=True)
        top_engine = engine_details[0].engine if engine_details else None

        # Sorted top cited landing pages
        sorted_pages = [p for p, _ in sorted(top_landing_pages.items(), key=lambda x: x[1], reverse=True)]

        # AI readiness score calculation
        # Factors: diversity of AI engines (max 40), engagement duration (max 30), bot presence (max 30)
        source_count = len(engine_details)
        diversity_score = min(40.0, source_count * 10.0)
        avg_all_eng = (
            sum(d.avg_engagement_time_sec * d.referral_sessions for d in engine_details) / total_geo_sessions
            if total_geo_sessions > 0
            else 0.0
        )
        engagement_score = min(30.0, (avg_all_eng / 60.0) * 15.0)
        bot_score = min(30.0, len(bot_agents) * 10.0)
        ai_readiness_score = round(min(100.0, diversity_score + engagement_score + bot_score), 1)

        recommendations = [
            "Implement high-visibility Schema.org structured data (Article, FAQPage, Organization) to facilitate LLM entity extraction.",
            "Format page summaries using BLUF (Bottom Line Up Front) direct answer structures under 58 words for AI Overview capture.",
            "Ensure robots.txt permits authorized AI crawling agents (e.g. GPTBot, PerplexityBot) to maintain generative citation indexation.",
            "Enrich informational pages with authoritative citations, data tables, and distinct key takeaways.",
        ]

        summary = GeoAttributionSummary(
            total_geo_sessions=total_geo_sessions,
            total_organic_sessions=total_organic,
            geo_share_pct=geo_share_pct,
            top_engine=top_engine,
            engines=engine_details,
            top_cited_landing_pages=sorted_pages[:10],
            ai_search_readiness_score=ai_readiness_score,
        )

        return GeoAttributionResponse(
            summary=summary,
            detected_sources_count=source_count,
            ai_bot_agents_detected=sorted(list(bot_agents)),
            recommendations=recommendations,
        )

    @classmethod
    def get_analytics_standards(cls) -> AnalyticsStandardsResponse:
        """Returns standard CTR benchmark curves, engagement metrics, and anomaly detection rules."""
        return AnalyticsStandardsResponse(
            serp_ctr_benchmarks=cls.SERP_CTR_BENCHMARKS,
            engagement_benchmarks=cls.INDUSTRY_ENGAGEMENT_BENCHMARKS,
            anomaly_rules={
                "traffic_drop": "Clicks drop > 20% compared to baseline or Z-score < -2.0",
                "impression_spike": "Impressions surge > 50% without commensurate click increase (CTR dilution)",
                "ctr_collapse": "Observed CTR drops > 30% below expected position benchmark",
                "ranking_slip": "Average ranking position degrades by more than 3.0 positions",
                "engagement_deficit": "Bounce rate exceeds 75% or engagement time is < 30 seconds",
            },
            quadrant_definitions={
                "winner": "High impressions and position <= 3 with healthy CTR exceeding 80% of benchmark",
                "ctr_quick_win": "Position <= 10 with high impressions but CTR significantly underperforming benchmark",
                "striking_distance": "Positions 4 to 15 with moderate impressions representing high ranking uplift potential",
                "underperformer": "Positions > 15 or low impressions and low CTR requiring structural overhaul or consolidation",
            },
            supported_geo_engines=[e.value for e in GeoEngineSource],
        )

    # --------------------------------------------------------------------------
    # Internal Evaluation & Helper Methods
    # --------------------------------------------------------------------------

    @classmethod
    def _evaluate_query_quadrant(cls, r: AnalyticsRecord) -> QueryPerformanceSummary:
        pos_int = max(1, min(10, int(round(r.position)))) if r.position > 0 else 10
        expected_ctr = cls.SERP_CTR_BENCHMARKS.get(pos_int, 0.012)
        ctr_gap = round(r.ctr - expected_ctr, 4)

        if r.position <= 3.0 and r.ctr >= expected_ctr * 0.8:
            quadrant = PerformanceQuadrant.WINNER
            action = "Maintain topical depth, monitor SERP features, and defend top-3 ranking position."
        elif r.impressions >= 100 and r.position <= 10.0 and r.ctr < expected_ctr * 0.8:
            quadrant = PerformanceQuadrant.CTR_QUICK_WIN
            action = "Rewrite title tag and meta description with high-CTR power triggers, numbers, or bracketed hooks."
        elif 3.0 < r.position <= 15.0:
            quadrant = PerformanceQuadrant.STRIKING_DISTANCE
            action = "Optimize H2 headings, inject targeted internal links from top-authority pages, and enrich schema."
        else:
            quadrant = PerformanceQuadrant.UNDERPERFORMER
            action = "Audit keyword search intent alignment, expand comprehensive content, or consolidate via 301 redirect."

        # Opportunity Score calculation (0 to 100)
        # Driven by: impressions volume and positive CTR gap potential
        potential_clicks = max(0.0, (expected_ctr - r.ctr) * r.impressions)
        log_imp = math.log10(max(1, r.impressions))
        raw_opp = (potential_clicks * 2.5) + (log_imp * 10.0)
        opp_score = round(max(0.0, min(100.0, raw_opp)), 1)

        return QueryPerformanceSummary(
            query=r.query or "",
            clicks=r.clicks,
            impressions=r.impressions,
            ctr=r.ctr,
            position=r.position,
            quadrant=quadrant,
            expected_ctr=expected_ctr,
            ctr_gap=ctr_gap,
            opportunity_score=opp_score,
            recommended_action=action,
        )

    @classmethod
    def _evaluate_page_performance(
        cls, records: List[AnalyticsRecord], industry: str
    ) -> List[PagePerformanceSummary]:
        url_map: Dict[str, List[AnalyticsRecord]] = {}
        for r in records:
            url_map.setdefault(r.url, []).append(r)

        benchmarks = cls.INDUSTRY_ENGAGEMENT_BENCHMARKS.get(
            industry, cls.INDUSTRY_ENGAGEMENT_BENCHMARKS["general"]
        )

        summaries: List[PagePerformanceSummary] = []
        for url, items in url_map.items():
            clicks = sum(i.clicks for i in items)
            impressions = sum(i.impressions for i in items)
            sessions = sum(i.sessions for i in items)
            conversions = sum(i.conversions for i in items)
            conv_rate = round(conversions / sessions, 4) if sessions > 0 else 0.0

            if sessions > 0:
                bounce_rate = round(sum(i.bounce_rate * i.sessions for i in items) / sessions, 4)
                eng_time = round(sum(i.engagement_time_sec * i.sessions for i in items) / sessions, 1)
            else:
                bounce_rate = round(sum(i.bounce_rate for i in items) / len(items), 4)
                eng_time = round(sum(i.engagement_time_sec for i in items) / len(items), 1)

            # Health scoring (0 to 100)
            # 1. CTR / Clicks Component (30%)
            ctr = clicks / impressions if impressions > 0 else 0.0
            ctr_score = min(30.0, (ctr / 0.05) * 30.0)

            # 2. Bounce Rate Component (25%) - Lower is better
            expected_br = benchmarks["bounce_rate"]
            br_diff = expected_br - bounce_rate
            br_score = max(0.0, min(25.0, 15.0 + (br_diff * 40.0)))

            # 3. Engagement Time Component (25%)
            expected_eng = benchmarks["engagement_time_sec"]
            eng_score = min(25.0, (eng_time / expected_eng) * 25.0)

            # 4. Conversion Component (20%)
            expected_cr = benchmarks["conversion_rate"]
            conv_score = min(20.0, (conv_rate / expected_cr) * 20.0) if expected_cr > 0 else 10.0

            health_score = round(max(0.0, min(100.0, ctr_score + br_score + eng_score + conv_score)), 1)

            if health_score >= 80.0:
                status = "EXCELLENT"
            elif health_score >= 60.0:
                status = "HEALTHY"
            elif health_score >= 40.0:
                status = "NEEDS_OPTIMIZATION"
            else:
                status = "CRITICAL"

            summaries.append(
                PagePerformanceSummary(
                    url=url,
                    clicks=clicks,
                    impressions=impressions,
                    sessions=sessions,
                    bounce_rate=bounce_rate,
                    engagement_time_sec=eng_time,
                    conversions=conversions,
                    conversion_rate=conv_rate,
                    health_score=health_score,
                    status=status,
                )
            )

        summaries.sort(key=lambda p: p.clicks, reverse=True)
        return summaries

    @classmethod
    def _detect_audit_anomalies(
        cls,
        records: List[AnalyticsRecord],
        baseline_records: Optional[List[AnalyticsRecord]],
        sensitivity: float,
    ) -> List[AnalyticsAnomaly]:
        anomalies: List[AnalyticsAnomaly] = []

        if baseline_records and len(baseline_records) > 0:
            # Cross-period aggregate comparison
            cur_clicks = sum(r.clicks for r in records)
            base_clicks = sum(r.clicks for r in baseline_records)
            if base_clicks > 0:
                drop_pct = ((cur_clicks - base_clicks) / base_clicks) * 100.0
                if drop_pct <= -20.0:
                    sev = AnomalySeverity.CRITICAL if drop_pct <= -40.0 else AnomalySeverity.HIGH
                    anomalies.append(
                        AnalyticsAnomaly(
                            anomaly_id="ANOM-TRAFFIC-DROP",
                            metric=AnalyticsMetricType.CLICKS,
                            anomaly_type=AnomalyType.TRAFFIC_DROP,
                            severity=sev,
                            detected_value=float(cur_clicks),
                            expected_value=float(base_clicks),
                            deviation_pct=round(drop_pct, 2),
                            z_score=None,
                            description=f"Significant organic clicks drop of {round(drop_pct, 1)}% detected compared to historical baseline.",
                            affected_dimension="organic_clicks",
                            remediation_advice="Inspect Google Search Console Manual Actions and crawl errors; verify canonical and index tags.",
                        )
                    )

            cur_imp = sum(r.impressions for r in records)
            base_imp = sum(r.impressions for r in baseline_records)
            if base_imp > 0 and cur_clicks <= base_clicks:
                surge_pct = ((cur_imp - base_imp) / base_imp) * 100.0
                if surge_pct >= 50.0:
                    anomalies.append(
                        AnalyticsAnomaly(
                            anomaly_id="ANOM-IMP-SPIKE-CTR-DROP",
                            metric=AnalyticsMetricType.IMPRESSIONS,
                            anomaly_type=AnomalyType.IMPRESSION_SPIKE,
                            severity=AnomalySeverity.MEDIUM,
                            detected_value=float(cur_imp),
                            expected_value=float(base_imp),
                            deviation_pct=round(surge_pct, 2),
                            z_score=None,
                            description=f"Impression surge of +{round(surge_pct, 1)}% without click conversion, indicating CTR dilution.",
                            affected_dimension="organic_impressions",
                            remediation_advice="Review new search queries triggering impressions and align title snippets to intent.",
                        )
                    )

        # Intra-dataset outlier detection on clicks
        clicks_vals = [r.clicks for r in records]
        if len(clicks_vals) >= 5:
            mean_c = sum(clicks_vals) / len(clicks_vals)
            var_c = sum((c - mean_c) ** 2 for c in clicks_vals) / len(clicks_vals)
            std_c = math.sqrt(var_c)
            if std_c > 1e-9:
                for r in records:
                    z = (r.clicks - mean_c) / std_c
                    if z >= sensitivity:
                        anomalies.append(
                            AnalyticsAnomaly(
                                anomaly_id=f"ANOM-HIGH-PERF-{hash(r.url) % 10000}",
                                metric=AnalyticsMetricType.CLICKS,
                                anomaly_type=AnomalyType.IMPRESSION_SPIKE,
                                severity=AnomalySeverity.LOW,
                                detected_value=float(r.clicks),
                                expected_value=round(mean_c, 2),
                                deviation_pct=round(((r.clicks - mean_c) / mean_c) * 100.0, 2),
                                z_score=round(z, 2),
                                description=f"Exceptional high performance outlier on {r.url} (Z={round(z, 2)}).",
                                affected_dimension=f"url: {r.url}",
                                remediation_advice="Analyze page success factors and replicate information architecture across lower-tier pages.",
                            )
                        )

        return anomalies

    @classmethod
    def _generate_remediations(
        cls,
        queries: List[QueryPerformanceSummary],
        pages: List[PagePerformanceSummary],
        anomalies: List[AnalyticsAnomaly],
        geo_attribution: Optional[GeoAttributionSummary],
    ) -> List[ActionableRemediation]:
        remediations: List[ActionableRemediation] = []
        rem_idx = 1

        # 1. Critical Anomalies
        for anom in anomalies:
            if anom.severity in (AnomalySeverity.CRITICAL, AnomalySeverity.HIGH):
                remediations.append(
                    ActionableRemediation(
                        remediation_id=f"REM-{rem_idx:03d}",
                        priority=anom.severity,
                        category="ANOMALY_MITIGATION",
                        title=f"Resolve {anom.anomaly_type.value.replace('_', ' ').title()}",
                        action=anom.remediation_advice,
                        target=anom.affected_dimension,
                        projected_impact="Restores baseline organic search indexation and user traffic flow",
                    )
                )
                rem_idx += 1

        # 2. Top CTR Quick Wins
        quick_wins = [q for q in queries if q.quadrant == PerformanceQuadrant.CTR_QUICK_WIN]
        for q in quick_wins[:3]:
            remediations.append(
                ActionableRemediation(
                    remediation_id=f"REM-{rem_idx:03d}",
                    priority=AnomalySeverity.HIGH,
                    category="CTR_OPTIMIZATION",
                    title=f"Optimize Title Tag for '{q.query}'",
                    action=f"Observed CTR of {round(q.ctr*100, 2)}% is under benchmark ({round(q.expected_ctr*100, 2)}%). Rewrite title with numbers or bracketed brackets.",
                    target=f"query: {q.query}",
                    projected_impact=f"Estimated +{int(q.opportunity_score * 5)} additional monthly clicks",
                )
            )
            rem_idx += 1

        # 3. Striking Distance Queries
        striking = [q for q in queries if q.quadrant == PerformanceQuadrant.STRIKING_DISTANCE]
        for q in striking[:2]:
            remediations.append(
                ActionableRemediation(
                    remediation_id=f"REM-{rem_idx:03d}",
                    priority=AnomalySeverity.MEDIUM,
                    category="STRIKING_DISTANCE",
                    title=f"Elevate '{q.query}' into Top 3",
                    action=f"Currently ranking position {round(q.position, 1)}. Inject 3-5 internal links with exact-match anchor text and enrich H2 sections.",
                    target=f"query: {q.query}",
                    projected_impact="Propels query from secondary positions into high-CTR top-3 SERP tier",
                )
            )
            rem_idx += 1

        # 4. Critical Landing Pages
        underperforming_pages = [p for p in pages if p.status in ("CRITICAL", "NEEDS_OPTIMIZATION")]
        for p in underperforming_pages[:2]:
            remediations.append(
                ActionableRemediation(
                    remediation_id=f"REM-{rem_idx:03d}",
                    priority=AnomalySeverity.MEDIUM,
                    category="ENGAGEMENT_RECOVERY",
                    title="Overhaul Landing Page Engagement Flow",
                    action=f"Page exhibits high bounce rate ({round(p.bounce_rate*100, 1)}%) or low duration ({round(p.engagement_time_sec, 0)}s). Add visual tables and interactive elements.",
                    target=p.url,
                    projected_impact="Decreases bounce rate and elevates GA4 user dwell time signals",
                )
            )
            rem_idx += 1

        # 5. GEO Recommendation
        if geo_attribution and geo_attribution.geo_share_pct < 5.0:
            remediations.append(
                ActionableRemediation(
                    remediation_id=f"REM-{rem_idx:03d}",
                    priority=AnomalySeverity.LOW,
                    category="GEO_CITATION",
                    title="Implement AI Overview Answer Anchors",
                    action="Generative AI referral share is currently low. Introduce 40-58 word BLUF answer blocks directly below H2 headers to trigger AI citations.",
                    target="domain_wide",
                    projected_impact="Accelerates inclusion in Perplexity, Claude, ChatGPT, and Google AI Overviews",
                )
            )

        return remediations

    @classmethod
    def _compute_composite_score(
        cls,
        overall_ctr: float,
        average_position: float,
        average_bounce_rate: float,
        average_engagement_time: float,
        anomalies: List[AnalyticsAnomaly],
        industry: str,
    ) -> Tuple[float, str]:
        benchmarks = cls.INDUSTRY_ENGAGEMENT_BENCHMARKS.get(
            industry, cls.INDUSTRY_ENGAGEMENT_BENCHMARKS["general"]
        )

        # 1. Ranking & CTR Score (35 points max)
        pos_score = max(0.0, min(20.0, 20.0 - (average_position - 1.0) * 1.5))
        ctr_score = min(15.0, (overall_ctr / 0.05) * 15.0)
        search_score = pos_score + ctr_score

        # 2. Behavioral Engagement Score (35 points max)
        exp_br = benchmarks["bounce_rate"]
        br_score = max(0.0, min(18.0, 18.0 - (average_bounce_rate - exp_br) * 30.0))
        exp_eng = benchmarks["engagement_time_sec"]
        eng_score = min(17.0, (average_engagement_time / exp_eng) * 17.0)
        behavior_score = br_score + eng_score

        # 3. Baseline Stability (30 points max)
        stability_score = 30.0
        for anom in anomalies:
            if anom.severity == AnomalySeverity.CRITICAL:
                stability_score -= 15.0
            elif anom.severity == AnomalySeverity.HIGH:
                stability_score -= 8.0
            elif anom.severity == AnomalySeverity.MEDIUM:
                stability_score -= 3.0
        stability_score = max(0.0, stability_score)

        composite = round(max(0.0, min(100.0, search_score + behavior_score + stability_score)), 1)

        if composite >= 85.0:
            rating = "EXCELLENT"
        elif composite >= 70.0:
            rating = "HEALTHY"
        elif composite >= 50.0:
            rating = "NEEDS_ATTENTION"
        else:
            rating = "CRITICAL"

        return composite, rating

    @classmethod
    def _classify_referrer(cls, ref_url: str) -> GeoEngineSource:
        if not isinstance(ref_url, str) or not ref_url.strip():
            return GeoEngineSource.OTHER_AI
        cleaned = ref_url.strip()
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
            return GeoEngineSource.OTHER_AI
        try:
            parsed = urlparse(cleaned.lower())
            _ = parsed.port
        except ValueError:
            return GeoEngineSource.OTHER_AI
        domain = parsed.netloc or parsed.path

        for sig_domain, source in cls.GEO_ENGINE_SIGNATURES.items():
            if sig_domain in domain:
                return source

        return GeoEngineSource.OTHER_AI

    @classmethod
    def _classify_series_anomaly_type(
        cls, metric: AnalyticsMetricType, val: float, mean: float
    ) -> AnomalyType:
        if metric in (AnalyticsMetricType.CLICKS, AnalyticsMetricType.SESSIONS):
            return AnomalyType.TRAFFIC_DROP if val < mean else AnomalyType.IMPRESSION_SPIKE
        elif metric == AnalyticsMetricType.IMPRESSIONS:
            return AnomalyType.IMPRESSION_SPIKE if val > mean else AnomalyType.TRAFFIC_DROP
        elif metric == AnalyticsMetricType.CTR:
            return AnomalyType.CTR_COLLAPSE if val < mean else AnomalyType.IMPRESSION_SPIKE
        elif metric == AnalyticsMetricType.POSITION:
            # For position, higher numerical value is worse ranking
            return AnomalyType.RANKING_SLIP if val > mean else AnomalyType.UNKNOWN
        elif metric == AnalyticsMetricType.BOUNCE_RATE:
            return AnomalyType.ENGAGEMENT_DEFICIT if val > mean else AnomalyType.UNKNOWN
        elif metric == AnalyticsMetricType.CONVERSIONS:
            return AnomalyType.CONVERSION_DROP if val < mean else AnomalyType.UNKNOWN
        return AnomalyType.UNKNOWN

    @classmethod
    def _get_anomaly_remediation(cls, anom_type: AnomalyType, metric: AnalyticsMetricType) -> str:
        if anom_type == AnomalyType.TRAFFIC_DROP:
            return "Verify server health, canonical status, and robots.txt directives to ensure no crawl disruption."
        elif anom_type == AnomalyType.CTR_COLLAPSE:
            return "Audit SERP snippet display for title truncation or unintended rich snippet loss."
        elif anom_type == AnomalyType.RANKING_SLIP:
            return "Review recently updated content, backlink profiles, and competitor SERP movements for targeted queries."
        elif anom_type == AnomalyType.ENGAGEMENT_DEFICIT:
            return "Check mobile rendering parity, Core Web Vitals (LCP/INP), and above-the-fold content clarity."
        elif anom_type == AnomalyType.CONVERSION_DROP:
            return "Inspect checkout/lead form funnels, CTA button visibility, and script load failures."
        return "Review Google Search Console and GA4 diagnostic logs for correlated technical anomalies."

    @classmethod
    def _compare_series_to_baseline(
        cls, current: List[TimeSeriesMetric], baseline: List[TimeSeriesMetric]
    ) -> List[AnalyticsAnomaly]:
        anomalies: List[AnalyticsAnomaly] = []
        cur_by_name: Dict[AnalyticsMetricType, float] = {}
        for c in current:
            cur_by_name[c.metric_name] = cur_by_name.get(c.metric_name, 0.0) + c.value

        base_by_name: Dict[AnalyticsMetricType, float] = {}
        for b in baseline:
            base_by_name[b.metric_name] = base_by_name.get(b.metric_name, 0.0) + b.value

        for metric, cur_val in cur_by_name.items():
            base_val = base_by_name.get(metric, 0.0)
            if base_val > 0:
                dev = ((cur_val - base_val) / base_val) * 100.0
                if dev <= -25.0 and metric in (AnalyticsMetricType.CLICKS, AnalyticsMetricType.SESSIONS, AnalyticsMetricType.CONVERSIONS):
                    anomalies.append(
                        AnalyticsAnomaly(
                            anomaly_id=f"ANOM-CROSS-PERIOD-{metric.value.upper()}",
                            metric=metric,
                            anomaly_type=AnomalyType.TRAFFIC_DROP,
                            severity=AnomalySeverity.HIGH,
                            detected_value=round(cur_val, 2),
                            expected_value=round(base_val, 2),
                            deviation_pct=round(dev, 2),
                            z_score=None,
                            description=f"Cross-period decline of {round(dev, 1)}% observed in {metric.value}.",
                            affected_dimension=f"metric: {metric.value}",
                            remediation_advice=cls._get_anomaly_remediation(AnomalyType.TRAFFIC_DROP, metric),
                        )
                    )
        return anomalies
