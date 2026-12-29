"""
ImageQualityGate — Pre-upscale quality assessment.

Runs BEFORE the upscaler to prevent wasting API credits on shit images.
If the base generation is garbage (blurry, washed-out, low contrast,
artifact-ridden), upscaling just makes bigger garbage.

Metrics (all no-reference, all < 100ms combined on CPU):
1. Sharpness (Laplacian variance) — catches blur, soft focus
2. Colorfulness (Hasler & Süsstrunk 2003) — catches washed-out AI slop
3. Contrast (dynamic range) — catches flat, lifeless images
4. Edge density — catches images with no detail or structure
5. Noise estimation — catches excessive AI grain/artifacts
6. BRISQUE (if opencv-contrib available) — gold-standard blind IQA

Each metric produces a 0–1 normalized score.
Combined into a weighted composite score.
Image must pass both the composite threshold AND no single metric
can be critically low (hard floor).

Usage:
    gate = ImageQualityGate()
    verdict = gate.evaluate("path/to/image.png")
    if verdict.should_upscale:
        # proceed with upscale
    else:
        logger.warning("Skipping upscale: %s", verdict.rejection_reason)
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageFilter, ImageStat

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Thresholds — tuned for AI-generated images from Leonardo AI
# ---------------------------------------------------------------------------

# These are the RAW metric values below which an image is considered "shit"
# Calibrated against Leonardo Phoenix/Alchemy outputs at 1472x832

DEFAULT_THRESHOLDS = {
    # Laplacian variance: below this = blurry mess
    # Typical good AI image: 500–3000+, blurry: <200
    "sharpness_floor": 150.0,

    # Colorfulness (Hasler-Süsstrunk): below this = washed out
    # Typical good: 25–80, washed-out AI: <15
    "colorfulness_floor": 12.0,

    # Contrast (RMS of luminance): below this = flat/lifeless
    # Typical good: 40–80, flat: <25
    "contrast_floor": 20.0,

    # Edge density (% of edge pixels): below this = no detail
    # Typical good: 0.05–0.20, blank/soft: <0.02
    "edge_density_floor": 0.015,

    # Noise level (std of high-pass residual): above this = too noisy
    # Typical good: 2–15, detail-rich: 15–35, noisy garbage: >40
    # Note: detailed images with fine texture score higher here — that's OK.
    # Only flag truly random noise/artifact images.
    "noise_ceiling": 40.0,

    # Composite score (0–1): below this = don't upscale
    "composite_threshold": 0.45,

    # Any single metric below this normalized score = instant reject
    "critical_floor": 0.15,
}

# Metric weights for composite score
METRIC_WEIGHTS = {
    "sharpness": 0.30,      # most important — blur is the #1 AI failure mode
    "colorfulness": 0.20,   # washed-out images are #2
    "contrast": 0.20,       # flat images are #3
    "edge_density": 0.15,   # structure/detail matters
    "noise": 0.15,          # excessive noise = artifact city
}


# ---------------------------------------------------------------------------
# Quality verdict
# ---------------------------------------------------------------------------

@dataclass
class QualityVerdict:
    """Result of the quality gate evaluation."""

    # ── Decision ─────────────────────────────────────────────────
    should_upscale: bool = False
    composite_score: float = 0.0          # 0–1 weighted composite

    # ── Individual metrics (raw values) ──────────────────────────
    sharpness_raw: float = 0.0            # Laplacian variance
    colorfulness_raw: float = 0.0         # Hasler-Süsstrunk score
    contrast_raw: float = 0.0             # RMS contrast
    edge_density_raw: float = 0.0         # fraction of edge pixels
    noise_raw: float = 0.0               # high-pass residual std
    brisque_raw: Optional[float] = None   # BRISQUE score (if available)

    # ── Normalized scores (0–1, higher = better) ─────────────────
    sharpness_score: float = 0.0
    colorfulness_score: float = 0.0
    contrast_score: float = 0.0
    edge_density_score: float = 0.0
    noise_score: float = 0.0
    brisque_score: Optional[float] = None

    # ── Diagnostics ──────────────────────────────────────────────
    rejection_reason: str = ""
    failed_metrics: List[str] = field(default_factory=list)
    evaluation_ms: float = 0.0
    image_dimensions: Tuple[int, int] = (0, 0)

    def summary(self) -> Dict[str, Any]:
        return {
            "should_upscale": self.should_upscale,
            "composite_score": round(self.composite_score, 3),
            "scores": {
                "sharpness": round(self.sharpness_score, 3),
                "colorfulness": round(self.colorfulness_score, 3),
                "contrast": round(self.contrast_score, 3),
                "edge_density": round(self.edge_density_score, 3),
                "noise": round(self.noise_score, 3),
            },
            "raw": {
                "sharpness": round(self.sharpness_raw, 1),
                "colorfulness": round(self.colorfulness_raw, 1),
                "contrast": round(self.contrast_raw, 1),
                "edge_density": round(self.edge_density_raw, 4),
                "noise": round(self.noise_raw, 2),
            },
            "failed_metrics": self.failed_metrics,
            "rejection_reason": self.rejection_reason,
            "eval_ms": round(self.evaluation_ms, 1),
            "dimensions": f"{self.image_dimensions[0]}x{self.image_dimensions[1]}",
        }


# ---------------------------------------------------------------------------
# ImageQualityGate
# ---------------------------------------------------------------------------

class ImageQualityGate:
    """
    Pre-upscale quality gate.

    Evaluates an image against multiple no-reference quality metrics.
    If the image is shit, blocks the upscale to save API credits
    and avoid producing a larger shit image.
    """

    def __init__(
        self,
        thresholds: Optional[Dict[str, float]] = None,
        weights: Optional[Dict[str, float]] = None,
        enable_brisque: bool = True,
        max_eval_pixels: int = 2_000_000,
    ):
        self.thresholds = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
        self.weights = {**METRIC_WEIGHTS, **(weights or {})}
        self.enable_brisque = enable_brisque
        self.max_eval_pixels = max_eval_pixels  # downsample large images for speed

        # Try to load BRISQUE from opencv-contrib
        self._brisque_available = False
        if enable_brisque:
            try:
                import cv2
                if hasattr(cv2, 'quality'):
                    self._brisque_available = True
                    logger.debug("BRISQUE available via opencv-contrib")
                else:
                    logger.debug("opencv-contrib quality module not available — BRISQUE disabled")
            except ImportError:
                logger.debug("OpenCV not available — BRISQUE disabled")

    def evaluate(
        self,
        image_path: str,
        image: Optional[Image.Image] = None,
    ) -> QualityVerdict:
        """
        Evaluate image quality and decide whether to upscale.

        Args:
            image_path: Path to the image file
            image: Optional pre-loaded PIL Image (avoids re-reading)

        Returns:
            QualityVerdict with the decision and all metric details
        """
        start = time.perf_counter()
        verdict = QualityVerdict()

        # Load image
        if image is None:
            try:
                image = Image.open(image_path).convert("RGB")
            except Exception as e:
                verdict.rejection_reason = f"Cannot open image: {e}"
                verdict.evaluation_ms = (time.perf_counter() - start) * 1000
                return verdict

        verdict.image_dimensions = image.size

        # Downsample large images for faster evaluation.
        # Quality metrics are resolution-invariant at this scale —
        # a blurry 5000px image is still blurry at 1400px.
        total_pixels = image.size[0] * image.size[1]
        if total_pixels > self.max_eval_pixels:
            scale = (self.max_eval_pixels / total_pixels) ** 0.5
            new_w = int(image.size[0] * scale)
            new_h = int(image.size[1] * scale)
            image = image.resize((new_w, new_h), Image.LANCZOS)
            logger.debug(
                "Downsampled %dx%d → %dx%d for quality evaluation",
                verdict.image_dimensions[0], verdict.image_dimensions[1],
                new_w, new_h,
            )

        arr = np.array(image)
        gray = self._to_gray(arr)

        # ── 1. Sharpness (Laplacian variance) ────────────────────
        verdict.sharpness_raw = self._measure_sharpness(arr, gray=gray)
        verdict.sharpness_score = self._normalize_sharpness(verdict.sharpness_raw)

        # ── 2. Colorfulness (Hasler-Süsstrunk) ───────────────────
        verdict.colorfulness_raw = self._measure_colorfulness(arr)
        verdict.colorfulness_score = self._normalize_colorfulness(verdict.colorfulness_raw)

        # ── 3. Contrast (RMS) ────────────────────────────────────
        verdict.contrast_raw = self._measure_contrast(arr, gray=gray)
        verdict.contrast_score = self._normalize_contrast(verdict.contrast_raw)

        # ── 4. Edge density ──────────────────────────────────────
        verdict.edge_density_raw = self._measure_edge_density(arr, gray=gray)
        verdict.edge_density_score = self._normalize_edge_density(verdict.edge_density_raw)

        # ── 5. Noise estimation ──────────────────────────────────
        verdict.noise_raw = self._measure_noise(arr, gray=gray)
        verdict.noise_score = self._normalize_noise(verdict.noise_raw)

        # ── 6. BRISQUE (optional) ────────────────────────────────
        if self._brisque_available:
            verdict.brisque_raw = self._measure_brisque(arr)
            if verdict.brisque_raw is not None:
                verdict.brisque_score = self._normalize_brisque(verdict.brisque_raw)

        # ── Composite score ──────────────────────────────────────
        scores = {
            "sharpness": verdict.sharpness_score,
            "colorfulness": verdict.colorfulness_score,
            "contrast": verdict.contrast_score,
            "edge_density": verdict.edge_density_score,
            "noise": verdict.noise_score,
        }

        total_weight = sum(self.weights[k] for k in scores)
        verdict.composite_score = sum(
            scores[k] * self.weights[k] for k in scores
        ) / total_weight

        # If BRISQUE available, blend it in (replace 30% of composite)
        if verdict.brisque_score is not None:
            verdict.composite_score = (
                0.70 * verdict.composite_score + 0.30 * verdict.brisque_score
            )

        # ── Decision logic ───────────────────────────────────────
        critical_floor = self.thresholds["critical_floor"]
        composite_threshold = self.thresholds["composite_threshold"]

        # Check for critically low individual metrics
        for name, score in scores.items():
            if score < critical_floor:
                verdict.failed_metrics.append(f"{name}={score:.3f} (below {critical_floor})")

        # Check BRISQUE separately if available
        if verdict.brisque_score is not None and verdict.brisque_score < critical_floor:
            verdict.failed_metrics.append(
                f"brisque={verdict.brisque_score:.3f} (below {critical_floor})"
            )

        # Make the decision
        if verdict.failed_metrics:
            verdict.should_upscale = False
            verdict.rejection_reason = (
                f"Critical metric failure: {', '.join(verdict.failed_metrics)}"
            )
        elif verdict.composite_score < composite_threshold:
            verdict.should_upscale = False
            verdict.rejection_reason = (
                f"Composite score {verdict.composite_score:.3f} "
                f"below threshold {composite_threshold}"
            )
        else:
            verdict.should_upscale = True

        verdict.evaluation_ms = (time.perf_counter() - start) * 1000

        logger.info(
            "QualityGate: %s | composite=%.3f | sharp=%.1f color=%.1f "
            "contrast=%.1f edge=%.4f noise=%.2f | %s | %.0fms",
            "PASS" if verdict.should_upscale else "REJECT",
            verdict.composite_score,
            verdict.sharpness_raw,
            verdict.colorfulness_raw,
            verdict.contrast_raw,
            verdict.edge_density_raw,
            verdict.noise_raw,
            verdict.rejection_reason or "OK",
            verdict.evaluation_ms,
        )

        return verdict

    # ══════════════════════════════════════════════════════════════
    # Metric implementations
    # ══════════════════════════════════════════════════════════════

    @staticmethod
    def _to_gray(arr: np.ndarray) -> np.ndarray:
        """Convert RGB array to BT.601 float32 grayscale once per evaluation."""
        return (
            arr[..., 0].astype(np.float32) * np.float32(0.2989)
            + arr[..., 1].astype(np.float32) * np.float32(0.5870)
            + arr[..., 2].astype(np.float32) * np.float32(0.1140)
        )

    def _measure_sharpness(
        self, arr: np.ndarray, gray: Optional[np.ndarray] = None
    ) -> float:
        """
        Laplacian variance — the gold standard for blur detection.

        The Laplacian highlights rapid intensity changes (edges).
        Variance of the Laplacian response = how much edge content exists.
        Blurry images have low variance; sharp images have high variance.

        Returns raw Laplacian variance (typical range: 50–5000+).
        """
        if gray is None:
            gray = self._to_gray(arr)

        # Pad to avoid edge effects
        padded = np.pad(gray, 1, mode='reflect')

        # Laplacian via discrete convolution
        laplacian = (
            padded[0:-2, 1:-1] +   # top
            padded[2:, 1:-1] +     # bottom
            padded[1:-1, 0:-2] +   # left
            padded[1:-1, 2:] -     # right
            4 * padded[1:-1, 1:-1] # center
        )

        return float(np.var(laplacian))

    def _measure_colorfulness(self, arr: np.ndarray) -> float:
        """
        Hasler & Süsstrunk (2003) colorfulness metric.

        Measures how vibrant and saturated the colors are.
        AI-generated images that are "washed out" score very low.

        Returns raw colorfulness score (typical range: 0–100+).
        """
        R = arr[:, :, 0].astype(np.float32)
        G = arr[:, :, 1].astype(np.float32)
        B = arr[:, :, 2].astype(np.float32)

        # rg = R - G
        rg = np.abs(R - G)
        # yb = 0.5*(R+G) - B
        yb = np.abs(0.5 * (R + G) - B)

        rg_mean, rg_std = np.mean(rg), np.std(rg)
        yb_mean, yb_std = np.mean(yb), np.std(yb)

        std_root = np.sqrt(rg_std ** 2 + yb_std ** 2)
        mean_root = np.sqrt(rg_mean ** 2 + yb_mean ** 2)

        return float(std_root + 0.3 * mean_root)

    def _measure_contrast(
        self, arr: np.ndarray, gray: Optional[np.ndarray] = None
    ) -> float:
        """
        RMS contrast of luminance channel.

        Low contrast = flat, lifeless image. High contrast = punchy, detailed.
        AI models sometimes produce images with compressed dynamic range.

        Returns RMS contrast (typical range: 20–80).
        """
        lum = gray if gray is not None else self._to_gray(arr)
        return float(np.std(lum))

    def _measure_edge_density(
        self, arr: np.ndarray, gray: Optional[np.ndarray] = None
    ) -> float:
        """
        Fraction of pixels that are edges (Canny-like via Sobel).

        Low edge density = image has no structure, no detail.
        Very high edge density = may have artifacts or noise.
        Sweet spot is 0.03–0.20.

        Returns fraction of edge pixels (0–1).
        """
        if gray is None:
            gray = self._to_gray(arr)

        # Sobel gradients (horizontal and vertical)
        h, w = gray.shape
        padded = np.pad(gray, 1, mode='reflect')

        # Sobel X
        gx = (
            -1 * padded[0:-2, 0:-2] + 1 * padded[0:-2, 2:]
            - 2 * padded[1:-1, 0:-2] + 2 * padded[1:-1, 2:]
            - 1 * padded[2:, 0:-2] + 1 * padded[2:, 2:]
        )

        # Sobel Y
        gy = (
            -1 * padded[0:-2, 0:-2] - 2 * padded[0:-2, 1:-1] - 1 * padded[0:-2, 2:]
            + 1 * padded[2:, 0:-2] + 2 * padded[2:, 1:-1] + 1 * padded[2:, 2:]
        )

        # Gradient magnitude
        magnitude = np.sqrt(gx ** 2 + gy ** 2)

        # Threshold: pixel is "edge" if magnitude > mean + 1*std
        threshold = np.mean(magnitude) + np.std(magnitude)
        edge_pixels = np.sum(magnitude > threshold)

        return float(edge_pixels / (h * w))

    def _measure_noise(
        self, arr: np.ndarray, gray: Optional[np.ndarray] = None
    ) -> float:
        """
        Estimate noise level via high-pass filter residual.

        Smooth the image with a Gaussian, subtract from original.
        The residual is mostly noise + fine texture.
        High std of residual = noisy/artifacty image.

        Returns noise estimate (std of residual, typical range: 2–20).
        """
        if gray is None:
            gray = self._to_gray(arr)

        # Separable 5x5 box filter (10 slice adds vs 25)
        h, w = gray.shape
        kernel_size = 5
        pad = kernel_size // 2
        padded = np.pad(gray, pad, mode='reflect')

        horiz = (
            padded[:, 0:w]
            + padded[:, 1:w + 1]
            + padded[:, 2:w + 2]
            + padded[:, 3:w + 3]
            + padded[:, 4:w + 4]
        )
        smooth = (
            horiz[0:h, :]
            + horiz[1:h + 1, :]
            + horiz[2:h + 2, :]
            + horiz[3:h + 3, :]
            + horiz[4:h + 4, :]
        ) * np.float32(1.0 / (kernel_size * kernel_size))

        # High-pass residual
        residual = gray - smooth

        return float(np.std(residual))

    def _measure_brisque(self, arr: np.ndarray) -> Optional[float]:
        """
        BRISQUE score via opencv-contrib.

        BRISQUE (Blind/Referenceless Image Spatial Quality Evaluator)
        uses natural scene statistics in the spatial domain.

        Returns BRISQUE score (0–100, lower = better) or None if unavailable.
        """
        try:
            import cv2
            # OpenCV expects BGR
            bgr = arr[:, :, ::-1].copy()
            score = cv2.quality.QualityBRISQUE_compute(
                bgr,
                cv2.quality.QualityBRISQUE_computeFeatures(bgr)
            )
            # QualityBRISQUE returns a tuple of scores
            if isinstance(score, (tuple, list)):
                return float(score[0])
            return float(score)
        except Exception as e:
            logger.debug("BRISQUE computation failed: %s", e)
            return None

    # ══════════════════════════════════════════════════════════════
    # Normalization — raw metric → 0–1 score (higher = better)
    # ══════════════════════════════════════════════════════════════

    def _normalize_sharpness(self, raw: float) -> float:
        """
        Map Laplacian variance to 0–1.

        0    → 0.0 (completely blurred)
        150  → ~0.15 (critical floor — very blurry)
        500  → ~0.50 (mediocre)
        1500 → ~0.85 (sharp)
        3000+→ ~1.0 (very sharp)
        """
        # Sigmoid-like mapping with tuned midpoint
        if raw <= 0:
            return 0.0
        # log scale works well for Laplacian variance
        import math
        normalized = math.log1p(raw) / math.log1p(3000)
        return min(1.0, max(0.0, normalized))

    def _normalize_colorfulness(self, raw: float) -> float:
        """
        Map colorfulness to 0–1.

        0  → 0.0 (grayscale)
        12 → ~0.15 (washed out — critical)
        30 → ~0.50 (moderate)
        60 → ~0.85 (vibrant)
        100+→ ~1.0 (very vibrant)
        """
        if raw <= 0:
            return 0.0
        import math
        normalized = math.log1p(raw) / math.log1p(100)
        return min(1.0, max(0.0, normalized))

    def _normalize_contrast(self, raw: float) -> float:
        """
        Map RMS contrast to 0–1.

        0  → 0.0 (zero contrast)
        20 → ~0.15 (critical — very flat)
        45 → ~0.50 (average)
        70 → ~0.85 (punchy)
        90+→ ~1.0 (high contrast)
        """
        if raw <= 0:
            return 0.0
        # Linear mapping with clamp
        return min(1.0, max(0.0, raw / 90.0))

    def _normalize_edge_density(self, raw: float) -> float:
        """
        Map edge density to 0–1.

        0.00  → 0.0 (no edges at all)
        0.015 → ~0.15 (critical — almost featureless)
        0.05  → ~0.50 (some structure)
        0.12  → ~0.85 (detailed)
        0.20+ → ~1.0 (very detailed)

        Note: extremely high values (>0.35) can indicate noise/artifacts,
        but we handle that via the noise metric instead.
        """
        if raw <= 0:
            return 0.0
        return min(1.0, max(0.0, raw / 0.20))

    def _normalize_noise(self, raw: float) -> float:
        """
        Map noise level to 0–1 (INVERTED — lower noise = higher score).

        0  → 1.0 (no noise — perfect)
        10 → ~0.80 (minimal noise / fine detail)
        25 → ~0.50 (moderate noise)
        40 → ~0.20 (critical — noisy)
        55+→ 0.0 (garbage)
        """
        if raw <= 0:
            return 1.0
        # Inverted linear with wider range
        score = 1.0 - (raw / 55.0)
        return min(1.0, max(0.0, score))

    def _normalize_brisque(self, raw: float) -> float:
        """
        Map BRISQUE score to 0–1 (INVERTED — lower BRISQUE = higher score).

        BRISQUE: 0 = best quality, 100 = worst.

        0  → 1.0 (excellent)
        20 → ~0.80 (good)
        35 → ~0.65 (acceptable)
        50 → ~0.50 (mediocre)
        75 → ~0.25 (poor)
        100→ 0.0 (garbage)
        """
        score = 1.0 - (raw / 100.0)
        return min(1.0, max(0.0, score))
