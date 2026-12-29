"""
Core Web Vitals (CWV) & Real-User Experience (CrUX) Diagnostic Engine.

Implements Google's official 2025/2026 Core Web Vitals assessment guidelines:
- LCP (Largest Contentful Paint): Good <= 2500ms, Needs Improvement <= 4000ms, Poor > 4000ms (Weight: 25%)
- INP (Interaction to Next Paint): Good <= 200ms, Needs Improvement <= 500ms, Poor > 500ms (Weight: 25%)
- CLS (Cumulative Layout Shift): Good <= 0.10, Needs Improvement <= 0.25, Poor > 0.25 (Weight: 25%)
- FCP (First Contentful Paint): Good <= 1800ms, Needs Improvement <= 3000ms, Poor > 3000ms (Weight: 12.5%)
- TTFB (Time to First Byte): Good <= 800ms, Needs Improvement <= 1800ms, Poor > 1800ms (Weight: 12.5%)

Assessment: PASS strictly requires LCP, INP, and CLS to all achieve 'GOOD'. Otherwise FAIL.
"""

from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Tuple

from src.api.schemas import (
    CWVAssessmentResult,
    CWVBottleneck,
    CWVBottleneckCategory,
    CWVDiagnosticRequest,
    CWVDiagnosticResponse,
    CWVMetricDetail,
    CWVMetricRating,
    CWVThresholdsResponse,
)


class _HTMLStructureScanner(HTMLParser):
    """Fast, memory-efficient SAX-style HTML scanner for performance bottlenecks."""

    def __init__(self):
        super().__init__()
        self.total_nodes = 0
        self.in_head = False
        self.images: List[Dict[str, str]] = []
        self.scripts: List[Dict[str, str]] = []
        self.stylesheets: List[Dict[str, str]] = []
        self.preloads: List[Dict[str, str]] = []
        self.inline_script_chars = 0
        self.in_script = False

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]):
        self.total_nodes += 1
        attr_dict = {k.lower(): (v or "") for k, v in attrs}

        if tag.lower() == "head":
            self.in_head = True
        elif tag.lower() == "img":
            self.images.append(attr_dict)
        elif tag.lower() == "script":
            self.in_script = True
            attr_dict["_in_head"] = "true" if self.in_head else "false"
            self.scripts.append(attr_dict)
        elif tag.lower() == "link":
            rel = attr_dict.get("rel", "").lower()
            if rel == "stylesheet":
                self.stylesheets.append(attr_dict)
            elif "preload" in rel:
                self.preloads.append(attr_dict)

    def handle_endtag(self, tag: str):
        if tag.lower() == "head":
            self.in_head = False
        elif tag.lower() == "script":
            self.in_script = False

    def handle_data(self, data: str):
        if self.in_script:
            self.inline_script_chars += len(data)


