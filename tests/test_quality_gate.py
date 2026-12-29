"""
Tests for ImageQualityGate — pre-upscale quality assessment.

Creates synthetic images with known properties to verify each metric
correctly identifies good vs. shit images.
"""

import os
import tempfile
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

# Adjust path for imports
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.image_pipeline.quality_gate import (
    ImageQualityGate,
    QualityVerdict,
    DEFAULT_THRESHOLDS,
    METRIC_WEIGHTS,
)


# ---------------------------------------------------------------------------
# Helpers — generate synthetic test images
# ---------------------------------------------------------------------------

def make_sharp_colorful_image(width=1472, height=832) -> Image.Image:
    """A good-quality image: sharp edges, vibrant colors, high contrast."""
    img = Image.new("RGB", (width, height), (30, 30, 60))
    draw = ImageDraw.Draw(img)

    # Draw various sharp geometric shapes with vibrant colors
    colors = [
        (220, 50, 50), (50, 180, 50), (50, 80, 220),
        (230, 180, 30), (180, 50, 180), (50, 200, 200),
        (255, 120, 30), (30, 255, 120),
    ]
    for i, color in enumerate(colors):
        x = (i * 170) % (width - 100)
        y = (i * 90) % (height - 100)
        # Sharp rectangles
        draw.rectangle([x, y, x + 120, y + 80], fill=color, outline=(255, 255, 255))
        # Lines for edge density
        draw.line([(x, y), (x + 120, y + 80)], fill=(255, 255, 255), width=2)

    # Add some texture with gradient bands
    for y in range(0, height, 4):
        v = int(128 + 80 * np.sin(y / 20.0))
        draw.line([(0, y), (width, y)], fill=(v, v // 2, v // 3))

    return img


def make_blurry_image(width=1472, height=832) -> Image.Image:
    """A shit image: extremely blurry with no sharp edges."""
    img = make_sharp_colorful_image(width, height)
    # Blur the hell out of it
    for _ in range(8):
        img = img.filter(ImageFilter.GaussianBlur(radius=10))
    return img


def make_washed_out_image(width=1472, height=832) -> Image.Image:
    """A shit image: washed out, no color saturation."""
    # Almost grayscale with very narrow value range
    arr = np.random.randint(115, 145, (height, width, 3), dtype=np.uint8)
    # Make it even more uniform
    arr[:, :, 0] = arr[:, :, 1]  # R = G
    arr[:, :, 2] = arr[:, :, 1]  # B = G
    # Add tiny variance
    arr = arr + np.random.randint(-3, 4, arr.shape, dtype=np.int16)
    arr = np.clip(arr, 0, 255).astype(np.uint8)
    return Image.fromarray(arr)


def make_low_contrast_image(width=1472, height=832) -> Image.Image:
    """A shit image: everything mid-gray, no dynamic range."""
    arr = np.random.randint(118, 138, (height, width, 3), dtype=np.uint8)
    return Image.fromarray(arr)


def make_noisy_image(width=1472, height=832) -> Image.Image:
    """A shit image: covered in noise/artifacts."""
    # Random noise with some structure
    arr = np.random.randint(0, 256, (height, width, 3), dtype=np.uint8)
    return Image.fromarray(arr)


def make_featureless_image(width=1472, height=832) -> Image.Image:
    """A shit image: solid color, no features at all."""
    return Image.new("RGB", (width, height), (100, 120, 140))


def save_temp_image(img: Image.Image, suffix: str = ".png") -> str:
    """Save image to temp file and return path."""
    fd, path = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    img.save(path)
    return path


# ---------------------------------------------------------------------------
# Test fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def gate():
    """Default quality gate."""
    return ImageQualityGate(enable_brisque=False)


@pytest.fixture
def good_image_path():
    img = make_sharp_colorful_image()
    path = save_temp_image(img)
    yield path
    os.unlink(path)


@pytest.fixture
def blurry_image_path():
    img = make_blurry_image()
    path = save_temp_image(img)
    yield path
    os.unlink(path)


@pytest.fixture
def washed_out_image_path():
    img = make_washed_out_image()
    path = save_temp_image(img)
    yield path
    os.unlink(path)


@pytest.fixture
def low_contrast_image_path():
    img = make_low_contrast_image()
    path = save_temp_image(img)
    yield path
    os.unlink(path)


@pytest.fixture
def noisy_image_path():
    img = make_noisy_image()
    path = save_temp_image(img)
    yield path
    os.unlink(path)


@pytest.fixture
def featureless_image_path():
    img = make_featureless_image()
    path = save_temp_image(img)
    yield path
    os.unlink(path)


# ---------------------------------------------------------------------------
# Tests — Good images should pass
# ---------------------------------------------------------------------------

class TestGoodImages:
    """Verify that quality images pass the gate."""

    def test_sharp_colorful_image_passes(self, gate, good_image_path):
        verdict = gate.evaluate(good_image_path)
        assert verdict.should_upscale, (
            f"Good image should pass. Score={verdict.composite_score:.3f}, "
            f"reason={verdict.rejection_reason}"
        )

    def test_good_image_composite_above_threshold(self, gate, good_image_path):
        verdict = gate.evaluate(good_image_path)
        assert verdict.composite_score >= DEFAULT_THRESHOLDS["composite_threshold"]

    def test_good_image_no_failed_metrics(self, gate, good_image_path):
        verdict = gate.evaluate(good_image_path)
        assert len(verdict.failed_metrics) == 0, (
            f"Good image should have no critical failures: {verdict.failed_metrics}"
        )

    def test_good_image_evaluation_speed(self, gate, good_image_path):
        """Test evaluation speed is within acceptable limits."""
        verdict = gate.evaluate(good_image_path)
        assert verdict.evaluation_ms < 1500, (
            f"Evaluation took {verdict.evaluation_ms:.0f}ms - must be < 1500ms"
        )


# ---------------------------------------------------------------------------
# Tests — Shit images should fail
# ---------------------------------------------------------------------------

class TestShitImages:
    """Verify that garbage images are rejected by the gate."""

    def test_blurry_image_rejected(self, gate, blurry_image_path):
        verdict = gate.evaluate(blurry_image_path)
        assert not verdict.should_upscale, (
            f"Blurry image should be REJECTED. Score={verdict.composite_score:.3f}"
        )

    def test_blurry_image_low_sharpness(self, gate, blurry_image_path):
        verdict = gate.evaluate(blurry_image_path)
        assert verdict.sharpness_score < 0.3, (
            f"Blurry image sharpness should be very low: {verdict.sharpness_score:.3f}"
        )

    def test_washed_out_image_rejected(self, gate, washed_out_image_path):
        verdict = gate.evaluate(washed_out_image_path)
        assert not verdict.should_upscale, (
            f"Washed-out image should be REJECTED. Score={verdict.composite_score:.3f}"
        )

    def test_washed_out_low_colorfulness(self, gate, washed_out_image_path):
        verdict = gate.evaluate(washed_out_image_path)
        assert verdict.colorfulness_score < 0.35, (
            f"Washed-out colorfulness should be low: {verdict.colorfulness_score:.3f}"
        )

    def test_low_contrast_image_rejected(self, gate, low_contrast_image_path):
        verdict = gate.evaluate(low_contrast_image_path)
        assert not verdict.should_upscale, (
            f"Low contrast image should be REJECTED. Score={verdict.composite_score:.3f}"
        )

    def test_featureless_image_rejected(self, gate, featureless_image_path):
        verdict = gate.evaluate(featureless_image_path)
        assert not verdict.should_upscale, (
            f"Featureless image should be REJECTED. Score={verdict.composite_score:.3f}"
        )

    def test_featureless_low_edge_density(self, gate, featureless_image_path):
        verdict = gate.evaluate(featureless_image_path)
        assert verdict.edge_density_score < 0.2, (
            f"Featureless image edge density should be near-zero: "
            f"{verdict.edge_density_score:.3f}"
        )


# ---------------------------------------------------------------------------
# Tests — Individual metrics
# ---------------------------------------------------------------------------

class TestIndividualMetrics:
    """Test that each metric measures what it claims to."""

    def test_sharpness_sharp_vs_blurry(self, gate):
        """Sharp image must have much higher sharpness than blurry."""
        sharp = make_sharp_colorful_image()
        blurry = make_blurry_image()

        sharp_arr = np.array(sharp)
        blurry_arr = np.array(blurry)

        sharp_val = gate._measure_sharpness(sharp_arr)
        blurry_val = gate._measure_sharpness(blurry_arr)

        assert sharp_val > blurry_val * 5, (
            f"Sharp ({sharp_val:.1f}) should be >> blurry ({blurry_val:.1f})"
        )

    def test_colorfulness_vibrant_vs_washed(self, gate):
        """Vibrant image must score higher than washed-out."""
        vibrant = make_sharp_colorful_image()
        washed = make_washed_out_image()

        vibrant_val = gate._measure_colorfulness(np.array(vibrant))
        washed_val = gate._measure_colorfulness(np.array(washed))

        assert vibrant_val > washed_val * 3, (
            f"Vibrant ({vibrant_val:.1f}) should be >> washed ({washed_val:.1f})"
        )

    def test_contrast_good_vs_flat(self, gate):
        """Good image must have higher contrast than flat gray."""
        good = make_sharp_colorful_image()
        flat = make_low_contrast_image()

        good_val = gate._measure_contrast(np.array(good))
        flat_val = gate._measure_contrast(np.array(flat))

        assert good_val > flat_val * 3, (
            f"Good contrast ({good_val:.1f}) should be >> flat ({flat_val:.1f})"
        )

    def test_edge_density_detailed_vs_blank(self, gate):
        """Detailed image must have higher edge density than blank."""
        detailed = make_sharp_colorful_image()
        blank = make_featureless_image()

        detailed_val = gate._measure_edge_density(np.array(detailed))
        blank_val = gate._measure_edge_density(np.array(blank))

        assert detailed_val > blank_val * 10, (
            f"Detailed ({detailed_val:.4f}) should be >> blank ({blank_val:.4f})"
        )

    def test_noise_clean_vs_noisy(self, gate):
        """Clean image must have lower noise than random noise image."""
        # Use featureless (solid) as clean baseline
        clean = make_featureless_image()
        noisy = make_noisy_image()

        clean_val = gate._measure_noise(np.array(clean))
        noisy_val = gate._measure_noise(np.array(noisy))

        assert noisy_val > clean_val * 5, (
            f"Noisy ({noisy_val:.2f}) should be >> clean ({clean_val:.2f})"
        )


# ---------------------------------------------------------------------------
# Tests — Normalization functions
# ---------------------------------------------------------------------------

class TestNormalization:
    """Verify normalization maps raw values to sensible 0–1 ranges."""

    def test_sharpness_normalization_range(self, gate):
        assert gate._normalize_sharpness(0) == 0.0
        assert 0.0 < gate._normalize_sharpness(150) < 0.7
        assert 0.4 < gate._normalize_sharpness(500) < 0.85
        assert gate._normalize_sharpness(3000) > 0.85
        assert gate._normalize_sharpness(10000) <= 1.0

    def test_colorfulness_normalization_range(self, gate):
        assert gate._normalize_colorfulness(0) == 0.0
        assert 0.0 < gate._normalize_colorfulness(12) < 0.6
        assert gate._normalize_colorfulness(60) > 0.6
        assert gate._normalize_colorfulness(100) > 0.85

    def test_contrast_normalization_range(self, gate):
        assert gate._normalize_contrast(0) == 0.0
        assert 0.1 < gate._normalize_contrast(20) < 0.4
        assert 0.4 < gate._normalize_contrast(45) < 0.6
        assert gate._normalize_contrast(90) >= 0.99

    def test_noise_normalization_inverted(self, gate):
        """Higher noise = lower score."""
        assert gate._normalize_noise(0) == 1.0
        assert gate._normalize_noise(5) > gate._normalize_noise(15)
        assert gate._normalize_noise(15) > gate._normalize_noise(40)
        assert gate._normalize_noise(55) <= 0.01

    def test_brisque_normalization_inverted(self, gate):
        """Lower BRISQUE = higher score."""
        assert gate._normalize_brisque(0) == 1.0
        assert gate._normalize_brisque(50) == 0.5
        assert gate._normalize_brisque(100) == 0.0


# ---------------------------------------------------------------------------
# Tests — Configuration
# ---------------------------------------------------------------------------

class TestConfiguration:
    """Test threshold and weight customization."""

    def test_custom_thresholds(self):
        """Gate should accept custom thresholds."""
        gate = ImageQualityGate(
            thresholds={"composite_threshold": 0.90},
            enable_brisque=False,
        )
        assert gate.thresholds["composite_threshold"] == 0.90
        # Other thresholds should still be defaults
        assert gate.thresholds["sharpness_floor"] == DEFAULT_THRESHOLDS["sharpness_floor"]

    def test_strict_threshold_rejects_more(self):
        """A strict threshold should reject borderline images."""
        lenient = ImageQualityGate(
            thresholds={"composite_threshold": 0.20},
            enable_brisque=False,
        )
        strict = ImageQualityGate(
            thresholds={"composite_threshold": 0.80},
            enable_brisque=False,
        )

        img = make_sharp_colorful_image()
        path = save_temp_image(img)
        try:
            lenient_v = lenient.evaluate(path)
            strict_v = strict.evaluate(path)

            # Same composite score
            assert abs(lenient_v.composite_score - strict_v.composite_score) < 0.001

            # Lenient should pass, strict may or may not
            assert lenient_v.should_upscale
        finally:
            os.unlink(path)

    def test_custom_weights(self):
        """Gate should accept custom weights."""
        gate = ImageQualityGate(
            weights={"sharpness": 0.90, "colorfulness": 0.02, "contrast": 0.02,
                     "edge_density": 0.03, "noise": 0.03},
            enable_brisque=False,
        )
        assert gate.weights["sharpness"] == 0.90


# ---------------------------------------------------------------------------
# Tests — Edge cases
# ---------------------------------------------------------------------------

class TestEdgeCases:
    """Handle weird inputs gracefully."""

    def test_nonexistent_file(self, gate):
        verdict = gate.evaluate("/tmp/this_does_not_exist_12345.png")
        assert not verdict.should_upscale
        assert "Cannot open" in verdict.rejection_reason

    def test_very_small_image(self, gate):
        """Tiny images should still work, even if scores are odd."""
        img = Image.new("RGB", (16, 16), (200, 100, 50))
        path = save_temp_image(img)
        try:
            verdict = gate.evaluate(path)
            # Should not crash
            assert isinstance(verdict, QualityVerdict)
            assert verdict.image_dimensions == (16, 16)
        finally:
            os.unlink(path)

    def test_pre_loaded_image(self, gate):
        """Should accept a pre-loaded PIL Image instead of path."""
        img = make_sharp_colorful_image()
        verdict = gate.evaluate("", image=img)
        assert isinstance(verdict, QualityVerdict)
        assert verdict.composite_score > 0

    def test_summary_dict(self, gate, good_image_path):
        """Summary should return a clean dict."""
        verdict = gate.evaluate(good_image_path)
        summary = verdict.summary()
        assert "should_upscale" in summary
        assert "composite_score" in summary
        assert "scores" in summary
        assert "raw" in summary
        assert isinstance(summary["scores"]["sharpness"], float)


# ---------------------------------------------------------------------------
# Tests — Pipeline integration
# ---------------------------------------------------------------------------

class TestPipelineIntegration:
    """Test that the quality gate integrates with the pipeline data structures."""

    def test_verdict_has_all_fields(self, gate, good_image_path):
        verdict = gate.evaluate(good_image_path)

        # All raw values should be populated
        assert verdict.sharpness_raw > 0
        assert verdict.colorfulness_raw >= 0
        assert verdict.contrast_raw >= 0
        assert verdict.edge_density_raw >= 0
        assert verdict.noise_raw >= 0

        # All scores should be 0–1
        for name in ["sharpness_score", "colorfulness_score",
                     "contrast_score", "edge_density_score", "noise_score"]:
            val = getattr(verdict, name)
            assert 0.0 <= val <= 1.0, f"{name}={val} out of range"

        # Composite should be 0–1
        assert 0.0 <= verdict.composite_score <= 1.0

    def test_evaluation_timing(self, gate, good_image_path):
        """Timing should be recorded."""
        verdict = gate.evaluate(good_image_path)
        assert verdict.evaluation_ms > 0
        assert verdict.evaluation_ms < 2000  # under 2 seconds


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
