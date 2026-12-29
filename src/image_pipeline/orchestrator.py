"""
ImageOrchestrator — Main pipeline coordinator.

Ties all modules together into a single pipeline:
1. PageAnalyzer → deep page understanding
2. IntentClassifier → search/user/editorial intent
3. StyleMemory → brand consistency constraints
4. ImageDecisioner → strategic image type decision
5. PromptBuilder → dynamic Leonardo AI prompt
6. LeonardoClient → generation + download + WebP
7. ComplianceReviewer → post-generation validation
8. MetadataGenerator → alt text, filenames, rationale

Single entry point: orchestrator.process(content, title, url, ...)
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .page_analyzer import PageAnalyzer, PageUnderstanding
from .intent_classifier import IntentClassifier, IntentProfile
from .style_memory import StyleMemory, StylePolicy
from .image_decisioner import ImageDecisioner, ImageDecision
from .prompt_builder import PromptBuilder, LeonardoPrompt
from .leonardo_client import LeonardoClient, GenerationResult, GeneratedImage
from .compliance_reviewer import ComplianceReviewer, ComplianceReport
from .metadata_generator import MetadataGenerator, ImageMetadata
from .quality_gate import ImageQualityGate, QualityVerdict

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Pipeline result
# ---------------------------------------------------------------------------

@dataclass
class ImagePipelineResult:
    """Complete result of the image pipeline for a single page."""

    # ── Status ────────────────────────────────────────────────────
    success: bool = False
    error: Optional[str] = None
    duration_seconds: float = 0.0

    # ── Understanding outputs ─────────────────────────────────────
    page_understanding: Optional[PageUnderstanding] = None
    intent_profile: Optional[IntentProfile] = None

    # ── Decision outputs ──────────────────────────────────────────
    image_decision: Optional[ImageDecision] = None
    leonardo_prompt: Optional[LeonardoPrompt] = None

    # ── Generation outputs ────────────────────────────────────────
    generation_result: Optional[GenerationResult] = None
    selected_image: Optional[GeneratedImage] = None

    # ── Quality gate (pre-upscale) ───────────────────────────────
    quality_verdict: Optional[QualityVerdict] = None
    upscale_skipped: bool = False
    upscale_skip_reason: str = ""

    # ── Repair outputs (Phase 2) ─────────────────────────────────
    repair_attempted: bool = False
    repair_succeeded: bool = False
    repair_image: Optional[GeneratedImage] = None

    # ── Video outputs (Phase 4) ──────────────────────────────────
    video_result: Optional[Dict[str, Any]] = None
    video_skipped: bool = False
    video_skip_reason: str = ""

    # ── Validation outputs ────────────────────────────────────────
    compliance_report: Optional[ComplianceReport] = None
    metadata: Optional[ImageMetadata] = None

    # ── Final deliverable ─────────────────────────────────────────
    final_webp_path: Optional[str] = None
    final_filename: str = ""
    final_alt_text: str = ""

    def summary(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "duration": f"{self.duration_seconds:.1f}s",
            "image_type": self.image_decision.image_type.value if self.image_decision else None,
            "model": self.leonardo_prompt.model_name if self.leonardo_prompt else None,
            "quality_gate": self.quality_verdict.summary() if self.quality_verdict else None,
            "upscale_skipped": self.upscale_skipped,
            "upscale_skip_reason": self.upscale_skip_reason,
            "repair_attempted": self.repair_attempted,
            "repair_succeeded": self.repair_succeeded,
            "video": self.video_result.get("motion_id") if self.video_result else None,
            "video_skipped": self.video_skipped,
            "video_skip_reason": self.video_skip_reason,
            "compliance_score": self.compliance_report.overall_score if self.compliance_report else None,
            "approved": self.compliance_report.approved if self.compliance_report else None,
            "webp_path": self.final_webp_path,
            "filename": self.final_filename,
            "alt_text": self.final_alt_text,
            "error": self.error,
        }


# ---------------------------------------------------------------------------
# ImageOrchestrator
# ---------------------------------------------------------------------------

class ImageOrchestrator:
    """
    Main image pipeline coordinator.

    Runs the full pipeline from raw page content to a validated,
    production-ready WebP image with metadata.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        output_dir: str = "generated_images",
        site_url: str = "https://redbuilt.co.uk",
        style_policy: Optional[StylePolicy] = None,
        entity_extractor=None,
        auto_generate: bool = True,
        max_retries: int = 2,
        enable_upscale: bool = False,
        upscale_style: str = "REALISTIC",     # Validated: REALISTIC or ARTISTIC (GENERAL deprecated)
        upscale_similarity: int = 8,           # Validated: 7-8 locks to original geometry
        upscale_creativity: int = 3,           # Validated: 2-3 ONLY. >5 re-breaks fixed anatomy
        # ── Phase 2: Repair config ───────────────────────────────
        enable_repair: bool = False,           # Enable Phoenix anatomy repair on quality gate fail
        character_ref_image_id: Optional[str] = None,  # Raw training photo ID for identity lock
        repair_prompt: str = "flawless anatomical hands, correct finger count, straight weapon geometry",
        repair_strength: float = 0.42,         # Validated: 0.40-0.45
        # ── Phase 4: Video config ────────────────────────────────
        enable_video: bool = False,            # Enable Motion 3.0 video after upscale
        video_motion_strength: int = 3,        # Validated: 3-4 ONLY. >5 geometry collapse
        video_motion_prompt: str = "",         # Physics-only. No character description.
    ):
        # Initialize all modules
        self.page_analyzer = PageAnalyzer(entity_extractor=entity_extractor)
        self.intent_classifier = IntentClassifier()
        self.style_memory = StyleMemory(storage_dir=f"{output_dir}/style_policies")
        self.image_decisioner = ImageDecisioner()
        self.prompt_builder = PromptBuilder()
        self.leonardo_client = LeonardoClient(api_key=api_key, output_dir=output_dir)
        self.quality_gate = ImageQualityGate()
        self.compliance_reviewer = ComplianceReviewer()
        self.metadata_generator = MetadataGenerator(site_name="Red.Builders")

        self.site_url = site_url
        self.auto_generate = auto_generate
        self.max_retries = max_retries
        self.enable_upscale = enable_upscale
        self.upscale_style = upscale_style
        self.upscale_similarity = upscale_similarity
        self.upscale_creativity = upscale_creativity
        self.enable_repair = enable_repair
        self.character_ref_image_id = character_ref_image_id
        self.repair_prompt = repair_prompt
        self.repair_strength = repair_strength
        self.enable_video = enable_video
        self.video_motion_strength = video_motion_strength
        self.video_motion_prompt = video_motion_prompt

        # Load or build style policy
        if style_policy:
            self._style_policy = style_policy
        else:
            loaded = self.style_memory.load_policy(site_url)
            if loaded:
                self._style_policy = loaded
            else:
                self._style_policy = self.style_memory.build_default_construction_policy(site_url)
                self.style_memory.save_policy(self._style_policy)

    def process(
        self,
        content: str,
        title: str = "",
        url: str = "",
        meta_description: str = "",
        headings: Optional[List[str]] = None,
        existing_images: Optional[List[Dict[str, str]]] = None,
        site_section: str = "",
        force_generate: bool = False,
        style_reference_image_id: Optional[str] = None,
        video_motion_prompt: Optional[str] = None,
    ) -> ImagePipelineResult:
        """
        Run the full image pipeline for a page.

        Args:
            content: Full page content text
            title: Page title
            url: Page URL
            meta_description: Meta description
            headings: List of heading texts (H1, H2, etc.)
            existing_images: Already-present images on the page
            site_section: Which section of the site (for style overrides)
            force_generate: Force image generation even if not recommended
            style_reference_image_id: Leonardo AI image ID for style consistency

        Returns:
            ImagePipelineResult with all outputs
        """
        result = ImagePipelineResult()
        start_time = time.time()

        # Per-call overrides
        if video_motion_prompt is not None:
            saved_video_prompt = self.video_motion_prompt
            self.video_motion_prompt = video_motion_prompt

        try:
            # ── Phase 1: Page analysis ────────────────────────────
            logger.info("Phase 1: Analyzing page '%s'", title[:60])
            result.page_understanding = self.page_analyzer.analyze(
                content=content,
                title=title,
                url=url,
                meta_description=meta_description,
                headings=headings,
                existing_images=existing_images,
                site_section=site_section,
            )

            # ── Phase 2: Intent classification ────────────────────
            logger.info("Phase 2: Classifying intent")
            result.intent_profile = self.intent_classifier.classify(
                title=title,
                content=content,
                url=url,
                headings=headings,
                meta_description=meta_description,
                page_understanding=result.page_understanding,
            )

            # ── Phase 3: Image decision ───────────────────────────
            logger.info("Phase 3: Making image decision")
            result.image_decision = self.image_decisioner.decide(
                page_understanding=result.page_understanding,
                intent_profile=result.intent_profile,
                style_policy=self._style_policy,
                force_generate=force_generate,
            )

            if not result.image_decision.should_generate:
                logger.info("Decision: skip image generation")
                result.success = True
                result.duration_seconds = time.time() - start_time
                return result

            # ── Phase 4: Prompt building ──────────────────────────
            logger.info("Phase 4: Building Leonardo AI prompt")
            result.leonardo_prompt = self.prompt_builder.build(
                page_understanding=result.page_understanding,
                intent_profile=result.intent_profile,
                image_decision=result.image_decision,
                style_policy=self._style_policy,
                style_reference_image_id=style_reference_image_id,
            )

            # ── Phase 5: Generation ───────────────────────────────
            if self.auto_generate:
                logger.info("Phase 5: Generating images via Leonardo AI")
                result.generation_result = self._generate_with_retry(result.leonardo_prompt)

                if not result.generation_result.success:
                    result.error = f"Generation failed: {result.generation_result.error}"
                    result.duration_seconds = time.time() - start_time
                    return result

                # Select best image (first one for now; future: vision-model ranking)
                if result.generation_result.images:
                    result.selected_image = result.generation_result.images[0]
                else:
                    result.error = "Generation completed but no images returned"
                    result.duration_seconds = time.time() - start_time
                    return result

                # ══════════════════════════════════════════════════════════
                # MASTER PRODUCTION PIPELINE — Quality Gate + Repair Loop
                # ══════════════════════════════════════════════════════════
                #
                # Flow:
                #   Generate → Quality Gate → PASS → Upscale → Video
                #                           → FAIL → Phoenix Repair (if enabled)
                #                                  → Quality Gate repaired
                #                                  → PASS → Upscale → Video
                #                                  → FAIL → Skip upscale/video
                #
                if self.enable_upscale and result.selected_image:
                    best_candidate = self._find_best_quality_image(
                        result.generation_result.images
                    )

                    # ── Repair loop: if base gen fails, try Phoenix ──
                    if best_candidate is None and self.enable_repair:
                        result.repair_attempted = True
                        logger.info(
                            "All %d base images failed quality gate — "
                            "attempting Phase 2 Phoenix repair",
                            len(result.generation_result.images),
                        )

                        # Use first image as repair source (highest score)
                        repair_source = result.generation_result.images[0]

                        repair_candidates = self.leonardo_client.repair_candidates(
                            base_image_id=repair_source.image_id,
                            repair_prompt=self.repair_prompt,
                            character_ref_image_id=self.character_ref_image_id,
                            img2img_strength=self.repair_strength,
                        )

                        if repair_candidates:
                            best_candidate = self._find_best_quality_image(
                                repair_candidates
                            )
                            if best_candidate is not None:
                                result.repair_succeeded = True
                                result.repair_image = best_candidate[0]
                                logger.info(
                                    "Phoenix repair PASSED quality gate (%.3f)",
                                    best_candidate[1].composite_score,
                                )
                            else:
                                logger.warning(
                                    "Phoenix repair produced %d images — "
                                    "all failed quality gate",
                                    len(repair_candidates),
                                )
                        else:
                            logger.warning("Phoenix repair returned no candidates")

                    # ── Upscale the winning image (base or repaired) ──
                    if best_candidate is not None:
                        best_image, verdict = best_candidate
                        result.selected_image = best_image
                        result.quality_verdict = verdict

                        logger.info(
                            "Quality gate PASSED %s (%.3f) — upscaling",
                            best_image.image_id,
                            verdict.composite_score,
                        )
                        upscaled = self.leonardo_client.upscale(
                            generated_image_id=best_image.image_id,
                            style=self.upscale_style,
                            upscale_multiplier=2.0,
                            creativity_strength=self.upscale_creativity,
                            similarity=self.upscale_similarity,
                        )
                        if upscaled:
                            logger.info(
                                "Upscaled to %dx%d (%s)",
                                upscaled.width, upscaled.height,
                                upscaled.webp_path or upscaled.local_path,
                            )
                            result.selected_image = upscaled
                            result.generation_result.images.append(upscaled)

                            # ── Phase 4: Video generation (if enabled) ──
                            if self.enable_video:
                                result = self._generate_video_phase(
                                    result, upscaled.image_id
                                )
                        else:
                            logger.warning("Upscale failed — using base image")
                            # Video from base image if upscale fails
                            if self.enable_video:
                                result = self._generate_video_phase(
                                    result, best_image.image_id
                                )
                    else:
                        # Every image failed — base AND repair (if attempted)
                        result.quality_verdict = getattr(
                            self, '_last_quality_verdict', None
                        )
                        result.upscale_skipped = True
                        reason = (
                            result.quality_verdict.rejection_reason
                            if result.quality_verdict else "unknown"
                        )
                        attempted_repair = (
                            " (repair also failed)"
                            if result.repair_attempted else ""
                        )
                        result.upscale_skip_reason = (
                            f"All images failed quality gate{attempted_repair} "
                            f"— {reason}"
                        )
                        result.video_skipped = True
                        result.video_skip_reason = (
                            "Skipped — no quality-approved image to animate"
                        )
                        logger.warning(
                            "Quality gate REJECTED all images%s — "
                            "skipping upscale and video: %s",
                            attempted_repair, reason,
                        )

                # ── Phase 6: Compliance review ────────────────────
                logger.info("Phase 6: Running compliance review")
                result.compliance_report = self.compliance_reviewer.review(
                    image=result.selected_image,
                    page_understanding=result.page_understanding,
                    intent_profile=result.intent_profile,
                    image_decision=result.image_decision,
                    style_policy=self._style_policy,
                    prompt_used=result.leonardo_prompt.prompt,
                    negative_prompt_used=result.leonardo_prompt.negative_prompt,
                )

                if not result.compliance_report.approved:
                    logger.warning(
                        "Compliance review failed: %s",
                        result.compliance_report.approval_reason,
                    )
                    # Try second image if available
                    if len(result.generation_result.images) > 1:
                        result.selected_image = result.generation_result.images[1]
                        result.compliance_report = self.compliance_reviewer.review(
                            image=result.selected_image,
                            page_understanding=result.page_understanding,
                            intent_profile=result.intent_profile,
                            image_decision=result.image_decision,
                            style_policy=self._style_policy,
                            prompt_used=result.leonardo_prompt.prompt,
                            negative_prompt_used=result.leonardo_prompt.negative_prompt,
                        )
            else:
                logger.info("Phase 5: Skipped (auto_generate=False). Prompt ready.")

            # ── Phase 7: Metadata generation ──────────────────────
            logger.info("Phase 7: Generating metadata")
            result.metadata = self.metadata_generator.generate(
                page_understanding=result.page_understanding,
                intent_profile=result.intent_profile,
                image_decision=result.image_decision,
                compliance_report=result.compliance_report,
                image_width=result.selected_image.width if result.selected_image else result.image_decision.width,
                image_height=result.selected_image.height if result.selected_image else result.image_decision.height,
            )

            # ── Set final deliverables ────────────────────────────
            if result.selected_image and result.selected_image.webp_path:
                result.final_webp_path = result.selected_image.webp_path
            result.final_filename = result.metadata.seo_filename
            result.final_alt_text = result.metadata.alt_text
            result.success = True

        except Exception as e:
            logger.exception("Pipeline error: %s", e)
            result.error = str(e)
        finally:
            # Restore per-call overrides
            if video_motion_prompt is not None:
                self.video_motion_prompt = saved_video_prompt

        result.duration_seconds = time.time() - start_time

        logger.info(
            "Pipeline complete: success=%s, duration=%.1fs, file=%s",
            result.success,
            result.duration_seconds,
            result.final_filename,
        )

        return result

    def process_batch(
        self,
        pages: List[Dict[str, Any]],
        **kwargs,
    ) -> List[ImagePipelineResult]:
        """
        Process multiple pages.
        Each page dict should have: content, title, url, meta_description, headings.
        """
        results = []
        for i, page in enumerate(pages):
            logger.info("Processing page %d/%d: %s", i + 1, len(pages), page.get("title", "")[:60])
            result = self.process(
                content=page.get("content", ""),
                title=page.get("title", ""),
                url=page.get("url", ""),
                meta_description=page.get("meta_description", ""),
                headings=page.get("headings"),
                **kwargs,
            )
            results.append(result)
        return results

    def dry_run(
        self,
        content: str,
        title: str = "",
        url: str = "",
        **kwargs,
    ) -> ImagePipelineResult:
        """
        Run the pipeline without actually generating images.
        Returns the analysis, decision, and prompt — but no Leonardo API call.
        """
        saved = self.auto_generate
        self.auto_generate = False
        try:
            result = self.process(content=content, title=title, url=url, **kwargs)
        finally:
            self.auto_generate = saved
        return result

    def _find_best_quality_image(
        self, images: List[GeneratedImage]
    ) -> Optional[tuple]:
        """
        Evaluate all generated images and return the best one that passes
        the quality gate. Tries images in order; returns first that passes.
        If none pass, stores the best-scoring verdict and returns None.

        Returns:
            (GeneratedImage, QualityVerdict) if any image passes, else None.
        """
        best_verdict = None
        best_score = -1.0

        for i, img in enumerate(images):
            image_path = img.webp_path or img.local_path
            if not image_path:
                logger.debug("Image %d has no local path — skipping", i)
                continue

            verdict = self.quality_gate.evaluate(image_path)

            # Track best overall (even if it fails) for diagnostics
            if verdict.composite_score > best_score:
                best_score = verdict.composite_score
                best_verdict = verdict

            if verdict.should_upscale:
                if i > 0:
                    logger.info(
                        "Image 1 failed quality gate — image %d passed (%.3f)",
                        i + 1, verdict.composite_score,
                    )
                return (img, verdict)
            else:
                logger.info(
                    "Image %d/%d failed quality gate (%.3f): %s",
                    i + 1, len(images), verdict.composite_score,
                    verdict.rejection_reason,
                )

        # None passed — store the best verdict for diagnostics
        # (self is not available here for result, caller handles it)
        if best_verdict:
            # Stash on self temporarily so caller can read it
            self._last_quality_verdict = best_verdict
        return None

    def _generate_video_phase(
        self,
        result: ImagePipelineResult,
        image_id: str,
    ) -> ImagePipelineResult:
        """
        Phase 4: Generate Motion 3.0 video from upscaled still.

        VALIDATED RULES:
        - Motion strength 3-4 only (>5 = geometry collapse)
        - Physics-only prompt (no character description)
        - Input should be the upscaled image, not the base
        """
        logger.info(
            "Phase 4: Generating video (motion=%d, prompt=%d chars)",
            self.video_motion_strength,
            len(self.video_motion_prompt),
        )

        try:
            video_result = self.leonardo_client.generate_video(
                image_id=image_id,
                motion_prompt=self.video_motion_prompt,
                motion_strength=self.video_motion_strength,
            )
            if video_result:
                result.video_result = video_result
                logger.info(
                    "Video generated: %s (%s)",
                    video_result.get("motion_id"),
                    video_result.get("local_path"),
                )
            else:
                result.video_skipped = True
                result.video_skip_reason = "Video generation failed"
                logger.warning("Video generation returned None")
        except Exception as e:
            result.video_skipped = True
            result.video_skip_reason = f"Video error: {e}"
            logger.error("Video generation error: %s", e)

        return result

    def _generate_with_retry(self, prompt: LeonardoPrompt) -> GenerationResult:
        """Generate with retry logic."""
        for attempt in range(self.max_retries + 1):
            result = self.leonardo_client.generate(prompt)
            if result.success:
                return result
            if attempt < self.max_retries:
                logger.warning("Generation attempt %d failed, retrying...", attempt + 1)
        return result

    def save_pipeline_log(self, result: ImagePipelineResult, output_dir: str = "pipeline_logs") -> str:
        """Save a complete pipeline log for audit/review."""
        log_dir = Path(output_dir)
        log_dir.mkdir(parents=True, exist_ok=True)

        log = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "result_summary": result.summary(),
            "page_understanding": result.page_understanding.summary() if result.page_understanding else None,
            "intent_profile": result.intent_profile.summary() if result.intent_profile else None,
            "image_decision": result.image_decision.summary() if result.image_decision else None,
            "prompt": {
                "positive": result.leonardo_prompt.prompt if result.leonardo_prompt else None,
                "negative": result.leonardo_prompt.negative_prompt if result.leonardo_prompt else None,
                "model": result.leonardo_prompt.model_name if result.leonardo_prompt else None,
                "layers": result.leonardo_prompt.prompt_layers if result.leonardo_prompt else None,
            },
            "compliance": result.compliance_report.summary() if result.compliance_report else None,
            "metadata": result.metadata.to_dict() if result.metadata else None,
        }

        page_id = result.page_understanding.page_id if result.page_understanding else "unknown"
        log_path = log_dir / f"pipeline_{page_id}_{int(time.time())}.json"
        log_path.write_text(json.dumps(log, indent=2, default=str), encoding="utf-8")

        return str(log_path)
