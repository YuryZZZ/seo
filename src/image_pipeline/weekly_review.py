"""
WeeklyReview — Continuous improvement and drift detection.

Runs weekly to:
- Re-check style compliance against the current site
- Review prompt quality and generation outcomes
- Audit failed or weak images
- Refresh brand/style profiles if site changed
- Update prompt heuristics
- Revalidate metadata quality
- Sample outputs for quality drift
- Compare generated visuals against editorial/SEO performance
- Detect drift in brand style, prompt quality, subject interpretation,
  accessibility quality, metadata consistency, and model output reliability
"""

from __future__ import annotations

import json
import logging
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .style_memory import StyleMemory, StylePolicy
from .compliance_reviewer import ComplianceReviewer, ComplianceReport

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Review report
# ---------------------------------------------------------------------------

@dataclass
class DriftSignal:
    """A single drift signal detected during review."""
    category: str           # style, prompt, subject, accessibility, metadata, model
    severity: str           # info, warning, critical
    description: str
    current_value: str = ""
    expected_value: str = ""
    recommendation: str = ""


@dataclass
class WeeklyReviewReport:
    """Complete weekly review report."""

    # ── Timing ────────────────────────────────────────────────────
    review_date: str = ""
    period_start: str = ""
    period_end: str = ""

    # ── Generation stats ──────────────────────────────────────────
    total_generations: int = 0
    successful_generations: int = 0
    failed_generations: int = 0
    compliance_pass_rate: float = 0.0
    average_compliance_score: float = 0.0

    # ── Drift signals ─────────────────────────────────────────────
    drift_signals: List[DriftSignal] = field(default_factory=list)
    drift_detected: bool = False

    # ── Quality metrics ───────────────────────────────────────────
    prompt_quality_score: float = 0.0
    metadata_quality_score: float = 0.0
    style_consistency_score: float = 0.0

    # ── Issues ────────────────────────────────────────────────────
    weak_images: List[Dict[str, Any]] = field(default_factory=list)
    failed_images: List[Dict[str, Any]] = field(default_factory=list)

    # ── Recommendations ───────────────────────────────────────────
    recommendations: List[str] = field(default_factory=list)

    # ── Policy updates ────────────────────────────────────────────
    policy_update_needed: bool = False
    policy_changes: List[str] = field(default_factory=list)

    def summary(self) -> Dict[str, Any]:
        return {
            "date": self.review_date,
            "generations": self.total_generations,
            "success_rate": f"{(self.successful_generations / max(1, self.total_generations)) * 100:.0f}%",
            "compliance_pass_rate": f"{self.compliance_pass_rate * 100:.0f}%",
            "drift_detected": self.drift_detected,
            "drift_signals": len(self.drift_signals),
            "recommendations": len(self.recommendations),
            "policy_update_needed": self.policy_update_needed,
        }


# ---------------------------------------------------------------------------
# WeeklyReview
# ---------------------------------------------------------------------------

