"""
Image Pipeline Configuration — Centralized constants and thresholds.

All magic numbers, thresholds, and configuration values that were previously
scattered across modules are now here for easy tuning and experimentation.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Optional
import os


# ---------------------------------------------------------------------------
# Leonardo AI Configuration
# ---------------------------------------------------------------------------

LEONARDO_API_KEY = os.environ.get("LEONARDO_API_KEY", "b5cb28cf-3388-406a-bfc0-f5c902ecf6e1")
LEONARDO_BASE_URL = "https://cloud.leonardo.ai/api/rest/v1"
LEONARDO_MAX_POLL_ATTEMPTS = 60
LEONARDO_POLL_INTERVAL_SECONDS = 3
LEONARDO_MIN_REQUEST_INTERVAL = 1.0
LEONARDO_WEBP_QUALITY = 90

# ---------------------------------------------------------------------------
# Compliance Thresholds
# ---------------------------------------------------------------------------

COMPLIANCE_APPROVAL_THRESHOLD = 0.65
COMPLIANCE_CRITICAL_DIMENSION_THRESHOLD = 0.3
COMPLIANCE_WEAK_IMAGE_LOW = 0.5
COMPLIANCE_WEAK_IMAGE_HIGH = 0.7

# ---------------------------------------------------------------------------
# Page Analysis
# ---------------------------------------------------------------------------

MAX_CONTENT_LENGTH_FOR_PROCESSING = 8000  # chars
MAX_ENTITIES_TO_EXTRACT = 20
MAX_HEADINGS_TO_ANALYZE = 12
MAX_THEMES = 5
MAX_SECONDARY_SUBJECTS = 8
MAX_TERTIARY_SUBJECTS = 10

# ---------------------------------------------------------------------------
# Prompt Builder
# ---------------------------------------------------------------------------

PROMPT_OPTIMAL_LENGTH_WORDS = 150  # target
PROMPT_MAX_LENGTH_WORDS = 200      # trim beyond this
PROMPT_MIN_LENGTH_WORDS = 50       # warn below this
PROMPT_OPTIMAL_CHARS_MIN = 200
PROMPT_OPTIMAL_CHARS_MAX = 800

# ---------------------------------------------------------------------------
# Image Generation
# ---------------------------------------------------------------------------

DEFAULT_IMAGE_WIDTH = 1472
DEFAULT_IMAGE_HEIGHT = 832
MIN_WIDTH_GOOGLE_DISCOVER = 1200
MAX_IMAGE_DIMENSION = 2048
DEFAULT_ASPECT_RATIO = "16:9"

# ---------------------------------------------------------------------------
# Metadata
# ---------------------------------------------------------------------------

ALT_TEXT_MAX_LENGTH = 125
ALT_TEXT_MIN_LENGTH = 10
FILENAME_MAX_LENGTH = 100
KEYWORD_STUFFING_THRESHOLD = 3  # same word appearing 3+ times

# ---------------------------------------------------------------------------
# Weekly Review
# ---------------------------------------------------------------------------

REVIEW_PERIOD_DAYS = 7
REVIEW_MAX_LOGS = 100
FAILURE_RATE_CRITICAL_THRESHOLD = 0.2
COMPLIANCE_PASS_RATE_WARNING = 0.8
PROMPT_LENGTH_MIN_WARNING = 100
PROMPT_LENGTH_MAX_WARNING = 1000
PROMPT_QUALITY_OPTIMAL_LENGTH = 400
PROMPT_QUALITY_LENGTH_RANGE = 600
WEAK_IMAGE_REVIEW_THRESHOLD = 0.5
METADATA_QUALITY_WARNING = 0.7
PROMPT_QUALITY_WARNING = 0.5

# ---------------------------------------------------------------------------
# Negative Prompt Defaults
# ---------------------------------------------------------------------------

REQUIRED_NEGATIVE_TERMS = [
    "text", "watermark", "logo", "signature", "border", "frame",
    "blurry", "low quality", "pixelated", "distorted",
]

CONSTRUCTION_NEGATIVE_TERMS = [
    "cartoon", "clipart", "anime", "comic", "sketch",
    "neon", "oversaturated", "HDR",
    "people faces", "stock photo handshake",
]

# ---------------------------------------------------------------------------
# Sensitive Topic Defaults
# ---------------------------------------------------------------------------

ALWAYS_AVOID_IN_IMAGES = [
    "text or typography in the image",
    "watermarks",
    "real human faces unless specifically requested",
    "competitor brand logos",
    "copyrighted characters or IP",
]
