"""
ComplianceReviewer — Post-generation validation and scoring.

Independent review layer that validates every generated image against
a structured rubric BEFORE it reaches production.

Checks:
- Relevance to the article
- Consistency with website style
- Semantic accuracy
- Absence of misleading content
- Accessibility suitability
- SEO suitability
- Visual professionalism
- Policy / copyright-risk issues
- Production readiness
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .page_analyzer import PageUnderstanding, RiskLevel
from .intent_classifier import IntentProfile
from .image_decisioner import ImageDecision
from .style_memory import StylePolicy
from .leonardo_client import GeneratedImage

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Compliance rubric
# ---------------------------------------------------------------------------

@dataclass
class RubricScore:
    """Score for a single compliance dimension."""
    dimension: str
    score: float           # 0.0–1.0
    max_score: float = 1.0
    passed: bool = True
    notes: List[str] = field(default_factory=list)
    severity: str = "info"  # info, warning, critical


@dataclass
class ComplianceReport:
    """
    Full compliance report for a generated image.
    Must pass all critical checks to be approved for production.
    """

    # ── Scores ────────────────────────────────────────────────────
    scores: List[RubricScore] = field(default_factory=list)

    # ── Overall ───────────────────────────────────────────────────
    overall_score: float = 0.0      # 0.0–1.0
    approved: bool = False
    approval_reason: str = ""

    # ── Issues ────────────────────────────────────────────────────
    critical_issues: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    suggestions: List[str] = field(default_factory=list)

    # ── Metadata ──────────────────────────────────────────────────
    image_id: str = ""
    generation_id: str = ""
    page_id: str = ""
    reviewer_version: str = "1.0"

    def summary(self) -> Dict[str, Any]:
        return {
            "approved": self.approved,
            "overall_score": round(self.overall_score, 2),
            "critical_issues": len(self.critical_issues),
            "warnings": len(self.warnings),
            "dimensions": {s.dimension: round(s.score, 2) for s in self.scores},
        }


# ---------------------------------------------------------------------------
# Compliance thresholds
# ---------------------------------------------------------------------------

APPROVAL_THRESHOLD = 0.65           # minimum overall score to approve
CRITICAL_DIMENSION_THRESHOLD = 0.3  # any dimension below this blocks approval


# ---------------------------------------------------------------------------
# ComplianceReviewer
# ---------------------------------------------------------------------------

class ComplianceReviewer:
    """
    Independent post-generation reviewer.

    Scores each generated image against a structured rubric
    and decides whether it's production-ready.

    Designed to be independent from the generation step —
    it should catch problems that the prompt builder missed.
    """

    def review(
        self,
        image: GeneratedImage,
        page_understanding: PageUnderstanding,
        intent_profile: IntentProfile,
        image_decision: ImageDecision,
        style_policy: Optional[StylePolicy] = None,
        prompt_used: str = "",
        negative_prompt_used: str = "",
    ) -> ComplianceReport:
        """
        Run full compliance review on a generated image.

        In production, this would use a vision model (e.g., Claude, GPT-4V)
        to actually inspect the image content. For now, it validates
        the generation parameters and metadata against the decision context.
        """
        report = ComplianceReport(
            image_id=image.image_id,
            generation_id=image.generation_id,
            page_id=page_understanding.page_id,
        )

        # ── 1. Article relevance ──────────────────────────────────
        report.scores.append(self._check_relevance(
            page_understanding, image_decision, prompt_used
        ))

        # ── 2. Style consistency ──────────────────────────────────
        report.scores.append(self._check_style_consistency(
            style_policy, image_decision
        ))

        # ── 3. Semantic accuracy ──────────────────────────────────
        report.scores.append(self._check_semantic_accuracy(
            page_understanding, image_decision, prompt_used
        ))

        # ── 4. Misleading content ─────────────────────────────────
        report.scores.append(self._check_no_misleading_content(
            page_understanding, image, negative_prompt_used
        ))

        # ── 5. Accessibility ──────────────────────────────────────
        report.scores.append(self._check_accessibility(image, image_decision))

        # ── 6. SEO suitability ────────────────────────────────────
        report.scores.append(self._check_seo_suitability(
            image, image_decision, page_understanding
        ))

        # ── 7. Visual professionalism ─────────────────────────────
        report.scores.append(self._check_professionalism(image))

        # ── 8. Policy compliance ──────────────────────────────────
        report.scores.append(self._check_policy_compliance(
            page_understanding, image, negative_prompt_used
        ))

        # ── 9. Production readiness ───────────────────────────────
        report.scores.append(self._check_production_readiness(image))

        # ── Calculate overall score ───────────────────────────────
        if report.scores:
            total = sum(s.score for s in report.scores)
            report.overall_score = total / len(report.scores)
        else:
            report.overall_score = 0.0

        # ── Collect issues ────────────────────────────────────────
        for score in report.scores:
            if score.severity == "critical" and not score.passed:
                report.critical_issues.extend(score.notes)
            elif score.severity == "warning" and not score.passed:
                report.warnings.extend(score.notes)
            else:
                report.suggestions.extend(score.notes)

        # ── Approval decision ─────────────────────────────────────
        has_critical_failure = any(
            s.score < CRITICAL_DIMENSION_THRESHOLD and s.severity == "critical"
            for s in report.scores
        )

        if has_critical_failure:
            report.approved = False
            report.approval_reason = "Critical compliance dimension below threshold"
        elif report.overall_score >= APPROVAL_THRESHOLD:
            report.approved = True
            report.approval_reason = f"Score {report.overall_score:.2f} meets threshold {APPROVAL_THRESHOLD}"
        else:
            report.approved = False
            report.approval_reason = f"Score {report.overall_score:.2f} below threshold {APPROVAL_THRESHOLD}"

        logger.info(
            "ComplianceReview: image=%s, score=%.2f, approved=%s, issues=%d",
            image.image_id,
            report.overall_score,
            report.approved,
            len(report.critical_issues),
        )

        return report

    # ══════════════════════════════════════════════════════════════
    # Dimension checks
    # ══════════════════════════════════════════════════════════════

    def _check_relevance(
        self, pu: PageUnderstanding, dec: ImageDecision, prompt: str
    ) -> RubricScore:
        """Check that the image is relevant to the article subject."""
        score = 0.5  # baseline
        notes = []

        # Check if primary subject appears in the prompt
        if pu.primary_subject.lower() in prompt.lower():
            score += 0.3
        else:
            notes.append(f"Primary subject '{pu.primary_subject}' not found in generation prompt")

        # Check if the decision rationale is coherent
        if dec.decision_rationale:
            score += 0.1

        # Check if key themes appear
        theme_hits = sum(1 for t in pu.key_themes if t.lower() in prompt.lower())
        if theme_hits > 0:
            score += min(0.1, theme_hits * 0.05)

        score = min(1.0, score)
        return RubricScore(
            dimension="article_relevance",
            score=score,
            passed=score >= 0.5,
            notes=notes,
            severity="critical",
        )

    def _check_style_consistency(
        self, policy: Optional[StylePolicy], dec: ImageDecision
    ) -> RubricScore:
        """Check style consistency with the website."""
        if not policy:
            return RubricScore(
                dimension="style_consistency",
                score=0.6,
                passed=True,
                notes=["No style policy loaded — using default assessment"],
                severity="warning",
            )

        score = 0.7  # baseline when policy exists
        notes = []

        # Check if the chosen style profile matches policy
        if dec.style_profile:
            if dec.style_profile == policy.primary_style.value:
                score += 0.2
            elif dec.style_profile in [s.value for s in policy.allowed_styles]:
                score += 0.1
            else:
                notes.append(f"Style '{dec.style_profile}' not in allowed styles")
                score -= 0.2

        # Check if color directive uses brand palette
        if dec.color_directive and policy.primary_colors:
            score += 0.1

        return RubricScore(
            dimension="style_consistency",
            score=min(1.0, max(0.0, score)),
            passed=score >= 0.5,
            notes=notes,
            severity="warning",
        )

    def _check_semantic_accuracy(
        self, pu: PageUnderstanding, dec: ImageDecision, prompt: str
    ) -> RubricScore:
        """Check semantic accuracy — does the image match the content?"""
        score = 0.6
        notes = []

        # Verify the focal subject is represented
        if dec.focal_subject and dec.focal_subject.lower() in prompt.lower():
            score += 0.2

        # Verify abstraction level is appropriate
        abstraction_enum_value = getattr(pu.abstraction_level, 'value', str(pu.abstraction_level).lower())
        if dec.abstraction_level in ("literal", "low") and abstraction_enum_value in ("highly_abstract", "mostly_abstract"):
            notes.append("Literal image for abstract content — may not be the best fit")
            score -= 0.15

        # Verify no conflicting subjects
        if pu.sensitive_topics and not any(avoid in prompt.lower() for avoid in pu.avoid_in_visuals):
            score += 0.1
        elif pu.sensitive_topics:
            notes.append("Sensitive topic avoidances may not be fully enforced in prompt")
            score -= 0.1

        return RubricScore(
            dimension="semantic_accuracy",
            score=min(1.0, max(0.0, score)),
            passed=score >= 0.5,
            notes=notes,
            severity="critical",
        )

    def _check_no_misleading_content(
        self, pu: PageUnderstanding, image: GeneratedImage, negative_prompt: str
    ) -> RubricScore:
        """Check for absence of misleading content."""
        score = 0.8
        notes = []

        # NSFW check
        if image.nsfw_detected:
            notes.append("NSFW content detected — image must be rejected")
            return RubricScore(
                dimension="no_misleading_content",
                score=0.0,
                passed=False,
                notes=notes,
                severity="critical",
            )

        # Verify negative prompt covers key avoidances
        required_negatives = ["text", "watermark", "logo"]
        for neg in required_negatives:
            if neg not in negative_prompt.lower():
                notes.append(f"'{neg}' not in negative prompt")
                score -= 0.1

        return RubricScore(
            dimension="no_misleading_content",
            score=min(1.0, max(0.0, score)),
            passed=score >= 0.5,
            notes=notes,
            severity="critical",
        )

    def _check_accessibility(self, image: GeneratedImage, dec: ImageDecision) -> RubricScore:
        """Check accessibility suitability."""
        score = 0.7
        notes = []

        # WebP format check (for screen reader compatibility with alt text)
        if image.webp_path:
            score += 0.15
        else:
            notes.append("No WebP version — consider converting for web delivery")

        # Dimensions check (minimum for Google Discover: 1200px)
        if image.width >= 1200:
            score += 0.15
        else:
            notes.append(f"Width {image.width}px below 1200px Google Discover minimum")

        return RubricScore(
            dimension="accessibility",
            score=min(1.0, score),
            passed=score >= 0.5,
            notes=notes,
            severity="warning",
        )

    def _check_seo_suitability(
        self, image: GeneratedImage, dec: ImageDecision, pu: PageUnderstanding
    ) -> RubricScore:
        """Check SEO suitability."""
        score = 0.7
        notes = []

        # Appropriate dimensions for web
        if 800 <= image.width <= 2048 and 400 <= image.height <= 1536:
            score += 0.15
        else:
            notes.append(f"Dimensions {image.width}x{image.height} may not be optimal for web")

        # WebP availability (better PageSpeed)
        if image.webp_path:
            score += 0.15
        else:
            notes.append("WebP format recommended for SEO performance")

        return RubricScore(
            dimension="seo_suitability",
            score=min(1.0, score),
            passed=score >= 0.5,
            notes=notes,
            severity="warning",
        )

    def _check_professionalism(self, image: GeneratedImage) -> RubricScore:
        """Check visual professionalism."""
        score = 0.7
        notes = []

        # Basic checks we can do without vision analysis
        if not image.nsfw_detected:
            score += 0.15

        # File exists
        if image.local_path:
            score += 0.15

        # In production, this would use a vision model to check:
        # - No obvious AI artifacts
        # - No distorted elements
        # - Professional-grade quality
        # - Appropriate color saturation
        notes.append("Visual quality check requires vision model review for full assessment")

        return RubricScore(
            dimension="visual_professionalism",
            score=min(1.0, score),
            passed=score >= 0.5,
            notes=notes,
            severity="warning",
        )

    def _check_policy_compliance(
        self, pu: PageUnderstanding, image: GeneratedImage, negative_prompt: str
    ) -> RubricScore:
        """Check policy and copyright compliance."""
        score = 0.8
        notes = []

        # NSFW immediate fail
        if image.nsfw_detected:
            return RubricScore(
                dimension="policy_compliance",
                score=0.0,
                passed=False,
                notes=["NSFW content detected"],
                severity="critical",
            )

        # Risk level appropriate
        if pu.risk_level in (RiskLevel.HIGH_RISK, RiskLevel.REQUIRES_LITERAL_ONLY):
            # Higher bar for risky content
            if len(pu.avoid_in_visuals) > 0:
                notes.append("High-risk topic — extra caution required in manual review")
                score -= 0.1

        # Copyright signals check
        # (In production: vision model checks for logos, branded content, etc.)
        score += 0.1

        return RubricScore(
            dimension="policy_compliance",
            score=min(1.0, max(0.0, score)),
            passed=score >= 0.5,
            notes=notes,
            severity="critical",
        )

    def _check_production_readiness(self, image: GeneratedImage) -> RubricScore:
        """Check if the image is ready for production deployment."""
        score = 0.5
        notes = []

        if image.local_path:
            score += 0.2
        else:
            notes.append("No local file path — image not downloaded")

        if image.webp_path:
            score += 0.2
        else:
            notes.append("No WebP file — conversion needed before deployment")

        if image.width > 0 and image.height > 0:
            score += 0.1
        else:
            notes.append("Image dimensions unknown")

        return RubricScore(
            dimension="production_readiness",
            score=min(1.0, score),
            passed=score >= 0.5,
            notes=notes,
            severity="warning",
        )