class WeeklyReview:
    """
    Runs a weekly quality review of the image pipeline.

    Analyzes:
    - All pipeline logs from the review period
    - Current style policy vs live site
    - Generation success/failure rates
    - Compliance scores and trends
    - Metadata consistency
    - Drift detection across all dimensions
    """

    def __init__(
        self,
        log_dir: str = "pipeline_logs",
        style_memory: Optional[StyleMemory] = None,
        output_dir: str = "weekly_reviews",
    ):
        self.log_dir = Path(log_dir)
        self.style_memory = style_memory or StyleMemory()
        self.output_dir = Path(output_dir)

    def run_review(
        self,
        site_analysis: Optional[Dict[str, Any]] = None,
        period_days: int = 7,
    ) -> WeeklyReviewReport:
        """
        Run a complete weekly review.

        Args:
            site_analysis: Fresh analysis of the live site (colors, styles, etc.)
            period_days: How many days to look back
        """
        report = WeeklyReviewReport(
            review_date=datetime.now(timezone.utc).isoformat(),
        )

        # ── Load pipeline logs ────────────────────────────────────
        logs = self._load_recent_logs(period_days)
        report.total_generations = len(logs)

        if not logs:
            report.recommendations.append(
                "No pipeline logs found for the review period. "
                "Run the pipeline on some pages to generate data."
            )
            return report

        # ── Generation stats ──────────────────────────────────────
        self._compute_generation_stats(report, logs)

        # ── Compliance analysis ───────────────────────────────────
        self._analyze_compliance(report, logs)

        # ── Prompt quality ────────────────────────────────────────
        self._analyze_prompt_quality(report, logs)

        # ── Prompt drift detection ────────────────────────────────
        self._detect_prompt_drift(report, logs)

        # ── Metadata quality ──────────────────────────────────────
        self._analyze_metadata_quality(report, logs)

        # ── Accessibility drift detection ──────────────────────────
        self._detect_accessibility_drift(report, logs)

        # ── Style drift detection ─────────────────────────────────
        if site_analysis:
            self._detect_style_drift(report, site_analysis)

        # ── Subject interpretation drift ──────────────────────────
        self._detect_subject_drift(report, logs)

        # ── Model output reliability ──────────────────────────────
        self._detect_model_drift(report, logs)

        # ── Generate recommendations ──────────────────────────────
        self._generate_recommendations(report)

        # ── Save report ───────────────────────────────────────────
        self._save_report(report)

        report.drift_detected = len(report.drift_signals) > 0

        logger.info(
            "Weekly review complete: %d generations, %.0f%% compliance, %d drift signals",
            report.total_generations,
            report.compliance_pass_rate * 100,
            len(report.drift_signals),
        )

        return report

    # ══════════════════════════════════════════════════════════════
    # Analysis methods
    # ══════════════════════════════════════════════════════════════

    def _compute_generation_stats(self, report: WeeklyReviewReport, logs: List[Dict]) -> None:
        """Compute basic generation statistics."""
        for log in logs:
            summary = log.get("result_summary", {})
            if summary.get("success"):
                report.successful_generations += 1
            else:
                report.failed_generations += 1
                report.failed_images.append({
                    "page_id": summary.get("page_id", ""),
                    "error": summary.get("error", "unknown"),
                })

    def _analyze_compliance(self, report: WeeklyReviewReport, logs: List[Dict]) -> None:
        """Analyze compliance scores across all generations."""
        scores = []
        passed = 0

        for log in logs:
            compliance = log.get("compliance")
            if compliance:
                score = compliance.get("overall_score", 0)
                scores.append(score)
                if compliance.get("approved"):
                    passed += 1

        if scores:
            report.average_compliance_score = sum(scores) / len(scores)
            report.compliance_pass_rate = passed / len(scores)
        else:
            report.average_compliance_score = 0.0
            report.compliance_pass_rate = 0.0

            # Detect weak images (low but passing)
            for i, log in enumerate(logs):
                compliance = log.get("compliance", {})
                score = compliance.get("overall_score", 0)
                if 0.5 <= score < 0.7:
                    report.weak_images.append({
                        "index": i,
                        "score": score,
                        "issues": compliance.get("warnings", []),
                    })

    def _analyze_prompt_quality(self, report: WeeklyReviewReport, logs: List[Dict]) -> None:
        """Analyze prompt quality signals."""
        prompt_lengths = []
        layer_counts = []

        for log in logs:
            prompt_data = log.get("prompt", {})
            positive = prompt_data.get("positive", "")
            layers = prompt_data.get("layers", {})

            if positive:
                prompt_lengths.append(len(positive))
            if layers:
                layer_counts.append(len(layers))

        if prompt_lengths:
            avg_length = sum(prompt_lengths) / len(prompt_lengths)
            # Good prompts are typically 200-800 chars
            if avg_length < 100:
                report.drift_signals.append(DriftSignal(
                    category="prompt",
                    severity="warning",
                    description=f"Average prompt length ({avg_length:.0f} chars) is below recommended minimum",
                    recommendation="Review prompt builder — prompts may be too terse",
                ))
            elif avg_length > 1000:
                report.drift_signals.append(DriftSignal(
                    category="prompt",
                    severity="info",
                    description=f"Average prompt length ({avg_length:.0f} chars) is high — may cause token truncation",
                    recommendation="Consider condensing prompt layers",
                ))

            report.prompt_quality_score = min(1.0, max(0.0,
                1.0 - abs(avg_length - 400) / 600))

    def _analyze_metadata_quality(self, report: WeeklyReviewReport, logs: List[Dict]) -> None:
        """Analyze metadata consistency."""
        alt_texts = []
        filenames = []
        captions = []
        missing_dimensions = 0
        metadata_completeness = 0

        for log in logs:
            metadata = log.get("metadata", {})
            if metadata.get("alt_text"):
                alt_texts.append(metadata["alt_text"])
            if metadata.get("filename"):
                filenames.append(metadata["filename"])
            if metadata.get("caption"):
                captions.append(metadata["caption"])

            # Track missing dimensions
            if not (metadata.get("width") and metadata.get("height")):
                missing_dimensions += 1

        total_logs = len(logs)

        # Check alt text quality
        alt_issues = 0
        for alt in alt_texts:
            if len(alt) > 125:
                alt_issues += 1
            if len(alt) < 10 and alt:  # too short (but not empty for decorative)
                alt_issues += 1
            # Check for keyword stuffing (same word 3+ times)
            words = alt.lower().split()
            if words:
                freq = Counter(words)
                if any(count >= 3 for count in freq.values()):
                    alt_issues += 1

        # Check filename consistency (slug-type-hash.webp pattern)
        filename_issues = 0
        filename_pattern_regex = r'^[a-z0-9\-]+\-[a-z]+\-[a-f0-9]{8}\.webp$'
        import re
        for filename in filenames:
            if not re.match(filename_pattern_regex, filename.lower()):
                filename_issues += 1

        # Check caption completeness for informational images
        missing_captions = 0
        for log in logs:
            img_type = log.get("result_summary", {}).get("image_type", "")
            if img_type in ["infographic", "chart", "diagram"]:
                if not log.get("metadata", {}).get("caption"):
                    missing_captions += 1

        # Calculate metadata completeness rate
        completeness_score = 1.0
        issues = alt_issues + filename_issues + missing_dimensions
        if logs:
            completeness_score = 1.0 - (issues / (total_logs * 3))  # 3 main metadata fields
            completeness_score = max(0.0, min(1.0, completeness_score))

        if alt_texts:
            report.metadata_quality_score = completeness_score
        else:
            report.metadata_quality_score = 0.5

        # Report issues
        if alt_issues > 0:
            report.drift_signals.append(DriftSignal(
                category="metadata",
                severity="warning",
                description=f"{alt_issues} alt text quality issues detected in {len(alt_texts)} images",
                recommendation="Review alt text generation — check for length, specificity, and keyword stuffing",
            ))

        if filename_issues > 0:
            report.drift_signals.append(DriftSignal(
                category="metadata",
                severity="info",
                description=f"{filename_issues} filenames do not match expected pattern (slug-type-hash.webp)",
                current_value=f"{filename_issues}/{len(filenames)} non-compliant",
                expected_value="slug-type-hash.webp pattern",
                recommendation="Ensure filename generation follows consistent slug-type-hash.webp naming",
            ))

        if missing_dimensions > 0:
            report.drift_signals.append(DriftSignal(
                category="metadata",
                severity="warning",
                description=f"{missing_dimensions} images missing dimensions metadata",
                recommendation="Ensure image metadata includes width and height",
            ))

        if missing_captions > 0:
            report.drift_signals.append(DriftSignal(
                category="metadata",
                severity="info",
                description=f"{missing_captions} informational images (infographic/chart/diagram) missing captions",
                recommendation="Add descriptive captions to informational image types",
            ))

    def _detect_style_drift(self, report: WeeklyReviewReport, site_analysis: Dict) -> None:
        """Detect drift between current policy and live site."""
        if not self.style_memory.policy:
            return

        drift_result = self.style_memory.detect_drift(site_analysis)
        if drift_result.get("drift_detected"):
            for change in drift_result.get("changes", []):
                report.drift_signals.append(DriftSignal(
                    category="style",
                    severity=change.get("severity", "warning"),
                    description=f"Style drift in {change['field']}",
                    current_value=str(change.get("old", "")),
                    expected_value=str(change.get("new", "")),
                    recommendation="Update style policy to match current site",
                ))
            report.policy_update_needed = True
            report.policy_changes.append(f"{len(drift_result.get('changes', []))} style changes detected")

    def _detect_subject_drift(self, report: WeeklyReviewReport, logs: List[Dict]) -> None:
        """Detect drift in subject interpretation."""
        type_counts: Dict[str, int] = {}
        subject_keywords: List[str] = []

        for log in logs:
            summary = log.get("result_summary", {})
            img_type = summary.get("image_type", "")
            if img_type:
                type_counts[img_type] = type_counts.get(img_type, 0) + 1

            # Collect subject keywords from metadata or prompt
            metadata = log.get("metadata", {})
            if metadata.get("subject"):
                subject_keywords.append(metadata.get("subject", ""))

        # Check 1: All images use the same type (original check)
        if type_counts and len(type_counts) == 1 and len(logs) > 5:
            sole_type = list(type_counts.keys())[0]
            report.drift_signals.append(DriftSignal(
                category="subject",
                severity="warning",
                description=f"All {len(logs)} images used the same type: {sole_type}",
                recommendation="Review image decisioner — may be defaulting to one type",
            ))

        # Check 2: Insufficient diversity for 10+ generations
        if len(logs) >= 10 and type_counts and len(type_counts) < 3:
            report.drift_signals.append(DriftSignal(
                category="subject",
                severity="warning",
                description=f"Low image type diversity: only {len(type_counts)} types across {len(logs)} generations",
                expected_value="at least 3 different types",
                current_value=f"{len(type_counts)} types",
                recommendation="Expand image type coverage — review page context to identify missed opportunities",
            ))

        # Check 3: Repetitive focal subjects (same subject > 60% of time)
        if subject_keywords:
            keyword_counts = Counter(subject_keywords)
            most_common_keyword, count = keyword_counts.most_common(1)[0]
            repetition_rate = count / len(subject_keywords)

            if repetition_rate > 0.6 and len(logs) >= 5:
                report.drift_signals.append(DriftSignal(
                    category="subject",
                    severity="warning",
                    description=f"Repetitive focal subject: '{most_common_keyword}' appears in {repetition_rate:.0%} of images",
                    expected_value="subject diversity > 40%",
                    current_value=f"{most_common_keyword}: {repetition_rate:.0%}",
                    recommendation="Review prompt builder subject selection — vary focal subjects to match page intent",
                ))

    def _detect_prompt_drift(self, report: WeeklyReviewReport, logs: List[Dict]) -> None:
        """Detect drift in prompt quality and structure."""
        required_layers = {"page", "intent", "brand", "image_type", "composition", "semantic", "compliance", "output"}
        missing_layer_issues = 0
        negative_prompt_issues = 0
        prompt_phrases: List[str] = []
        prompt_count = 0

        for log in logs:
            prompt_data = log.get("prompt", {})
            layers = prompt_data.get("layers", {})
            positive = prompt_data.get("positive", "")
            negative = prompt_data.get("negative", "")

            # Check 1: Required layers completeness
            if layers:
                present_layers = set(layers.keys())
                missing_layers = required_layers - present_layers
                if missing_layers:
                    missing_layer_issues += 1

            # Check 2: Negative prompt content (should include text, watermark, logo)
            if negative:
                required_negatives = {"text", "watermark", "logo"}
                negative_lower = negative.lower()
                missing_negatives = [
                    neg for neg in required_negatives
                    if neg not in negative_lower
                ]
                if missing_negatives:
                    negative_prompt_issues += 1

            # Collect prompt phrases for diversity check
            if positive:
                prompt_count += 1
                # Extract multi-word phrases (2-4 words) from positive prompt
                words = positive.split()
                for i in range(len(words) - 1):
                    phrase = " ".join(words[i:i+2]).lower()
                    if len(phrase) > 5:  # filter out very short phrases
                        prompt_phrases.append(phrase)

        # Report missing layers
        if missing_layer_issues > 0:
            percentage = (missing_layer_issues / max(1, len(logs))) * 100
            report.drift_signals.append(DriftSignal(
                category="prompt",
                severity="warning",
                description=f"{missing_layer_issues} prompts missing required layers ({percentage:.0f}%)",
                expected_value=f"all 8 layers: {', '.join(sorted(required_layers))}",
                current_value=f"{missing_layer_issues} incomplete",
                recommendation="Review prompt builder — ensure all 8 layers are populated for each generation",
            ))

        # Report negative prompt issues
        if negative_prompt_issues > 0:
            percentage = (negative_prompt_issues / max(1, len(logs))) * 100
            report.drift_signals.append(DriftSignal(
                category="prompt",
                severity="warning",
                description=f"{negative_prompt_issues} prompts missing text/watermark/logo negatives ({percentage:.0f}%)",
                expected_value="negative prompt includes: text, watermark, logo",
                current_value=f"{negative_prompt_issues} incomplete",
                recommendation="Add comprehensive negative prompts to exclude text, watermarks, and logos",
            ))

        # Check prompt diversity (phrase repetition)
        if prompt_phrases:
            phrase_counts = Counter(prompt_phrases)
            most_common_phrase, count = phrase_counts.most_common(1)[0]
            repetition_rate = count / len(prompt_phrases)

            if repetition_rate > 0.5:  # phrase appears in > 50% of prompts
                report.drift_signals.append(DriftSignal(
                    category="prompt",
                    severity="info",
                    description=f"Low prompt diversity: phrase '{most_common_phrase}' appears in {repetition_rate:.0%} of prompts",
                    expected_value="unique phrases in < 50% of prompts",
                    current_value=f"repetition rate: {repetition_rate:.0%}",
                    recommendation="Vary prompt phrasing to improve diversity and prevent model saturation",
                ))

    def _detect_model_drift(self, report: WeeklyReviewReport, logs: List[Dict]) -> None:
        """Detect model reliability issues."""
        failure_rate = report.failed_generations / max(1, report.total_generations)
        if failure_rate > 0.2:
            report.drift_signals.append(DriftSignal(
                category="model",
                severity="critical",
                description=f"High generation failure rate: {failure_rate:.0%}",
                recommendation="Check API status, credit balance, and model availability",
            ))

    def _detect_accessibility_drift(self, report: WeeklyReviewReport, logs: List[Dict]) -> None:
        """Detect accessibility and SEO quality drift."""
        widths = []
        webp_count = 0
        missing_dimension_count = 0
        total_images = 0

        for log in logs:
            metadata = log.get("metadata", {})
            width = metadata.get("width")
            height = metadata.get("height")
            filename = metadata.get("filename", "")

            total_images += 1

            # Check 1: Image width (Google Discover minimum is 1200px)
            if width:
                widths.append(int(width) if isinstance(width, (int, str)) else 0)

            # Check 2: WebP conversion
            if filename.lower().endswith(".webp"):
                webp_count += 1

            # Check 3: Missing dimensions
            if not (width and height):
                missing_dimension_count += 1

        # Report: Average width below 1200px
        if widths:
            avg_width = sum(widths) / len(widths)
            below_minimum = sum(1 for w in widths if w < 1200)

            if avg_width < 1200:
                report.drift_signals.append(DriftSignal(
                    category="accessibility",
                    severity="warning",
                    description=f"Average image width ({avg_width:.0f}px) below Google Discover minimum",
                    expected_value="1200px minimum width",
                    current_value=f"{avg_width:.0f}px average",
                    recommendation="Generate images at minimum 1200x800px for Google Discover eligibility",
                ))

            if below_minimum > 0:
                percentage = (below_minimum / len(widths)) * 100
                report.drift_signals.append(DriftSignal(
                    category="accessibility",
                    severity="info",
                    description=f"{below_minimum} images below 1200px minimum ({percentage:.0f}%)",
                    recommendation="Review image generation settings — ensure minimum width of 1200px",
                ))

        # Report: WebP conversion rate below 95%
        if total_images > 0:
            webp_rate = webp_count / total_images
            if webp_rate < 0.95:
                percentage = webp_rate * 100
                report.drift_signals.append(DriftSignal(
                    category="accessibility",
                    severity="warning",
                    description=f"WebP conversion rate ({percentage:.0f}%) below 95% target",
                    expected_value="95% of images in WebP format",
                    current_value=f"{webp_count}/{total_images} WebP ({percentage:.0f}%)",
                    recommendation="Ensure image post-processing converts all images to WebP format",
                ))

        # Report: Missing dimensions
        if missing_dimension_count > 0:
            percentage = (missing_dimension_count / total_images) * 100
            report.drift_signals.append(DriftSignal(
                category="accessibility",
                severity="warning",
                description=f"{missing_dimension_count} images missing width/height metadata ({percentage:.0f}%)",
                recommendation="Extract and store image dimensions for all generated images",
            ))

    def _generate_recommendations(self, report: WeeklyReviewReport) -> None:
        """Generate actionable recommendations."""

        if report.compliance_pass_rate < 0.8:
            report.recommendations.append(
                "Compliance pass rate below 80% — review prompt constraints "
                "and negative prompts for gaps."
            )

        if report.weak_images:
            report.recommendations.append(
                f"{len(report.weak_images)} images scored between 0.5–0.7. "
                "Consider manual review of these borderline cases."
            )

        if report.policy_update_needed:
            report.recommendations.append(
                "Style policy needs updating — site design may have changed. "
                "Run style analysis and rebuild policy."
            )

        if report.prompt_quality_score < 0.5:
            report.recommendations.append(
                "Prompt quality score is low — review prompt builder layers "
                "for completeness and relevance."
            )

        if report.metadata_quality_score < 0.7:
            report.recommendations.append(
                "Metadata quality issues detected — audit alt text for "
                "length, accuracy, and keyword discipline."
            )

        if not report.drift_signals and report.total_generations > 5:
            report.recommendations.append(
                "No drift detected. System operating within expected parameters."
            )

    # ══════════════════════════════════════════════════════════════
    # I/O
    # ══════════════════════════════════════════════════════════════

    def _load_recent_logs(self, period_days: int) -> List[Dict]:
        """Load pipeline logs from the last N days."""
        if not self.log_dir.exists():
            return []

        logs = []
        for log_file in sorted(self.log_dir.glob("pipeline_*.json")):
            try:
                data = json.loads(log_file.read_text(encoding="utf-8"))
                logs.append(data)
            except Exception as e:
                logger.warning("Failed to load log %s: %s", log_file, e)

        # In production, filter by timestamp
        # For now, return all logs (the period_days filter would use the timestamp field)
        return logs[-100:]  # cap at last 100

    def _save_report(self, report: WeeklyReviewReport) -> None:
        """Save the weekly review report."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        report_path = self.output_dir / f"review_{report.review_date[:10]}.json"

        data = {
            "summary": report.summary(),
            "generation_stats": {
                "total": report.total_generations,
                "successful": report.successful_generations,
                "failed": report.failed_generations,
            },
            "quality_scores": {
                "compliance_pass_rate": report.compliance_pass_rate,
                "average_compliance": report.average_compliance_score,
                "prompt_quality": report.prompt_quality_score,
                "metadata_quality": report.metadata_quality_score,
                "style_consistency": report.style_consistency_score,
            },
            "drift_signals": [
                {
                    "category": s.category,
                    "severity": s.severity,
                    "description": s.description,
                    "recommendation": s.recommendation,
                }
                for s in report.drift_signals
            ],
            "weak_images": report.weak_images,
            "failed_images": report.failed_images,
            "recommendations": report.recommendations,
            "policy_update_needed": report.policy_update_needed,
        }

        report_path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        logger.info("Saved weekly review to %s", report_path)
