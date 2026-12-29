"""
MetadataGenerator — Alt text, filenames, captions, and structured rationale.

Generates all supporting metadata for each image:
- Descriptive alt text (specific, accurate, concise, non-spammy)
- SEO-friendly filenames (lowercase, hyphenated, subject-specific)
- Optional captions
- Structured rationale for why this image was selected
- Compliance score linkage

Alt text rules:
- Specific to image content
- Accurate and non-misleading
- Concise (under 125 chars preferred)
- Useful for screen readers
- Relevant to article context
- NOT keyword-stuffed
- Different approach for decorative vs illustrative vs informational

Filename rules:
- Human-readable
- SEO appropriate
- Lowercase + hyphenated
- Subject-specific
- Unique
- Consistent with site taxonomy
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .page_analyzer import PageUnderstanding
from .intent_classifier import IntentProfile, ArticleType
from .image_decisioner import ImageDecision, ImageType
from .compliance_reviewer import ComplianceReport

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

@dataclass
class ImageMetadata:
    """Complete metadata package for a generated image."""

    # ── Core metadata ─────────────────────────────────────────────
    alt_text: str = ""
    filename: str = ""
    title: str = ""
    caption: Optional[str] = None

    # ── SEO metadata ──────────────────────────────────────────────
    seo_filename: str = ""              # the final filename for web
    original_filename: str = ""         # the original from generation

    # ── Rationale ─────────────────────────────────────────────────
    selection_rationale: str = ""       # why this image was chosen
    image_type_rationale: str = ""      # why this type of image
    compliance_score: Optional[float] = None

    # ── Technical ─────────────────────────────────────────────────
    format: str = "webp"
    width: int = 0
    height: int = 0
    file_size_bytes: int = 0

    # ── Classification ────────────────────────────────────────────
    is_decorative: bool = False
    is_informational: bool = False
    is_illustrative: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "alt_text": self.alt_text,
            "filename": self.seo_filename,
            "title": self.title,
            "caption": self.caption,
            "format": self.format,
            "width": self.width,
            "height": self.height,
            "rationale": self.selection_rationale,
            "compliance_score": self.compliance_score,
        }

    def to_html_attrs(self) -> str:
        """Generate HTML img attributes string."""
        attrs = f'alt="{self.alt_text}"'
        if self.title:
            attrs += f' title="{self.title}"'
        if self.width:
            attrs += f' width="{self.width}"'
        if self.height:
            attrs += f' height="{self.height}"'
        attrs += ' loading="lazy" decoding="async"'
        return attrs


# ---------------------------------------------------------------------------
# MetadataGenerator
# ---------------------------------------------------------------------------

class MetadataGenerator:
    """
    Generates production-ready metadata for every generated image.

    Adapts alt text strategy based on whether the image is:
    - Decorative (purely visual, no information)
    - Illustrative (supports the content conceptually)
    - Informational (contains data or critical visual information)
    """

    def __init__(self, site_name: str = "RedBuilt"):
        self.site_name = site_name

    def generate(
        self,
        page_understanding: PageUnderstanding,
        intent_profile: IntentProfile,
        image_decision: ImageDecision,
        compliance_report: Optional[ComplianceReport] = None,
        image_width: int = 0,
        image_height: int = 0,
    ) -> ImageMetadata:
        """Generate complete metadata for an image."""
        pu = page_understanding
        dec = image_decision

        metadata = ImageMetadata(
            width=image_width or dec.width,
            height=image_height or dec.height,
            compliance_score=compliance_report.overall_score if compliance_report else None,
        )

        # ── Classify image role ───────────────────────────────────
        self._classify_image_role(metadata, dec, intent_profile)

        # ── Alt text ──────────────────────────────────────────────
        metadata.alt_text = self._generate_alt_text(pu, dec, metadata)

        # ── Filename ──────────────────────────────────────────────
        metadata.seo_filename = self._generate_filename(pu, dec)
        metadata.filename = metadata.seo_filename

        # ── Title ─────────────────────────────────────────────────
        metadata.title = self._generate_title(pu, dec)

        # ── Caption ───────────────────────────────────────────────
        metadata.caption = self._generate_caption(pu, dec, intent_profile)

        # ── Rationale ─────────────────────────────────────────────
        metadata.selection_rationale = self._generate_rationale(pu, dec, intent_profile)
        metadata.image_type_rationale = dec.decision_rationale

        logger.info(
            "MetadataGenerator: alt='%s', file='%s'",
            metadata.alt_text[:60],
            metadata.seo_filename,
        )

        return metadata

    # ══════════════════════════════════════════════════════════════
    # Image role classification
    # ══════════════════════════════════════════════════════════════

    def _classify_image_role(
        self, metadata: ImageMetadata, dec: ImageDecision, ip: IntentProfile
    ) -> None:
        """Classify whether the image is decorative, illustrative, or informational."""

        informational_types = {
            ImageType.TECHNICAL_DIAGRAM, ImageType.PROCESS_VISUALIZATION,
            ImageType.DATA_GRAPHIC, ImageType.COMPARISON_GRAPHIC,
        }
        decorative_types = {ImageType.ICONOGRAPHIC}

        if dec.image_type in informational_types:
            metadata.is_informational = True
            metadata.is_illustrative = False
            metadata.is_decorative = False
        elif dec.image_type in decorative_types and ip.image_urgency == "optional":
            metadata.is_decorative = True
            metadata.is_illustrative = False
            metadata.is_informational = False
        else:
            metadata.is_illustrative = True
            metadata.is_decorative = False
            metadata.is_informational = False

    # ══════════════════════════════════════════════════════════════
    # Alt text generation
    # ══════════════════════════════════════════════════════════════

    def _generate_alt_text(
        self, pu: PageUnderstanding, dec: ImageDecision, metadata: ImageMetadata
    ) -> str:
        """
        Generate alt text that is:
        - Specific to the image content
        - Accurate and non-misleading
        - Concise (under 125 chars)
        - Useful for screen readers
        - Relevant to article context
        - NOT keyword-stuffed
        """

        # Decorative images get empty alt (per WCAG)
        if metadata.is_decorative:
            return ""

        # Informational images get detailed, precise alt text
        if metadata.is_informational:
            return self._informational_alt_text(pu, dec)

        # Illustrative images get contextual alt text
        return self._illustrative_alt_text(pu, dec)

    def _illustrative_alt_text(self, pu: PageUnderstanding, dec: ImageDecision) -> str:
        """Alt text for illustrative images — describes the concept, not every pixel."""

        type_prefix = {
            ImageType.CONCEPTUAL_ILLUSTRATION: "Illustration representing",
            ImageType.EDITORIAL_HERO: "Editorial illustration for",
            ImageType.FEATURE_IMAGE: "Feature image for",
            ImageType.SYMBOLIC_ABSTRACT: "Abstract illustration symbolizing",
            ImageType.PRODUCT_RENDER: "Product visualization of",
            ImageType.ENVIRONMENTAL_CONTEXT: "Scene depicting",
            ImageType.ARCHITECTURAL_SCENE: "Architectural visualization of",
        }

        prefix = type_prefix.get(dec.image_type, "Illustration of")
        subject = pu.primary_subject

        # Build concise alt text
        alt = f"{prefix} {subject}"

        # Add one qualifying detail if space permits
        if len(alt) < 90 and pu.key_themes:
            alt += f" in the context of {pu.key_themes[0]}"

        # Enforce 125 char limit
        if len(alt) > 125:
            alt = alt[:122] + "..."

        return alt.strip()

    def _informational_alt_text(self, pu: PageUnderstanding, dec: ImageDecision) -> str:
        """Alt text for informational images — describes what information is conveyed."""

        type_prefix = {
            ImageType.TECHNICAL_DIAGRAM: "Technical diagram showing",
            ImageType.PROCESS_VISUALIZATION: "Process flow diagram illustrating",
            ImageType.DATA_GRAPHIC: "Data visualization showing",
            ImageType.COMPARISON_GRAPHIC: "Comparison chart of",
        }

        prefix = type_prefix.get(dec.image_type, "Diagram showing")
        subject = pu.primary_subject

        alt = f"{prefix} {subject}"

        # For technical content, mention what's being shown structurally
        if dec.focal_subject_description and len(alt) < 80:
            # Extract key detail from description
            detail = dec.focal_subject_description.split(".")[0]
            if len(detail) < 50:
                alt = f"{prefix} {detail}"

        if len(alt) > 125:
            alt = alt[:122] + "..."

        return alt.strip()

    # ══════════════════════════════════════════════════════════════
    # Filename generation
    # ══════════════════════════════════════════════════════════════

    def _generate_filename(self, pu: PageUnderstanding, dec: ImageDecision) -> str:
        """
        Generate SEO-friendly filename:
        - Human-readable
        - Lowercase
        - Hyphenated
        - Subject-specific
        - Unique
        - Consistent with site taxonomy
        """

        # Build from primary subject
        subject_slug = self._slugify(pu.primary_subject)

        # Add image type qualifier
        type_slug = {
            ImageType.CONCEPTUAL_ILLUSTRATION: "illustration",
            ImageType.TECHNICAL_DIAGRAM: "diagram",
            ImageType.PRODUCT_RENDER: "product",
            ImageType.EDITORIAL_HERO: "hero",
            ImageType.FEATURE_IMAGE: "feature",
            ImageType.PROCESS_VISUALIZATION: "process",
            ImageType.COMPARISON_GRAPHIC: "comparison",
            ImageType.ICONOGRAPHIC: "icon",
            ImageType.SYMBOLIC_ABSTRACT: "abstract",
            ImageType.ENVIRONMENTAL_CONTEXT: "scene",
            ImageType.DATA_GRAPHIC: "data",
            ImageType.ARCHITECTURAL_SCENE: "architectural",
        }
        type_suffix = type_slug.get(dec.image_type, "image")

        # Add category context
        category = self._slugify(pu.primary_subject_category)

        # Build filename
        parts = [subject_slug, type_suffix]
        if category and category != subject_slug and len(category) < 20:
            parts.insert(0, category)

        filename = "-".join(p for p in parts if p)

        # Ensure uniqueness with a short hash
        unique_hash = hashlib.md5(
            f"{pu.page_id}:{dec.image_type.value}".encode()
        ).hexdigest()[:6]

        filename = f"{filename}-{unique_hash}.webp"

        # Enforce max length (100 chars including extension)
        if len(filename) > 100:
            filename = f"{filename[:88]}-{unique_hash}.webp"

        return filename

    # ══════════════════════════════════════════════════════════════
    # Title generation
    # ══════════════════════════════════════════════════════════════

    def _generate_title(self, pu: PageUnderstanding, dec: ImageDecision) -> str:
        """Generate an internal title/label for the image asset."""
        return f"{pu.primary_subject} — {dec.image_type.value.replace('_', ' ').title()}"

    # ══════════════════════════════════════════════════════════════
    # Caption generation
    # ══════════════════════════════════════════════════════════════

    def _generate_caption(
        self, pu: PageUnderstanding, dec: ImageDecision, ip: IntentProfile
    ) -> Optional[str]:
        """Generate an optional caption. Only for informational images."""

        # Decorative images don't need captions
        if dec.image_type == ImageType.ICONOGRAPHIC:
            return None

        # Informational images benefit from captions
        informational = {
            ImageType.TECHNICAL_DIAGRAM, ImageType.PROCESS_VISUALIZATION,
            ImageType.DATA_GRAPHIC, ImageType.COMPARISON_GRAPHIC,
        }

        if dec.image_type in informational:
            caption_base = dec.focal_subject_description.split(".")[0] if dec.focal_subject_description else pu.primary_subject
            return f"{caption_base}."

        # Editorial articles can benefit from captions
        if ip.article_type in (ArticleType.NEWS, ArticleType.OPINION_EDITORIAL, ArticleType.CASE_STUDY):
            return f"Illustration: {pu.primary_subject}."

        return None

    # ══════════════════════════════════════════════════════════════
    # Rationale generation
    # ══════════════════════════════════════════════════════════════

    def _generate_rationale(
        self, pu: PageUnderstanding, dec: ImageDecision, ip: IntentProfile
    ) -> str:
        """Generate structured rationale for why this image was selected."""

        parts = []

        # Why this image type
        parts.append(f"Image type: {dec.image_type.value.replace('_', ' ')} was selected because {dec.decision_rationale or 'it best matches the content type'}.")

        # Why this composition
        parts.append(f"Composition: {dec.composition.value.replace('_', ' ')} approach for {ip.article_type.value.replace('_', ' ')} content.")

        # Why this style
        if dec.style_profile:
            parts.append(f"Style: {dec.style_profile.replace('_', ' ')} profile applied for brand consistency.")

        # Audience consideration
        parts.append(f"Audience: {pu.audience_sophistication} sophistication level, {pu.emotional_tone} tone.")

        return " ".join(parts)

    # ══════════════════════════════════════════════════════════════
    # Utilities
    # ══════════════════════════════════════════════════════════════

    def _slugify(self, text: str) -> str:
        """Convert text to URL-safe slug."""
        text = text.lower().strip()
        text = re.sub(r'[^\w\s-]', '', text)
        text = re.sub(r'[\s_]+', '-', text)
        text = re.sub(r'-+', '-', text)
        text = text.strip('-')
        return text[:60]