class CWVEngine:
    """Diagnostic engine for Google Core Web Vitals and real-user experience."""

    METRIC_CONFIGS: Dict[str, Dict[str, Any]] = {
        "LCP": {
            "name": "Largest Contentful Paint",
            "unit": "ms",
            "weight": 0.25,
            "threshold_good": 2500.0,
            "threshold_poor": 4000.0,
            "is_core": True,
        },
        "INP": {
            "name": "Interaction to Next Paint",
            "unit": "ms",
            "weight": 0.25,
            "threshold_good": 200.0,
            "threshold_poor": 500.0,
            "is_core": True,
        },
        "CLS": {
            "name": "Cumulative Layout Shift",
            "unit": "unitless",
            "weight": 0.25,
            "threshold_good": 0.10,
            "threshold_poor": 0.25,
            "is_core": True,
        },
        "FCP": {
            "name": "First Contentful Paint",
            "unit": "ms",
            "weight": 0.125,
            "threshold_good": 1800.0,
            "threshold_poor": 3000.0,
            "is_core": False,
        },
        "TTFB": {
            "name": "Time to First Byte",
            "unit": "ms",
            "weight": 0.125,
            "threshold_good": 800.0,
            "threshold_poor": 1800.0,
            "is_core": False,
        },
    }

    @classmethod
    def rate_metric(cls, metric: str, value: float) -> Tuple[CWVMetricRating, float]:
        """Determines Google CrUX rating and normalized score (0-100) for a metric."""
        cfg = cls.METRIC_CONFIGS.get(metric)
        if not cfg:
            return CWVMetricRating.NEEDS_IMPROVEMENT, 50.0

        t_good = cfg["threshold_good"]
        t_poor = cfg["threshold_poor"]

        if value <= t_good:
            rating = CWVMetricRating.GOOD
            ratio = max(0.0, value / t_good)
            score = round(100.0 - (ratio * 10.0), 2)
        elif value <= t_poor:
            rating = CWVMetricRating.NEEDS_IMPROVEMENT
            ratio = (value - t_good) / (t_poor - t_good)
            score = round(89.0 - (ratio * 39.0), 2)
        else:
            rating = CWVMetricRating.POOR
            excess = value - t_poor
            ratio = min(1.0, excess / t_poor)
            score = round(max(0.0, 49.0 - (ratio * 49.0)), 2)

        return rating, score

    @classmethod
    def scan_html(cls, html_content: str) -> Tuple[_HTMLStructureScanner, List[CWVBottleneck]]:
        """Parses HTML content to detect layout shifts, render blocking, and DOM bottlenecks."""
        scanner = _HTMLStructureScanner()
        try:
            scanner.feed(html_content)
        except Exception:
            pass

        bottlenecks: List[CWVBottleneck] = []

        # 1. Inspect Images for missing width/height attributes (Causes Cumulative Layout Shift)
        unsized_images = []
        for img in scanner.images:
            has_w = bool(img.get("width"))
            has_h = bool(img.get("height"))
            style = img.get("style", "")
            has_aspect_ratio = "aspect-ratio" in style.lower()
            if not ((has_w and has_h) or has_aspect_ratio):
                src = img.get("src", "image")
                unsized_images.append(src)

        if unsized_images:
            sample_src = unsized_images[0]
            bottlenecks.append(
                CWVBottleneck(
                    category=CWVBottleneckCategory.CLS_LAYOUT_STABILITY,
                    title=f"{len(unsized_images)} image(s) missing explicit dimensions or aspect-ratio",
                    description=(
                        f"Images rendered without width and height attributes force browser reflows "
                        f"when headers download, causing visual shifts and degrading CLS. Sample: '{sample_src}'."
                    ),
                    impact_metric="CLS",
                    estimated_savings=f"~{min(0.28, len(unsized_images) * 0.05):.2f} CLS",
                    remediation_snippet=(
                        f"Set explicit width and height attributes on <img> tags:\n"
                        f'<img src="{sample_src}" width="800" height="450" loading="lazy" decoding="async" alt="Hero">'
                    ),
                )
            )

        # 2. Inspect Hero Image Preload (Impacts LCP)
        hero_preloaded = any(p.get("as", "").lower() == "image" for p in scanner.preloads)
        has_high_priority_img = any(img.get("fetchpriority", "").lower() == "high" for img in scanner.images)

        if scanner.images and not (hero_preloaded or has_high_priority_img):
            first_img_src = scanner.images[0].get("src", "/hero.webp")
            bottlenecks.append(
                CWVBottleneck(
                    category=CWVBottleneckCategory.LCP_RESOURCE_LOADING,
                    title="Hero image missing preload and fetchpriority='high'",
                    description=(
                        "The primary image is discovered late in the browser waterfall. "
                        "Preload in <head> to prioritize LCP discovery."
                    ),
                    impact_metric="LCP",
                    estimated_savings="~400ms - 850ms LCP",
                    remediation_snippet=(
                        f'<link rel="preload" as="image" href="{first_img_src}" fetchpriority="high">\n'
                        f'<img src="{first_img_src}" fetchpriority="high" decoding="async" alt="Hero">'
                    ),
                )
            )

        # 3. Inspect Render-Blocking Scripts
        blocking_scripts = []
        for s in scanner.scripts:
            src = s.get("src")
            in_head = s.get("_in_head") == "true"
            is_async = "async" in s
            is_defer = "defer" in s
            is_module = s.get("type", "").lower() == "module"
            if src and (in_head or not (is_async or is_defer or is_module)):
                blocking_scripts.append(src)

        if blocking_scripts:
            first_script = blocking_scripts[0]
            bottlenecks.append(
                CWVBottleneck(
                    category=CWVBottleneckCategory.RENDER_BLOCKING_RESOURCES,
                    title=f"{len(blocking_scripts)} synchronous render-blocking script(s)",
                    description=(
                        "Synchronous scripts block the HTML parser and delay FCP and LCP milestones."
                    ),
                    impact_metric="LCP / FCP",
                    estimated_savings=f"~{len(blocking_scripts) * 200}ms LCP/FCP",
                    remediation_snippet=f'<script src="{first_script}" defer></script>',
                )
            )

        # 4. Inspect Synchronous Stylesheets
        if len(scanner.stylesheets) > 3:
            bottlenecks.append(
                CWVBottleneck(
                    category=CWVBottleneckCategory.RENDER_BLOCKING_RESOURCES,
                    title=f"Excessive external stylesheets ({len(scanner.stylesheets)} link elements)",
                    description="Multiple external stylesheets generate serial network roundtrips.",
                    impact_metric="FCP",
                    estimated_savings="~250ms - 500ms FCP",
                    remediation_snippet='<link rel="preload" href="/style.css" as="style" onload="this.onload=null;this.rel=\'stylesheet\'">',
                )
            )

        # 5. Inspect Heavy Inline Scripts
        if scanner.inline_script_chars > 35000:
            bottlenecks.append(
                CWVBottleneck(
                    category=CWVBottleneckCategory.INP_MAIN_THREAD,
                    title=f"Substantial inline JavaScript ({scanner.inline_script_chars:,} chars)",
                    description="Heavy inline script evaluation monopolizes the main thread, degrading INP.",
                    impact_metric="INP",
                    estimated_savings="~120ms - 250ms INP",
                    remediation_snippet="Defer heavy inline execution using requestIdleCallback() or chunk long tasks.",
                )
            )

        # 6. Inspect Excessive DOM Size
        if scanner.total_nodes > 800:
            bottlenecks.append(
                CWVBottleneck(
                    category=CWVBottleneckCategory.DOM_SIZE,
                    title=f"Excessive DOM tree size ({scanner.total_nodes:,} elements)",
                    description=(
                        "Large DOM structures increase memory consumption and cause longer layout reflows, "
                        "degrading Interaction to Next Paint (INP)."
                    ),
                    impact_metric="INP / CLS",
                    estimated_savings="Reduced reflow duration and lower memory consumption",
                    remediation_snippet="Flatten DOM tree and reduce nesting. Virtualize large lists and remove unused wrappers.",
                )
            )

        return scanner, bottlenecks

    @classmethod
    def diagnose(cls, req: CWVDiagnosticRequest) -> CWVDiagnosticResponse:
        """Executes complete Core Web Vitals diagnosis and Page Experience assessment."""
        # If no metrics and no HTML provided, return empty fail response
        metric_inputs = {
            "LCP": req.lcp_ms,
            "INP": req.inp_ms,
            "CLS": req.cls,
            "FCP": req.fcp_ms,
            "TTFB": req.ttfb_ms,
        }
        provided_metrics = {k: v for k, v in metric_inputs.items() if v is not None}

        if not provided_metrics and not req.html_content:
            return CWVDiagnosticResponse(
                url=req.url,
                assessment=CWVAssessmentResult.FAIL,
                overall_cwv_score=0.0,
                metrics=[],
                bottlenecks=[],
                recommendations=["No metrics or HTML content provided for evaluation."],
            )

        bottlenecks: List[CWVBottleneck] = []
        scanner: Optional[_HTMLStructureScanner] = None

        if req.html_content:
            scanner, bottlenecks = cls.scan_html(req.html_content)

        # Evaluate metric details
        metrics: List[CWVMetricDetail] = []
        weighted_score_sum = 0.0
        total_weight = 0.0

        for metric_key, val in provided_metrics.items():
            cfg = cls.METRIC_CONFIGS[metric_key]
            rating, score = cls.rate_metric(metric_key, val)
            weight = cfg["weight"]
            weighted_score_sum += score * weight
            total_weight += weight

            metrics.append(
                CWVMetricDetail(
                    metric=metric_key,
                    name=cfg["name"],
                    value=val,
                    unit=cfg["unit"],
                    rating=rating,
                    score=score,
                    weight=weight,
                    threshold_good=cfg["threshold_good"],
                    threshold_poor=cfg["threshold_poor"],
                )
            )

            # Metric-specific bottleneck identification when metric is degraded
            if rating != CWVMetricRating.GOOD:
                if metric_key == "INP":
                    bottlenecks.append(
                        CWVBottleneck(
                            category=CWVBottleneckCategory.INP_MAIN_THREAD,
                            title=f"High Interaction to Next Paint (INP: {val:.0f}ms)",
                            description="Main thread long tasks delay browser responsiveness to user input.",
                            impact_metric="INP",
                            estimated_savings=f"~{max(0.0, val - 200.0):.0f}ms INP",
                            remediation_snippet="Break up long tasks using scheduler.yield() or Web Workers.",
                        )
                    )
                elif metric_key == "LCP" and not any(b.category == CWVBottleneckCategory.LCP_RESOURCE_LOADING for b in bottlenecks):
                    bottlenecks.append(
                        CWVBottleneck(
                            category=CWVBottleneckCategory.LCP_RESOURCE_LOADING,
                            title=f"Suboptimal Largest Contentful Paint (LCP: {val:.0f}ms)",
                            description="LCP element loading delayed by render-blocking resources or late asset discovery.",
                            impact_metric="LCP",
                            estimated_savings=f"~{max(0.0, val - 2500.0):.0f}ms LCP",
                            remediation_snippet='<link rel="preload" as="image" href="/hero.webp" fetchpriority="high">',
                        )
                    )
                elif metric_key == "CLS" and not any(b.category == CWVBottleneckCategory.CLS_LAYOUT_STABILITY for b in bottlenecks):
                    bottlenecks.append(
                        CWVBottleneck(
                            category=CWVBottleneckCategory.CLS_LAYOUT_STABILITY,
                            title=f"Elevated Cumulative Layout Shift (CLS: {val:.2f})",
                            description="Unexpected layout movement caused by dynamically injected content or unsized images.",
                            impact_metric="CLS",
                            estimated_savings=f"~{max(0.0, val - 0.10):.2f} CLS",
                            remediation_snippet="Reserve layout space using CSS aspect-ratio and explicit dimensions.",
                        )
                    )

        # Check TTFB bottleneck
        if req.ttfb_ms is not None and req.ttfb_ms > cls.METRIC_CONFIGS["TTFB"]["threshold_good"]:
            bottlenecks.append(
                CWVBottleneck(
                    category=CWVBottleneckCategory.SERVER_LATENCY,
                    title=f"Slow Server Response Time (TTFB: {req.ttfb_ms:.0f}ms)",
                    description="Time to First Byte exceeds 800ms recommended threshold.",
                    impact_metric="TTFB / LCP",
                    estimated_savings=f"~{req.ttfb_ms - 400:.0f}ms TTFB",
                    remediation_snippet=(
                        "Configure CDN edge caching with proper Cache-Control headers and enable HTTP/3 (QUIC)."
                    ),
                )
            )

        overall_score = round(weighted_score_sum / total_weight, 2) if total_weight > 0 else 0.0

        # Determine official Google CWV Assessment:
        # Pass requires LCP, INP, and CLS to be evaluated and all rated GOOD.
        core_metrics = [m for m in metrics if cls.METRIC_CONFIGS[m.metric]["is_core"]]
        has_all_core = len(core_metrics) == 3
        all_core_good = has_all_core and all(m.rating == CWVMetricRating.GOOD for m in core_metrics)
        no_poor_metrics = all(m.rating != CWVMetricRating.POOR for m in metrics)

        assessment = CWVAssessmentResult.PASS if (all_core_good and no_poor_metrics) else CWVAssessmentResult.FAIL

        # Build prioritized actionable recommendations
        recommendations: List[str] = []
        if assessment == CWVAssessmentResult.PASS:
            recommendations.append(
                "All evaluated metrics pass CrUX standards with excellent real-user performance."
            )
        else:
            if any(m.metric == "INP" and m.rating != CWVMetricRating.GOOD for m in metrics):
                recommendations.append("Reduce INP by breaking up long tasks and yielding to main thread.")
            if any(m.metric == "LCP" and m.rating != CWVMetricRating.GOOD for m in metrics):
                recommendations.append("Improve LCP by preloading hero assets and optimizing resource delivery.")
            if any(m.metric == "CLS" and m.rating != CWVMetricRating.GOOD for m in metrics):
                recommendations.append("Stabilize CLS by setting explicit image dimensions and reserving layout space.")
            if any(m.metric == "FCP" and m.rating != CWVMetricRating.GOOD for m in metrics):
                recommendations.append("Improve FCP by eliminating render-blocking CSS and JavaScript.")

        if any(b.category == CWVBottleneckCategory.DOM_SIZE for b in bottlenecks):
            recommendations.append("Flatten DOM tree and reduce nesting to lower memory footprint and layout cost.")

        for b in bottlenecks:
            recommendation_text = f"Fix {b.impact_metric}: {b.title}."
            if recommendation_text not in recommendations:
                recommendations.append(recommendation_text)

        return CWVDiagnosticResponse(
            url=req.url,
            assessment=assessment,
            overall_cwv_score=overall_score,
            metrics=metrics,
            bottlenecks=bottlenecks,
            recommendations=recommendations,
        )

    @classmethod
    def get_thresholds(cls) -> CWVThresholdsResponse:
        """Returns official Google 2025/2026 Core Web Vitals thresholds and assessment criteria."""
        thresholds_dict: Dict[str, Dict[str, Any]] = {}
        weights_dict: Dict[str, float] = {}

        for key, cfg in cls.METRIC_CONFIGS.items():
            thresholds_dict[key] = {
                "name": cfg["name"],
                "unit": cfg["unit"],
                "good": cfg["threshold_good"],
                "poor": cfg["threshold_poor"],
                "is_core": cfg["is_core"],
            }
            weights_dict[key] = cfg["weight"]

        return CWVThresholdsResponse(
            thresholds=thresholds_dict,
            assessment_rule=(
                "Google Page Experience requires LCP <= 2500ms, INP <= 200ms, and CLS <= 0.10 simultaneously."
            ),
            weights=weights_dict,
        )
