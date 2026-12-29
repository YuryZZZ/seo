"""TASK-103: Core Web Vitals Real-User Monitoring (RUM), Interaction to Next Paint (INP) & LoAF Diagnostic Engine.

Implements Google Web Vitals v4 INP specification (in-session sampling, 98th-percentile
outlier dropping, field p75/p90 distribution modeling), subpart latency decomposition
(Input Delay, Processing Duration, Presentation Delay), W3C Long Animation Frame (LoAF)
script and layout attribution, and production-ready remediation generation.
"""

from __future__ import annotations

import logging
import math
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

from src.api.schemas import (
    InpBottleneckSubpart,
    InpDiagnosticAnalysis,
    InpRating,
    InpSessionSummary,
    InpSubpartTimings,
    LoafEntry,
    LoafInvokerType,
    LoafScriptAttribution,
    LoafStandardsCatalogResponse,
    RumAuditRequest,
    RumAuditResponse,
    RumInteractionSample,
    SingleInteractionAuditRequest,
    SingleInteractionAuditResponse,
)

logger = logging.getLogger(__name__)


class InpLoafEngine:
    """Core analytical engine for Core Web Vitals RUM, INP, and LoAF diagnostics."""

    CRUX_GOOD_THRESHOLD_MS: float = 200.0
    CRUX_POOR_THRESHOLD_MS: float = 500.0

    TARGET_INPUT_DELAY_BUDGET_MS: float = 50.0
    TARGET_PROCESSING_BUDGET_MS: float = 50.0
    TARGET_PRESENTATION_BUDGET_MS: float = 100.0

    KNOWN_THIRD_PARTY_DOMAINS: Tuple[str, ...] = (
        "google-analytics.com",
        "googletagmanager.com",
        "facebook.net",
        "connect.facebook.net",
        "cdn.segment.com",
        "hotjar.com",
        "datadoghq-browser-agent.com",
        "intercomcdn.com",
        "clarity.ms",
        "criteo.net",
        "doubleclick.net",
        "ads-twitter.com",
        "snap.licdn.com",
        "optimizely.com",
    )

    def classify_rating(self, duration_ms: float) -> InpRating:
        """Classify latency into Google CrUX INP rating bands."""
        if duration_ms <= self.CRUX_GOOD_THRESHOLD_MS:
            return InpRating.GOOD
        if duration_ms <= self.CRUX_POOR_THRESHOLD_MS:
            return InpRating.NEEDS_IMPROVEMENT
        return InpRating.POOR

    def decompose_subparts(
        self,
        input_delay_ms: float,
        processing_duration_ms: float,
        presentation_delay_ms: float,
    ) -> InpSubpartTimings:
        """Decompose interaction latency into discrete subparts and identify primary bottleneck."""
        input_d = max(0.0, float(input_delay_ms))
        proc_d = max(0.0, float(processing_duration_ms))
        pres_d = max(0.0, float(presentation_delay_ms))
        total = input_d + proc_d + pres_d

        if total <= 0.0:
            return InpSubpartTimings(
                input_delay_ms=0.0,
                processing_duration_ms=0.0,
                presentation_delay_ms=0.0,
                total_duration_ms=0.0,
                dominant_subpart=InpBottleneckSubpart.BALANCED,
            )

        input_pct = (input_d / total) * 100.0
        proc_pct = (proc_d / total) * 100.0
        pres_pct = (pres_d / total) * 100.0

        dominant = InpBottleneckSubpart.BALANCED
        if input_pct >= 40.0 and input_pct > proc_pct and input_pct > pres_pct:
            dominant = InpBottleneckSubpart.INPUT_DELAY
        elif proc_pct >= 40.0 and proc_pct > input_pct and proc_pct > pres_pct:
            dominant = InpBottleneckSubpart.PROCESSING_DURATION
        elif pres_pct >= 40.0 and pres_pct > input_pct and pres_pct > proc_pct:
            dominant = InpBottleneckSubpart.PRESENTATION_DELAY

        return InpSubpartTimings(
            input_delay_ms=round(input_d, 2),
            processing_duration_ms=round(proc_d, 2),
            presentation_delay_ms=round(pres_d, 2),
            total_duration_ms=round(total, 2),
            dominant_subpart=dominant,
        )

    def calculate_session_inp(
        self,
        session_id: str,
        samples: List[RumInteractionSample],
    ) -> InpSessionSummary:
        """Calculate single-session INP according to Google's 98th-percentile outlier dropping standard.

        For <=50 interactions, INP is the worst interaction latency.
        For >50 interactions, 1 worst interaction is dropped for every 50 interactions (k = floor(N / 50)).
        """
        if not samples:
            raise ValueError(f"Cannot calculate session INP: session '{session_id}' has no interaction samples.")

        # Sort descending by total duration
        sorted_samples = sorted(
            samples,
            key=lambda s: s.subpart_timings.total_duration_ms,
            reverse=True,
        )

        n = len(sorted_samples)
        # 1 outlier ignored per 50 interactions
        ignored_outliers = n // 50
        target_index = min(ignored_outliers, n - 1)

        representative_sample = sorted_samples[target_index]
        session_inp = representative_sample.subpart_timings.total_duration_ms

        return InpSessionSummary(
            session_id=session_id,
            interaction_count=n,
            session_inp_ms=round(session_inp, 2),
            worst_interaction_id=representative_sample.interaction_id,
            worst_interaction_event=representative_sample.event_type,
            worst_target_element=representative_sample.target_element_selector,
            session_rating=self.classify_rating(session_inp),
        )

    def calculate_percentile(self, values: List[float], percentile: float) -> float:
        """Compute statistical percentile using linear interpolation between nearest ranks."""
        if not values:
            return 0.0
        sorted_v = sorted(values)
        if len(sorted_v) == 1:
            return round(sorted_v[0], 2)

        p = max(0.0, min(100.0, percentile)) / 100.0
        idx = p * (len(sorted_v) - 1)
        lower = int(math.floor(idx))
        upper = int(math.ceil(idx))

        if lower == upper:
            return round(sorted_v[lower], 2)

        weight = idx - lower
        interpolated = sorted_v[lower] * (1.0 - weight) + sorted_v[upper] * weight
        return round(interpolated, 2)

    def is_third_party_script(self, url: str) -> bool:
        """Identify if a script URL belongs to a known third-party provider."""
        url_lower = url.lower()
        return any(domain in url_lower for domain in self.KNOWN_THIRD_PARTY_DOMAINS)

    def diagnose_single_interaction(
        self,
        request: SingleInteractionAuditRequest,
    ) -> SingleInteractionAuditResponse:
        """Perform granular latency decomposition, LoAF correlation, and remediation for one interaction."""
        sample = request.interaction
        timings = sample.subpart_timings
        total = timings.total_duration_ms

        rating = self.classify_rating(total)

        input_pct = round((timings.input_delay_ms / total * 100.0) if total > 0 else 0.0, 1)
        proc_pct = round((timings.processing_duration_ms / total * 100.0) if total > 0 else 0.0, 1)
        pres_pct = round((timings.presentation_delay_ms / total * 100.0) if total > 0 else 0.0, 1)

        breakdown = {
            "input_delay_percentage": input_pct,
            "processing_duration_percentage": proc_pct,
            "presentation_delay_percentage": pres_pct,
        }

        # Analyze associated LoAF entries
        loaf_scripts: Dict[str, Dict[str, Any]] = {}
        total_frame_duration = 0.0
        total_blocking_duration = 0.0
        total_style_layout_duration = 0.0

        for entry in sample.associated_loaf_entries:
            total_frame_duration += entry.frame_duration_ms
            total_blocking_duration += entry.blocking_duration_ms
            total_style_layout_duration += entry.style_and_layout_duration_ms

            for script in entry.scripts:
                url = script.source_url
                if url not in loaf_scripts:
                    loaf_scripts[url] = {
                        "source_url": url,
                        "invoker_type": script.invoker_type.value,
                        "function_name": script.function_name,
                        "total_execution_ms": 0.0,
                        "is_third_party": script.is_third_party or self.is_third_party_script(url),
                    }
                loaf_scripts[url]["total_execution_ms"] += script.execution_duration_ms

        sorted_scripts = sorted(
            loaf_scripts.values(),
            key=lambda s: s["total_execution_ms"],
            reverse=True,
        )

        loaf_summary = {
            "total_loaf_entries": len(sample.associated_loaf_entries),
            "total_frame_duration_ms": round(total_frame_duration, 2),
            "total_blocking_duration_ms": round(total_blocking_duration, 2),
            "total_style_layout_duration_ms": round(total_style_layout_duration, 2),
            "attributed_scripts": sorted_scripts[:5],
        }

        # Contextual remediations
        remediations: List[str] = []
        target_desc = f" '{sample.target_element_selector}'" if sample.target_element_selector else ""

        if timings.dominant_subpart == InpBottleneckSubpart.INPUT_DELAY:
            remediations.append(
                f"Input delay accounts for {input_pct}% of latency. Main thread was busy when the user interacted with{target_desc}. Break up long background tasks using `scheduler.yield()` or microtask chunking."
            )
            if sorted_scripts and sorted_scripts[0]["is_third_party"]:
                remediations.append(
                    f"Third-party script '{sorted_scripts[0]['source_url']}' congested the main thread. Defer non-critical tag managers or offload to a Web Worker via Partytown."
                )
        elif timings.dominant_subpart == InpBottleneckSubpart.PROCESSING_DURATION:
            remediations.append(
                f"Processing duration accounts for {proc_pct}% of latency in event '{sample.event_type}'. Optimize synchronous JavaScript execution inside the event listener callback."
            )
            remediations.append(
                "Move heavy computation or serialization out of the event listener callback into a Web Worker or schedule with requestIdleCallback."
            )
        elif timings.dominant_subpart == InpBottleneckSubpart.PRESENTATION_DELAY:
            remediations.append(
                f"Presentation delay accounts for {pres_pct}% of latency. The browser was delayed rasterizing and painting the next frame after handler execution."
            )
            remediations.append(
                "Avoid forced synchronous layout thrashing (e.g. reading element.offsetHeight immediately after modifying styles). Batch DOM updates and leverage CSS content-visibility: auto."
            )
        else:
            remediations.append(
                "Interaction latency is distributed evenly across subparts. Audit both event listener execution time and post-render style recalcs."
            )

        if total_style_layout_duration > 30.0:
            remediations.append(
                f"High style and layout recalculation time ({round(total_style_layout_duration, 1)}ms) detected in LoAF entries. Simplify DOM hierarchy and avoid complex universal CSS selectors."
            )

        return SingleInteractionAuditResponse(
            interaction_id=sample.interaction_id,
            total_duration_ms=round(total, 2),
            rating=rating,
            dominant_subpart=timings.dominant_subpart,
            subpart_breakdown_percentages=breakdown,
            loaf_attribution_summary=loaf_summary,
            immediate_remediations=remediations,
        )

    def audit_rum_corpus(self, request: RumAuditRequest) -> RumAuditResponse:
        """Perform comprehensive Core Web Vitals RUM audit across user sessions with INP & LoAF."""
        url = request.url.strip()
        if not url:
            raise ValueError("URL cannot be empty.")

        # Organize sessions
        sessions_data: List[List[RumInteractionSample]] = []
        if request.session_samples:
            sessions_data.extend([s for s in request.session_samples if s])
        elif request.interaction_samples:
            sessions_data.append(request.interaction_samples)

        if not sessions_data:
            raise ValueError("No valid interaction samples or sessions provided for RUM audit.")

        session_summaries: List[InpSessionSummary] = []
        all_interactions: List[RumInteractionSample] = []

        for idx, session in enumerate(sessions_data):
            sess_id = f"session_{idx + 1}"
            summary = self.calculate_session_inp(sess_id, session)
            session_summaries.append(summary)
            all_interactions.extend(session)

        # Statistical INP across sessions
        session_inps = [s.session_inp_ms for s in session_summaries]
        total_sessions = len(session_inps)
        total_interactions = len(all_interactions)

        p75_inp = self.calculate_percentile(session_inps, 75.0)
        p90_inp = self.calculate_percentile(session_inps, 90.0)
        overall_rating = self.classify_rating(p75_inp)

        # Distribution
        good_count = sum(1 for s in session_summaries if s.session_rating == InpRating.GOOD)
        needs_imp_count = sum(1 for s in session_summaries if s.session_rating == InpRating.NEEDS_IMPROVEMENT)
        poor_count = sum(1 for s in session_summaries if s.session_rating == InpRating.POOR)

        good_pct = round((good_count / total_sessions) * 100.0, 1)
        needs_imp_pct = round((needs_imp_count / total_sessions) * 100.0, 1)
        poor_pct = round((poor_count / total_sessions) * 100.0, 1)

        # Average subparts across all interactions
        total_input_delay = sum(i.subpart_timings.input_delay_ms for i in all_interactions)
        total_proc_duration = sum(i.subpart_timings.processing_duration_ms for i in all_interactions)
        total_pres_delay = sum(i.subpart_timings.presentation_delay_ms for i in all_interactions)

        avg_input = total_input_delay / total_interactions if total_interactions > 0 else 0.0
        avg_proc = total_proc_duration / total_interactions if total_interactions > 0 else 0.0
        avg_pres = total_pres_delay / total_interactions if total_interactions > 0 else 0.0

        avg_subparts = self.decompose_subparts(avg_input, avg_proc, avg_pres)
        primary_bottleneck = avg_subparts.dominant_subpart

        # Worst offending elements
        element_stats: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"total_duration": 0.0, "count": 0, "max_duration": 0.0})
        for i in all_interactions:
            selector = i.target_element_selector or "unknown_element"
            element_stats[selector]["total_duration"] += i.subpart_timings.total_duration_ms
            element_stats[selector]["count"] += 1
            element_stats[selector]["max_duration"] = max(
                element_stats[selector]["max_duration"],
                i.subpart_timings.total_duration_ms,
            )

        worst_elements = [
            {
                "selector": sel,
                "interaction_count": data["count"],
                "average_latency_ms": round(data["total_duration"] / data["count"], 1),
                "worst_latency_ms": round(data["max_duration"], 1),
            }
            for sel, data in element_stats.items()
        ]
        worst_elements.sort(key=lambda x: x["worst_latency_ms"], reverse=True)

        # Script attribution from LoAF entries
        script_stats: Dict[str, Dict[str, Any]] = defaultdict(
            lambda: {
                "source_url": "",
                "execution_duration_ms": 0.0,
                "occurrences": 0,
                "is_third_party": False,
                "invoker_types": set(),
            }
        )
        total_frame_duration_all = 0.0
        total_blocking_duration_all = 0.0

        for i in all_interactions:
            for entry in i.associated_loaf_entries:
                total_frame_duration_all += entry.frame_duration_ms
                total_blocking_duration_all += entry.blocking_duration_ms
                for script in entry.scripts:
                    url_key = script.source_url
                    script_stats[url_key]["source_url"] = url_key
                    script_stats[url_key]["execution_duration_ms"] += script.execution_duration_ms
                    script_stats[url_key]["occurrences"] += 1
                    script_stats[url_key]["is_third_party"] = script.is_third_party or self.is_third_party_script(url_key)
                    script_stats[url_key]["invoker_types"].add(script.invoker_type.value)

        top_scripts = [
            {
                "source_url": data["source_url"],
                "total_execution_ms": round(data["execution_duration_ms"], 2),
                "occurrence_count": data["occurrences"],
                "is_third_party": data["is_third_party"],
                "invoker_types": sorted(list(data["invoker_types"])),
            }
            for data in script_stats.values()
        ]
        top_scripts.sort(key=lambda x: x["total_execution_ms"], reverse=True)

        blocking_ratio = 0.0
        if total_frame_duration_all > 0.0:
            blocking_ratio = min(1.0, round(total_blocking_duration_all / total_frame_duration_all, 3))

        # Actionable remediations
        remediations: List[str] = []
        if primary_bottleneck == InpBottleneckSubpart.INPUT_DELAY:
            remediations.append(
                f"Primary bottleneck is Input Delay (mean {avg_subparts.input_delay_ms}ms). "
                "Main thread is saturated with tasks before user interactions execute. "
                "Implement `scheduler.yield()` in long-running scripts and defer non-critical analytics."
            )
        elif primary_bottleneck == InpBottleneckSubpart.PROCESSING_DURATION:
            remediations.append(
                f"Primary bottleneck is Processing Duration (mean {avg_subparts.processing_duration_ms}ms). "
                "Event listener callbacks are executing heavy synchronous JavaScript. "
                "Debounce high-frequency inputs and offload computations to Web Workers."
            )
        elif primary_bottleneck == InpBottleneckSubpart.PRESENTATION_DELAY:
            remediations.append(
                f"Primary bottleneck is Presentation Delay (mean {avg_subparts.presentation_delay_ms}ms). "
                "The browser is stalled recalculating styles, layout, and compositing frames. "
                "Eliminate layout thrashing, reduce DOM tree depth, and apply CSS `content-visibility: auto`."
            )
        else:
            remediations.append(
                f"Interaction latency is balanced across all phases (total mean {avg_subparts.total_duration_ms}ms). "
                "Audit both input listener overhead and subsequent DOM paint cycles."
            )

        if top_scripts and top_scripts[0]["is_third_party"]:
            remediations.append(
                f"Top blocking script is third-party: '{top_scripts[0]['source_url']}' ({top_scripts[0]['total_execution_ms']}ms execution). "
                "Audit tag manager configurations, enable delay-loading, or utilize Partytown."
            )

        if worst_elements and worst_elements[0]["worst_latency_ms"] > self.CRUX_GOOD_THRESHOLD_MS:
            remediations.append(
                f"Highest latency target element is '{worst_elements[0]['selector']}' (peak {worst_elements[0]['worst_latency_ms']}ms). "
                "Inspect click/pointer event listeners attached to this element."
            )

        if blocking_ratio > 0.4:
            remediations.append(
                f"High LoAF blocking ratio ({round(blocking_ratio * 100, 1)}% of frame time spent in tasks >50ms). "
                "Break up execution chunks with yield points to ensure regular frame scheduling."
            )

        data_sufficient = total_sessions >= 10 or total_interactions >= 25

        summary = (
            f"RUM evaluation of {url} across {total_sessions} sessions ({total_interactions} interactions) "
            f"yields a p75 INP of {p75_inp}ms ({overall_rating.value.upper()}). "
            f"Good interactions: {good_pct}%, Needs Improvement: {needs_imp_pct}%, Poor: {poor_pct}%. "
            f"Primary bottleneck: {primary_bottleneck.value}."
        )

        analysis = InpDiagnosticAnalysis(
            p75_inp_ms=p75_inp,
            p90_inp_ms=p90_inp,
            overall_rating=overall_rating,
            total_sessions_evaluated=total_sessions,
            total_interactions_evaluated=total_interactions,
            good_percentage=good_pct,
            needs_improvement_percentage=needs_imp_pct,
            poor_percentage=poor_pct,
            primary_bottleneck_subpart=primary_bottleneck,
            average_subparts=avg_subparts,
            worst_offending_element_selectors=worst_elements[:5],
            top_culprit_scripts=top_scripts[:5],
            loaf_blocking_ratio=blocking_ratio,
        )

        return RumAuditResponse(
            url=url,
            device_type=request.device_type or "all",
            overall_rating=overall_rating,
            inp_analysis=analysis,
            actionable_remediations=remediations,
            rum_data_sufficiency=data_sufficient,
            summary=summary,
        )

    def get_catalog(self) -> LoafStandardsCatalogResponse:
        """Return official Google CrUX and W3C LoAF specifications catalog."""
        return LoafStandardsCatalogResponse(
            crux_inp_thresholds={
                "metric_name": "Interaction to Next Paint (INP)",
                "official_replacement_date": "March 12, 2024 (replaced FID)",
                "percentile_evaluated": "75th percentile (p75) across 28-day rolling window",
                "thresholds_ms": {
                    "good": "<= 200",
                    "needs_improvement": "201 - 500",
                    "poor": "> 500",
                },
                "qualifying_interactions": [
                    "Mouse clicks",
                    "Touchscreen taps",
                    "Physical keyboard keypresses",
                ],
                "non_qualifying_interactions": [
                    "Scrolling (mousewheel or gesture)",
                    "Page zooming",
                ],
            },
            subpart_target_budgets={
                "input_delay_ms": {
                    "target": "<= 50",
                    "cause_of_delay": "Long tasks blocking the main thread before event callback runs",
                },
                "processing_duration_ms": {
                    "target": "<= 50",
                    "cause_of_delay": "Heavy synchronous execution inside the event listener",
                },
                "presentation_delay_ms": {
                    "target": "<= 100",
                    "cause_of_delay": "Layout recalculation, style recalcs, compositor queuing, and frame presentation",
                },
            },
            loaf_spec_parameters={
                "w3c_status": "Chrome 123+ Stable API (replacing Long Tasks API)",
                "long_animation_frame_threshold_ms": "> 50ms",
                "script_attribution_threshold_ms": "> 5ms",
                "invoker_types": [
                    "event-listener",
                    "user-callback",
                    "resolve-promise",
                    "reject-promise",
                    "classic-script",
                    "module-script",
                ],
            },
            remediation_code_patterns={
                "scheduler_yield_pattern": (
                    "async function yieldToMain() {\n"
                    "  if ('scheduler' in window && 'yield' in window.scheduler) {\n"
                    "    await window.scheduler.yield();\n"
                    "  } else {\n"
                    "    await new Promise(resolve => setTimeout(resolve, 0));\n"
                    "  }\n"
                    "}"
                ),
                "debounced_input_listener": (
                    "function debounce(fn, delayMs = 150) {\n"
                    "  let timeoutId;\n"
                    "  return (...args) => {\n"
                    "    clearTimeout(timeoutId);\n"
                    "    timeoutId = setTimeout(() => fn(...args), delayMs);\n"
                    "  };\n"
                    "}"
                ),
                "web_worker_offload": (
                    "const worker = new Worker(new URL('./compute.worker.js', import.meta.url));\n"
                    "button.addEventListener('click', () => {\n"
                    "  showSpinner();\n"
                    "  worker.postMessage({ payload: data });\n"
                    "});"
                ),
                "batch_dom_reads_writes": (
                    "// Avoid reading layout immediately after writing\n"
                    "requestAnimationFrame(() => {\n"
                    "  element.classList.add('active');\n"
                    "  // Next frame reads do not trigger layout thrashing\n"
                    "});"
                ),
            },
            best_practices=[
                "Ensure 75% or more of page interactions complete in under 200ms.",
                "Adopt scheduler.yield() to break multi-step JavaScript operations into sub-50ms chunks.",
                "Audit third-party tag managers and customer chat widgets using Long Animation Frames attribution.",
                "Avoid synchronous layout properties (e.g. getBoundingClientRect, offsetTop) inside scroll or input handlers.",
                "Use CSS content-visibility: auto to skip off-screen rendering computations.",
            ],
        )
