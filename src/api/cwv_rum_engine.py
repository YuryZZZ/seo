"""Core Web Vitals Real-User Monitoring (RUM), Interaction to Next Paint (INP)

and Long Animation Frame (LoAF) Diagnostic Engine.

Adheres strictly to Google Chrome Web Vitals standards, CrUX 2024-2026 guidelines,
and W3C Long Animation Frame API specifications.
"""

from datetime import datetime, timezone
import math
from typing import Any, Dict, List, Optional, Tuple

from src.api.schemas import (
    CwvMetricType,
    CwvRating,
    InpBottleneckSubpart,
    InpDiagnosticAnalysis,
    InpRating,
    InpSessionSummary,
    InpSubpartTimings,
    LoafAuditRequest,
    LoafAuditResponse,
    LoafEntry,
    LoafFrameEntry,
    LoafInvokerType,
    LoafScriptAttribution,
    LoafStandardsCatalogResponse,
    RumAggregationRequest,
    RumAggregationResponse,
    RumAuditRequest,
    RumAuditResponse,
    RumBeaconEntry,
    RumInteractionSample,
    RumMetricSummary,
    SingleInteractionAuditRequest,
    SingleInteractionAuditResponse,
)


class CwvRumEngine:
    """Enterprise diagnostic engine for Core Web Vitals RUM, INP, and LoAF attribution."""

    # Official Google CrUX 2024-2026 INP thresholds (milliseconds)
    INP_GOOD_THRESHOLD_MS: float = 200.0
    INP_NEEDS_IMPROVEMENT_THRESHOLD_MS: float = 500.0

    # Recommended maximum subpart budgets (milliseconds)
    BUDGET_INPUT_DELAY_MS: float = 50.0
    BUDGET_PROCESSING_MS: float = 100.0
    BUDGET_PRESENTATION_MS: float = 50.0

    # W3C Long Animation Frame API constants
    LOAF_FRAME_THRESHOLD_MS: float = 50.0
    RUM_MIN_SAMPLE_SIZE_CONFIDENCE: int = 30

    # Standard CrUX Core Web Vitals thresholds (p75)
    CRUX_THRESHOLDS: Dict[str, Dict[str, float]] = {
        "inp": {"good": 200.0, "needs_improvement": 500.0, "unit": "ms"},
        "lcp": {"good": 2500.0, "needs_improvement": 4000.0, "unit": "ms"},
        "cls": {"good": 0.10, "needs_improvement": 0.25, "unit": "score"},
        "fcp": {"good": 1800.0, "needs_improvement": 3000.0, "unit": "ms"},
        "ttfb": {"good": 800.0, "needs_improvement": 1800.0, "unit": "ms"},
    }

    @classmethod
    def evaluate_inp_rating(cls, duration_ms: float) -> InpRating:
        """Classify INP latency against official Google CrUX thresholds."""
        if duration_ms <= cls.INP_GOOD_THRESHOLD_MS:
            return InpRating.GOOD
        if duration_ms <= cls.INP_NEEDS_IMPROVEMENT_THRESHOLD_MS:
            return InpRating.NEEDS_IMPROVEMENT
        return InpRating.POOR

    @classmethod
    def classify_cwv_rating(cls, metric: str, value: float) -> CwvRating:
        """Classify general CWV metric value against CrUX thresholds."""
        metric_key = metric.lower()
        cfg = cls.CRUX_THRESHOLDS.get(metric_key)
        if not cfg:
            return CwvRating.GOOD
        if value <= cfg["good"]:
            return CwvRating.GOOD
        if value <= cfg["needs_improvement"]:
            return CwvRating.NEEDS_IMPROVEMENT
        return CwvRating.POOR

    @classmethod
    def determine_dominant_subpart(
        cls,
        input_delay: float,
        processing_duration: float,
        presentation_delay: float,
    ) -> InpBottleneckSubpart:
        """Determine the dominant bottleneck phase of user interaction latency."""
        total = input_delay + processing_duration + presentation_delay
        if total <= 0.0:
            return InpBottleneckSubpart.BALANCED

        pct_input = (input_delay / total) * 100.0
        pct_proc = (processing_duration / total) * 100.0
        pct_pres = (presentation_delay / total) * 100.0

        # If any single phase is >= 50% of the total interaction latency
        if pct_input >= 50.0:
            return InpBottleneckSubpart.INPUT_DELAY
        if pct_proc >= 50.0:
            return InpBottleneckSubpart.PROCESSING_DURATION
        if pct_pres >= 50.0:
            return InpBottleneckSubpart.PRESENTATION_DELAY

        # Otherwise check if there is a distinct leader (>= 40% and strictly highest)
        max_pct = max(pct_input, pct_proc, pct_pres)
        if max_pct >= 40.0:
            if max_pct == pct_input and pct_input > pct_proc and pct_input > pct_pres:
                return InpBottleneckSubpart.INPUT_DELAY
            if max_pct == pct_proc and pct_proc > pct_input and pct_proc > pct_pres:
                return InpBottleneckSubpart.PROCESSING_DURATION
            if max_pct == pct_pres and pct_pres > pct_input and pct_pres > pct_proc:
                return InpBottleneckSubpart.PRESENTATION_DELAY

        return InpBottleneckSubpart.BALANCED

    @classmethod
    def calculate_session_inp(
        cls,
        session_id: str,
        interactions: List[RumInteractionSample],
    ) -> InpSessionSummary:
        """Calculate single user session INP with Google CrUX 98th-percentile outlier drop.

        Per CrUX standard:
        - For pages with < 50 interactions, INP is the worst interaction (maximum).
        - For pages with >= 50 interactions, 1 outlier is discarded for every 50 interactions
          (e.g., at 50 interactions, the 1 worst is dropped, selecting the 2nd worst).
        """
        if not interactions:
            return InpSessionSummary(
                session_id=session_id,
                interaction_count=0,
                session_inp_ms=0.0,
                worst_interaction_id=None,
                worst_interaction_event=None,
                worst_target_element=None,
                session_rating=InpRating.GOOD,
            )

        # Sort interactions descending by total duration
        sorted_interactions = sorted(
            interactions,
            key=lambda item: item.subpart_timings.total_duration_ms,
            reverse=True,
        )
        count = len(sorted_interactions)

        # Outlier discard index: 1 dropped per full 50 interactions
        drop_count = count // 50
        chosen_index = min(drop_count, count - 1)
        chosen_interaction = sorted_interactions[chosen_index]

        inp_val = chosen_interaction.subpart_timings.total_duration_ms
        rating = cls.evaluate_inp_rating(inp_val)

        return InpSessionSummary(
            session_id=session_id,
            interaction_count=count,
            session_inp_ms=round(inp_val, 2),
            worst_interaction_id=chosen_interaction.interaction_id,
            worst_interaction_event=chosen_interaction.event_type,
            worst_target_element=chosen_interaction.target_element_selector,
            session_rating=rating,
        )

    @classmethod
    def calculate_percentile(cls, values: List[float], percentile: float) -> float:
        """Compute the requested percentile using nearest-rank / linear interpolation."""
        if not values:
            return 0.0
        sorted_vals = sorted(values)
        n = len(sorted_vals)
        if n == 1:
            return float(sorted_vals[0])

        k = (n - 1) * (percentile / 100.0)
        f = math.floor(k)
        c = math.ceil(k)
        if f == c:
            return float(sorted_vals[int(k)])
        d0 = sorted_vals[int(f)] * (c - k)
        d1 = sorted_vals[int(c)] * (k - f)
        return float(d0 + d1)

    @classmethod
    def audit_single_interaction(
        cls, request: SingleInteractionAuditRequest
    ) -> SingleInteractionAuditResponse:
        """Perform granular subpart and LoAF attribution on a single interaction sample."""
        interaction = request.interaction
        st = interaction.subpart_timings

        total_ms = round(st.input_delay_ms + st.processing_duration_ms + st.presentation_delay_ms, 2)
        rating = cls.evaluate_inp_rating(total_ms)
        dominant = cls.determine_dominant_subpart(
            st.input_delay_ms, st.processing_duration_ms, st.presentation_delay_ms
        )

        pcts: Dict[str, float] = {}
        if total_ms > 0:
            pcts = {
                "input_delay_percentage": round((st.input_delay_ms / total_ms) * 100.0, 1),
                "processing_duration_percentage": round((st.processing_duration_ms / total_ms) * 100.0, 1),
                "presentation_delay_percentage": round((st.presentation_delay_ms / total_ms) * 100.0, 1),
            }
        else:
            pcts = {
                "input_delay_percentage": 0.0,
                "processing_duration_percentage": 0.0,
                "presentation_delay_percentage": 0.0,
            }

        # Analyze correlated LoAF entries
        loaf_entries = interaction.associated_loaf_entries
        total_loaf_frames = len(loaf_entries)
        total_loaf_duration = sum(entry.frame_duration_ms for entry in loaf_entries)
        total_blocking = sum(entry.blocking_duration_ms for entry in loaf_entries)
        total_style_layout = sum(entry.style_and_layout_duration_ms for entry in loaf_entries)

        all_scripts: List[Dict[str, Any]] = []
        for entry in loaf_entries:
            for s in entry.scripts:
                all_scripts.append(
                    {
                        "source_url": s.source_url,
                        "function_name": s.function_name,
                        "invoker_type": s.invoker_type.value if hasattr(s.invoker_type, "value") else str(s.invoker_type),
                        "execution_duration_ms": s.execution_duration_ms,
                        "is_third_party": s.is_third_party,
                    }
                )

        loaf_summary = {
            "correlated_loaf_frames_count": total_loaf_frames,
            "total_frame_duration_ms": round(total_loaf_duration, 2),
            "total_blocking_duration_ms": round(total_blocking, 2),
            "style_and_layout_duration_ms": round(total_style_layout, 2),
            "attributed_scripts_count": len(all_scripts),
            "scripts": sorted(all_scripts, key=lambda x: x["execution_duration_ms"], reverse=True)[:5],
        }

        # Synthesize immediate remediations
        remediations = cls._generate_interaction_remediations(st, dominant, loaf_entries)

        return SingleInteractionAuditResponse(
            interaction_id=interaction.interaction_id,
            total_duration_ms=total_ms,
            rating=rating,
            dominant_subpart=dominant,
            subpart_breakdown_percentages=pcts,
            loaf_attribution_summary=loaf_summary,
            immediate_remediations=remediations,
        )

    @classmethod
    def audit_rum_corpus(cls, request: RumAuditRequest) -> RumAuditResponse:
        """Aggregate and evaluate real-user interaction samples across multiple sessions."""
        if not request.url or not request.url.strip():
            raise ValueError("Audited target URL cannot be empty")

        # Organize into sessions
        sessions: List[List[RumInteractionSample]] = []
        if request.session_samples:
            sessions = request.session_samples
        elif request.interaction_samples:
            # Wrap flat interaction list as a single session
            sessions = [request.interaction_samples]

        if not sessions or not any(len(s) > 0 for s in sessions):
            # Return empty baseline response
            empty_analysis = InpDiagnosticAnalysis(
                p75_inp_ms=0.0,
                p90_inp_ms=0.0,
                overall_rating=InpRating.GOOD,
                total_sessions_evaluated=0,
                total_interactions_evaluated=0,
                good_percentage=100.0,
                needs_improvement_percentage=0.0,
                poor_percentage=0.0,
                primary_bottleneck_subpart=InpBottleneckSubpart.BALANCED,
                average_subparts=InpSubpartTimings(
                    input_delay_ms=0.0,
                    processing_duration_ms=0.0,
                    presentation_delay_ms=0.0,
                    total_duration_ms=0.0,
                    dominant_subpart=InpBottleneckSubpart.BALANCED,
                ),
                worst_offending_element_selectors=[],
                top_culprit_scripts=[],
                loaf_blocking_ratio=0.0,
            )
            return RumAuditResponse(
                url=request.url,
                device_type=request.device_type or "all",
                overall_rating=InpRating.GOOD,
                inp_analysis=empty_analysis,
                actionable_remediations=["Collect RUM interaction samples using the web-vitals LoAF attribution snippet."],
                rum_data_sufficiency=False,
                summary="No interaction samples provided in request payload. Zero INP latency recorded.",
                analyzed_at=datetime.now(timezone.utc),
            )

        # Process each session to compute its CrUX-aligned session INP
        session_summaries: List[InpSessionSummary] = []
        all_interactions: List[RumInteractionSample] = []
        for idx, sess in enumerate(sessions):
            sess_id = f"sess_{idx}"
            summary = cls.calculate_session_inp(sess_id, sess)
            session_summaries.append(summary)
            all_interactions.extend(sess)

        session_inps = [s.session_inp_ms for s in session_summaries]
        p75 = round(cls.calculate_percentile(session_inps, 75.0), 2)
        p90 = round(cls.calculate_percentile(session_inps, 90.0), 2)
        overall_rating = cls.evaluate_inp_rating(p75)

        total_sessions = len(session_summaries)
        good_count = sum(1 for s in session_summaries if s.session_rating == InpRating.GOOD)
        ni_count = sum(1 for s in session_summaries if s.session_rating == InpRating.NEEDS_IMPROVEMENT)
        poor_count = sum(1 for s in session_summaries if s.session_rating == InpRating.POOR)

        good_pct = round((good_count / total_sessions) * 100.0, 1)
        ni_pct = round((ni_count / total_sessions) * 100.0, 1)
        poor_pct = round((poor_count / total_sessions) * 100.0, 1)

        # Calculate average subparts across all interactions
        total_interactions = len(all_interactions)
        avg_input = sum(i.subpart_timings.input_delay_ms for i in all_interactions) / total_interactions
        avg_proc = sum(i.subpart_timings.processing_duration_ms for i in all_interactions) / total_interactions
        avg_pres = sum(i.subpart_timings.presentation_delay_ms for i in all_interactions) / total_interactions
        avg_total = avg_input + avg_proc + avg_pres
        avg_dominant = cls.determine_dominant_subpart(avg_input, avg_proc, avg_pres)

        # Aggregate worst offending target elements
        element_map: Dict[str, List[float]] = {}
        for item in all_interactions:
            sel = item.target_element_selector or "unknown"
            element_map.setdefault(sel, []).append(item.subpart_timings.total_duration_ms)

        worst_elements: List[Dict[str, Any]] = []
        for sel, durations in element_map.items():
            worst_elements.append(
                {
                    "selector": sel,
                    "interaction_count": len(durations),
                    "average_duration_ms": round(sum(durations) / len(durations), 2),
                    "max_duration_ms": round(max(durations), 2),
                    "p75_duration_ms": round(cls.calculate_percentile(durations, 75.0), 2),
                }
            )
        worst_elements.sort(key=lambda x: x["p75_duration_ms"], reverse=True)

        # Aggregate LoAF scripts across all interactions
        script_map: Dict[str, Dict[str, Any]] = {}
        total_frame_duration_corpus = 0.0
        total_blocking_corpus = 0.0

        for item in all_interactions:
            for entry in item.associated_loaf_entries:
                total_frame_duration_corpus += entry.frame_duration_ms
                total_blocking_corpus += entry.blocking_duration_ms
                for s in entry.scripts:
                    key = s.source_url or "inline"
                    if key not in script_map:
                        script_map[key] = {
                            "source_url": key,
                            "total_execution_ms": 0.0,
                            "occurrences": 0,
                            "functions": set(),
                            "is_third_party": s.is_third_party,
                        }
                    script_map[key]["total_execution_ms"] += s.execution_duration_ms
                    script_map[key]["occurrences"] += 1
                    if s.function_name:
                        script_map[key]["functions"].add(s.function_name)

        top_scripts: List[Dict[str, Any]] = []
        for key, d in script_map.items():
            top_scripts.append(
                {
                    "source_url": d["source_url"],
                    "total_execution_ms": round(d["total_execution_ms"], 2),
                    "occurrences": d["occurrences"],
                    "unique_functions": list(d["functions"])[:5],
                    "is_third_party": d["is_third_party"],
                }
            )
        top_scripts.sort(key=lambda x: x["total_execution_ms"], reverse=True)

        blocking_ratio = 0.0
        if total_frame_duration_corpus > 0:
            blocking_ratio = round(total_blocking_corpus / total_frame_duration_corpus, 3)

        analysis = InpDiagnosticAnalysis(
            p75_inp_ms=p75,
            p90_inp_ms=p90,
            overall_rating=overall_rating,
            total_sessions_evaluated=total_sessions,
            total_interactions_evaluated=total_interactions,
            good_percentage=good_pct,
            needs_improvement_percentage=ni_pct,
            poor_percentage=poor_pct,
            primary_bottleneck_subpart=avg_dominant,
            average_subparts=InpSubpartTimings(
                input_delay_ms=round(avg_input, 2),
                processing_duration_ms=round(avg_proc, 2),
                presentation_delay_ms=round(avg_pres, 2),
                total_duration_ms=round(avg_total, 2),
                dominant_subpart=avg_dominant,
            ),
            worst_offending_element_selectors=worst_elements[:5],
            top_culprit_scripts=top_scripts[:5],
            loaf_blocking_ratio=min(blocking_ratio, 1.0),
        )

        sufficiency = total_sessions >= cls.RUM_MIN_SAMPLE_SIZE_CONFIDENCE
        remediations = cls._generate_corpus_remediations(analysis, top_scripts)

        summary = (
            f"Evaluated {total_sessions} user sessions ({total_interactions} interactions) on {request.url}. "
            f"CrUX p75 INP is {p75}ms ({overall_rating.value.upper()}). "
            f"Primary bottleneck: {avg_dominant.value.replace('_', ' ').title()}. "
            f"Good: {good_pct}%, Needs Improvement: {ni_pct}%, Poor: {poor_pct}%."
        )

        return RumAuditResponse(
            url=request.url,
            device_type=request.device_type or "all",
            overall_rating=overall_rating,
            inp_analysis=analysis,
            actionable_remediations=remediations,
            rum_data_sufficiency=sufficiency,
            summary=summary,
            analyzed_at=datetime.now(timezone.utc),
        )

    @classmethod
    def diagnose_loaf_frames(cls, request: LoafAuditRequest) -> LoafAuditResponse:
        """Diagnose a collection of Long Animation Frame (LoAF) API entries."""
        frames = request.frames
        if not frames:
            return LoafAuditResponse(
                total_frames=0,
                long_animation_frames_count=0,
                total_blocking_duration_ms=0.0,
                max_frame_duration_ms=0.0,
                average_style_layout_ms=0.0,
                forced_reflow_detected=False,
                top_culprit_scripts=[],
                remediations=["No Long Animation Frame entries detected. Main thread rendering is healthy."],
                summary="Zero LoAF entries observed.",
            )

        total_frames = len(frames)
        loaf_frames = [f for f in frames if f.frame_duration_ms > cls.LOAF_FRAME_THRESHOLD_MS]
        loaf_count = len(loaf_frames)

        total_blocking = sum(f.blocking_duration_ms for f in frames)
        max_duration = max(f.frame_duration_ms for f in frames)
        avg_style_layout = sum(f.style_and_layout_duration_ms for f in frames) / total_frames

        # Check for forced synchronous layout / reflow
        has_forced_reflow = any(
            any(getattr(s, "forced_style_and_layout_duration_ms", 0.0) > 0.0 for s in f.scripts)
            or f.style_and_layout_duration_ms > 30.0
            for f in frames
        )

        # Aggregate script attributions
        script_agg: Dict[str, Dict[str, Any]] = {}
        for f in frames:
            for s in f.scripts:
                url = s.source_url or "inline"
                if url not in script_agg:
                    script_agg[url] = {
                        "source_url": url,
                        "total_execution_ms": 0.0,
                        "occurrences": 0,
                        "invoker_types": set(),
                        "functions": set(),
                        "is_third_party": s.is_third_party,
                    }
                script_agg[url]["total_execution_ms"] += s.execution_duration_ms
                script_agg[url]["occurrences"] += 1
                inv_val = s.invoker_type.value if hasattr(s.invoker_type, "value") else str(s.invoker_type)
                script_agg[url]["invoker_types"].add(inv_val)
                if s.function_name:
                    script_agg[url]["functions"].add(s.function_name)

        top_scripts: List[Dict[str, Any]] = []
        for url, d in script_agg.items():
            top_scripts.append(
                {
                    "source_url": d["source_url"],
                    "total_execution_ms": round(d["total_execution_ms"], 2),
                    "occurrences": d["occurrences"],
                    "invoker_types": list(d["invoker_types"]),
                    "sample_functions": list(d["functions"])[:4],
                    "is_third_party": d["is_third_party"],
                }
            )
        top_scripts.sort(key=lambda x: x["total_execution_ms"], reverse=True)

        remediations = cls._generate_loaf_remediations(
            total_blocking, max_duration, avg_style_layout, has_forced_reflow, top_scripts
        )

        summary = (
            f"Analyzed {total_frames} frame entries ({loaf_count} exceeding 50ms). "
            f"Total blocking duration: {round(total_blocking, 1)}ms, Max frame: {round(max_duration, 1)}ms. "
            f"Forced reflow detected: {has_forced_reflow}."
        )

        return LoafAuditResponse(
            total_frames=total_frames,
            long_animation_frames_count=loaf_count,
            total_blocking_duration_ms=round(total_blocking, 2),
            max_frame_duration_ms=round(max_duration, 2),
            average_style_layout_ms=round(avg_style_layout, 2),
            forced_reflow_detected=has_forced_reflow,
            top_culprit_scripts=top_scripts[:5],
            remediations=remediations,
            summary=summary,
        )

    @classmethod
    def aggregate_cwv_beacons(cls, request: RumAggregationRequest) -> RumAggregationResponse:
        """Ingest general RUM metric beacons (LCP, INP, CLS, FCP, TTFB) and evaluate Page Experience."""
        beacons = request.beacons
        if not beacons:
            raise ValueError("Beacons list cannot be empty for RUM aggregation")

        metric_groups: Dict[str, List[float]] = {}
        device_counts: Dict[str, int] = {}
        conn_counts: Dict[str, int] = {}

        for b in beacons:
            m = b.metric_name.lower()
            metric_groups.setdefault(m, []).append(b.value)
            dev = b.device_type or "unknown"
            device_counts[dev] = device_counts.get(dev, 0) + 1
            if b.connection_type:
                conn_counts[b.connection_type] = conn_counts.get(b.connection_type, 0) + 1

        summaries: Dict[str, RumMetricSummary] = {}
        for m, vals in metric_groups.items():
            p50 = round(cls.calculate_percentile(vals, 50.0), 3)
            p75 = round(cls.calculate_percentile(vals, 75.0), 3)
            p90 = round(cls.calculate_percentile(vals, 90.0), 3)
            p95 = round(cls.calculate_percentile(vals, 95.0), 3)
            rating = cls.classify_cwv_rating(m, p75)

            summaries[m] = RumMetricSummary(
                metric_name=m.upper(),
                sample_count=len(vals),
                p50=p50,
                p75=p75,
                p90=p90,
                p95=p95,
                min_value=round(min(vals), 3),
                max_value=round(max(vals), 3),
                rating=rating,
            )

        # Evaluate overall Google Page Experience status (Requires p75 of LCP, INP, and CLS all 'good')
        lcp_good = summaries.get("lcp", RumMetricSummary(metric_name="LCP", sample_count=0, p50=0, p75=0, p90=0, p95=0, min_value=0, max_value=0, rating=CwvRating.GOOD)).rating == CwvRating.GOOD
        inp_good = summaries.get("inp", RumMetricSummary(metric_name="INP", sample_count=0, p50=0, p75=0, p90=0, p95=0, min_value=0, max_value=0, rating=CwvRating.GOOD)).rating == CwvRating.GOOD
        cls_good = summaries.get("cls", RumMetricSummary(metric_name="CLS", sample_count=0, p50=0, p75=0, p90=0, p95=0, min_value=0, max_value=0, rating=CwvRating.GOOD)).rating == CwvRating.GOOD

        page_experience_pass = lcp_good and inp_good and cls_good

        failed_metrics: List[str] = []
        if not lcp_good and "lcp" in summaries:
            failed_metrics.append(f"LCP ({summaries['lcp'].p75}ms > 2500ms)")
        if not inp_good and "inp" in summaries:
            failed_metrics.append(f"INP ({summaries['inp'].p75}ms > 200ms)")
        if not cls_good and "cls" in summaries:
            failed_metrics.append(f"CLS ({summaries['cls'].p75} > 0.10)")

        summary_msg = (
            f"Aggregated {len(beacons)} RUM beacons. "
            f"Google Page Experience: {'PASS' if page_experience_pass else 'FAIL'}. "
            f"{'All core vitals (LCP, INP, CLS) satisfy p75 Good thresholds.' if page_experience_pass else 'Failing metrics: ' + ', '.join(failed_metrics)}"
        )

        return RumAggregationResponse(
            total_beacons=len(beacons),
            metrics_summary=summaries,
            google_page_experience_status="PASS" if page_experience_pass else "FAIL",
            failing_metrics=failed_metrics,
            device_breakdown=device_counts,
            connection_breakdown=conn_counts,
            summary=summary_msg,
        )

    @classmethod
    def get_standards_catalog(cls) -> LoafStandardsCatalogResponse:
        """Return authoritative Google CrUX INP standards and W3C LoAF specifications."""
        return LoafStandardsCatalogResponse(
            crux_inp_thresholds={
                "good": {"max_latency_ms": 200.0, "description": "Interaction provides immediate responsive feedback."},
                "needs_improvement": {"min_latency_ms": 201.0, "max_latency_ms": 500.0, "description": "Noticeable lag under field conditions."},
                "poor": {"min_latency_ms": 501.0, "description": "Severe main thread blocking causing dropped frames and sluggish UX."},
                "percentile_gate": 75.0,
            },
            subpart_target_budgets={
                "input_delay": {"target_budget_ms": 50.0, "description": "Time spent in browser event queue awaiting main thread idle."},
                "processing_duration": {"target_budget_ms": 100.0, "description": "Time spent executing all active JavaScript event callbacks."},
                "presentation_delay": {"target_budget_ms": 50.0, "description": "Time spent recalculating styles, layout, paint, and frame presentation."},
            },
            loaf_spec_parameters={
                "frame_duration_threshold_ms": 50.0,
                "blocking_duration_formula": "frame_duration - 50ms",
                "chromium_supported_version": "123+",
                "entry_type": "long-animation-frame",
                "script_invoker_types": [
                    "user-callback",
                    "event-listener",
                    "resolve-promise",
                    "reject-promise",
                    "classic-script",
                    "module-script",
                ],
            },
            remediation_code_patterns={
                "scheduler_yield": (
                    "// Modern yield to main thread between heavy processing tasks\n"
                    "async function yieldToMain() {\n"
                    "  if ('scheduler' in window && 'yield' in window.scheduler) {\n"
                    "    await window.scheduler.yield();\n"
                    "  } else {\n"
                    "    await new Promise(resolve => setTimeout(resolve, 0));\n"
                    "  }\n"
                    "}"
                ),
                "is_input_pending": (
                    "// Check if high-priority user input is pending before continuing loop\n"
                    "while (items.length > 0) {\n"
                    "  if (navigator.scheduling?.isInputPending()) {\n"
                    "    await yieldToMain();\n"
                    "  }\n"
                    "  processItem(items.shift());\n"
                    "}"
                ),
                "request_animation_frame_batching": (
                    "// Decouple heavy DOM manipulation from event handlers\n"
                    "button.addEventListener('click', (e) => {\n"
                    "  // 1. Immediately provide visual feedback\n"
                    "  button.classList.add('active');\n"
                    "  // 2. Defer heavy mutations to next animation frame\n"
                    "  requestAnimationFrame(() => {\n"
                    "    expensiveDomUpdates();\n"
                    "  });\n"
                    "});"
                ),
            },
            best_practices=[
                "Eliminate forced synchronous layout (layout thrashing) by batching DOM reads before DOM writes.",
                "Offload non-UI computation (sorting, JSON parsing, crypto) to dedicated Web Workers.",
                "Split event listeners with execution duration > 50ms using scheduler.yield().",
                "Use CSS content-visibility: auto on large DOM trees to drastically cut presentation delay.",
                "Audit third-party tag managers (GTM, Meta Pixel) using LoAF script attribution to prevent main-thread starvation.",
            ],
        )

    @classmethod
    def get_client_snippet(cls) -> str:
        """Return production-ready JavaScript snippet for RUM and LoAF collection."""
        return (
            "// Core Web Vitals RUM & Long Animation Frame (LoAF) Ingestion Beacon\n"
            "(function() {\n"
            "  if (typeof window === 'undefined' || !('PerformanceObserver' in window)) return;\n"
            "\n"
            "  // 1. Observe Long Animation Frames (Chromium 123+)\n"
            "  try {\n"
            "    const loafObserver = new PerformanceObserver((list) => {\n"
            "      for (const entry of list.getEntries()) {\n"
            "        if (entry.duration > 50) {\n"
            "          const payload = {\n"
            "            metric_name: 'LOAF',\n"
            "            value: entry.duration,\n"
            "            blocking_duration: entry.blockingDuration,\n"
            "            style_layout_duration: entry.styleAndLayoutStart ? (entry.renderStart - entry.styleAndLayoutStart) : 0,\n"
            "            scripts: entry.scripts.map(s => ({\n"
            "              source_url: s.sourceURL,\n"
            "              invoker_type: s.invokerType,\n"
            "              execution_ms: s.executionDuration\n"
            "            }))\n"
            "          };\n"
            "          navigator.sendBeacon?.('/api/v1/cwv-rum/beacon', JSON.stringify(payload));\n"
            "        }\n"
            "      }\n"
            "    });\n"
            "    loafObserver.observe({ type: 'long-animation-frame', buffered: true });\n"
            "  } catch (e) {}\n"
            "\n"
            "  // 2. Observe INP Interaction Latencies\n"
            "  try {\n"
            "    const inpObserver = new PerformanceObserver((list) => {\n"
            "      for (const entry of list.getEntries()) {\n"
            "        if (entry.interactionId) {\n"
            "          const inputDelay = entry.processingStart - entry.startTime;\n"
            "          const processing = entry.processingEnd - entry.processingStart;\n"
            "          const presentation = entry.duration - (entry.processingEnd - entry.startTime);\n"
            "          const beacon = {\n"
            "            metric_name: 'INP',\n"
            "            value: entry.duration,\n"
            "            input_delay_ms: Math.max(0, inputDelay),\n"
            "            processing_ms: Math.max(0, processing),\n"
            "            presentation_ms: Math.max(0, presentation),\n"
            "            target: entry.target?.tagName || 'unknown'\n"
            "          };\n"
            "          navigator.sendBeacon?.('/api/v1/cwv-rum/beacon', JSON.stringify(beacon));\n"
            "        }\n"
            "      }\n"
            "    });\n"
            "    inpObserver.observe({ type: 'event', durationThreshold: 16, buffered: true });\n"
            "  } catch (e) {}\n"
            "})();\n"
        )

    # --------------------------------------------------------------------------
    # Internal Remediation Generators
    # --------------------------------------------------------------------------

    @classmethod
    def _generate_interaction_remediations(
        cls,
        st: InpSubpartTimings,
        dominant: InpBottleneckSubpart,
        loaf_entries: List[LoafEntry],
    ) -> List[str]:
        remediations: List[str] = []

        if dominant == InpBottleneckSubpart.INPUT_DELAY or st.input_delay_ms > cls.BUDGET_INPUT_DELAY_MS:
            remediations.append(
                f"Input Delay ({round(st.input_delay_ms, 1)}ms) exceeds budget (50ms): "
                "Main thread was occupied before the user interacted. Break up background tasks using "
                "scheduler.yield() and defer non-essential third-party scripts."
            )

        if dominant == InpBottleneckSubpart.PROCESSING_DURATION or st.processing_duration_ms > cls.BUDGET_PROCESSING_MS:
            remediations.append(
                f"Processing Duration ({round(st.processing_duration_ms, 1)}ms) exceeds budget (100ms): "
                "JavaScript event callbacks took too long. Debounce high-frequency events, offload non-UI logic "
                "to Web Workers, or yield execution with await scheduler.yield()."
            )

        if dominant == InpBottleneckSubpart.PRESENTATION_DELAY or st.presentation_delay_ms > cls.BUDGET_PRESENTATION_MS:
            remediations.append(
                f"Presentation Delay ({round(st.presentation_delay_ms, 1)}ms) exceeds budget (50ms): "
                "Browser spent excessive time recalculating styles and painting. Avoid layout thrashing (interleaved DOM reads/writes) "
                "and consider applying CSS 'content-visibility: auto' to off-screen DOM subtrees."
            )

        # Check correlated LoAF entries
        if loaf_entries:
            blocking = sum(e.blocking_duration_ms for e in loaf_entries)
            if blocking > 50.0:
                remediations.append(
                    f"Correlated Long Animation Frames detected ({round(blocking, 1)}ms blocking): "
                    "Review top attributed scripts in LoAF entries to identify blocking third-party tags or synchronous computations."
                )

        if not remediations:
            remediations.append("Interaction timings satisfy CrUX budgets. Maintain current performance discipline.")

        return remediations

    @classmethod
    def _generate_corpus_remediations(
        cls,
        analysis: InpDiagnosticAnalysis,
        top_scripts: List[Dict[str, Any]],
    ) -> List[str]:
        remediations: List[str] = []

        if analysis.overall_rating != InpRating.GOOD:
            remediations.append(
                f"CrUX p75 INP is {analysis.p75_inp_ms}ms ({analysis.overall_rating.value.upper()}). "
                "To achieve Google Page Experience compliance, p75 INP must be brought under 200ms."
            )

        dom = analysis.primary_bottleneck_subpart
        if dom == InpBottleneckSubpart.INPUT_DELAY:
            remediations.append(
                "Primary corpus bottleneck is Input Delay: Focus on reducing main-thread congestion during page load and idle times. "
                "Audit heavy analytics, tag managers, and unsegmented microtasks."
            )
        elif dom == InpBottleneckSubpart.PROCESSING_DURATION:
            remediations.append(
                "Primary corpus bottleneck is Processing Duration: Optimize click/keydown handlers on highest-frequency DOM elements. "
                "Implement debouncing and chunk work with scheduler.yield()."
            )
        elif dom == InpBottleneckSubpart.PRESENTATION_DELAY:
            remediations.append(
                "Primary corpus bottleneck is Presentation Delay: Reduce DOM complexity and avoid forced synchronous reflows. "
                "Ensure state changes batch style modifications together."
            )

        # Offending elements
        if analysis.worst_offending_element_selectors:
            top_elem = analysis.worst_offending_element_selectors[0]
            remediations.append(
                f"Prioritize refactoring handler on element '{top_elem['selector']}' "
                f"(observed {top_elem['interaction_count']} times with p75={top_elem['p75_duration_ms']}ms)."
            )

        # Script attributions
        if top_scripts:
            culprit = top_scripts[0]
            remediations.append(
                f"Top blocking script identified: '{culprit['source_url']}' "
                f"accounted for {culprit['total_execution_ms']}ms execution across {culprit['occurrences']} long frames."
            )

        if not remediations:
            remediations.append("All analyzed user sessions demonstrate optimal INP performance compliant with Google CrUX thresholds.")

        return remediations

    @classmethod
    def _generate_loaf_remediations(
        cls,
        total_blocking: float,
        max_duration: float,
        avg_style_layout: float,
        has_forced_reflow: bool,
        top_scripts: List[Dict[str, Any]],
    ) -> List[str]:
        remediations: List[str] = []

        if has_forced_reflow:
            remediations.append(
                "Forced synchronous layout / reflow detected in script callbacks: "
                "Separate DOM read operations (e.g. clientHeight, getBoundingClientRect) from DOM writes (e.g. classList.add, innerHTML)."
            )

        if total_blocking > 200.0:
            remediations.append(
                f"Severe blocking duration ({round(total_blocking, 1)}ms) detected across frames: "
                "Implement scheduler.yield() or Web Workers to yield the main thread to user inputs."
            )

        if avg_style_layout > 25.0:
            remediations.append(
                f"High average style and layout duration ({round(avg_style_layout, 1)}ms): "
                "Simplify DOM depth, remove invalid CSS selectors, and apply CSS 'contain: layout paint' or 'content-visibility: auto'."
            )

        if top_scripts:
            third_parties = [s for s in top_scripts if s.get("is_third_party")]
            if third_parties:
                remediations.append(
                    f"Third-party scripts contributing to frame blocking: '{third_parties[0]['source_url']}'. "
                    "Evaluate sandboxing, lazy-loading, or moving to server-side tracking (e.g. GTM Server-Side)."
                )

        if not remediations:
            remediations.append("LoAF metrics indicate responsive main-thread frame presentation.")

        return remediations
