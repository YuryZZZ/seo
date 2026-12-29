"""
StyleMemory — Website style policy and brand consistency layer.

Analyzes the live website's visual language and maintains a persistent
style policy that all generated images must conform to.

Ensures every generated image feels native to the website:
same color families, same rendering style, same composition conventions,
same level of abstraction, same mood. Not generic AI output.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Style enums
# ---------------------------------------------------------------------------

class IllustrationStyle(Enum):
    """Primary illustration style categories."""
    EDITORIAL_MINIMAL = "editorial_minimal"
    PREMIUM_CONCEPTUAL = "premium_conceptual"
    TECHNICAL_CLEAN = "technical_clean"
    MODERN_FLAT = "modern_flat"
    SEMI_DIMENSIONAL_VECTOR = "semi_dimensional_vector"
    PHOTOGRAPHIC_REALISTIC = "photographic_realistic"
    ISOMETRIC = "isometric"
    LINE_ART = "line_art"
    BRAND_HYBRID = "brand_hybrid"


class BackgroundTreatment(Enum):
    """Background treatment conventions."""
    SOLID_WHITE = "solid_white"
    SOLID_NEUTRAL = "solid_neutral"
    SOLID_BRAND = "solid_brand"
    SUBTLE_GRADIENT = "subtle_gradient"
    TEXTURED = "textured"
    TRANSPARENT = "transparent"
    ENVIRONMENTAL = "environmental"
    BLURRED_CONTEXT = "blurred_context"


class LightingStyle(Enum):
    """Lighting and rendering conventions."""
    FLAT = "flat"
    SOFT_DIFFUSED = "soft_diffused"
    DIRECTIONAL_CLEAN = "directional_clean"
    DRAMATIC = "dramatic"
    NATURAL = "natural"
    STUDIO = "studio"


class VisualDensity(Enum):
    """How visually dense/busy the images tend to be."""
    MINIMAL = "minimal"           # lots of whitespace, few elements
    MODERATE = "moderate"         # balanced composition
    RICH = "rich"                 # detailed, layered compositions
    DENSE = "dense"               # information-rich, complex


# ---------------------------------------------------------------------------
# StylePolicy — the core output
# ---------------------------------------------------------------------------

@dataclass
class StylePolicy:
    """
    The canonical style policy for the website.
    Every generated image must conform to this policy.
    Updated when the site's visual language changes.
    """

    # ── Identity ──────────────────────────────────────────────────
    site_url: str = ""
    policy_version: str = "1.0"
    last_updated: str = ""
    last_audited: str = ""

    # ── Color system ──────────────────────────────────────────────
    primary_colors: List[str] = field(default_factory=list)     # hex codes
    secondary_colors: List[str] = field(default_factory=list)
    accent_colors: List[str] = field(default_factory=list)
    neutral_colors: List[str] = field(default_factory=list)
    background_colors: List[str] = field(default_factory=list)

    # Color usage rules
    color_temperature: str = "neutral"     # warm, cool, neutral
    contrast_behavior: str = "medium"      # low, medium, high
    saturation_range: str = "moderate"     # muted, moderate, vibrant
    color_harmony: str = "complementary"   # monochromatic, analogous, complementary, triadic
    avoid_colors: List[str] = field(default_factory=list)

    # ── Illustration style ────────────────────────────────────────
    primary_style: IllustrationStyle = IllustrationStyle.EDITORIAL_MINIMAL
    allowed_styles: List[IllustrationStyle] = field(default_factory=list)
    forbidden_styles: List[IllustrationStyle] = field(default_factory=list)

    # ── Composition ───────────────────────────────────────────────
    visual_density: VisualDensity = VisualDensity.MODERATE
    background_treatment: BackgroundTreatment = BackgroundTreatment.SOLID_WHITE
    preferred_aspect_ratios: List[str] = field(default_factory=lambda: ["16:9", "3:2"])
    composition_notes: str = ""

    # ── Rendering ─────────────────────────────────────────────────
    lighting_style: LightingStyle = LightingStyle.SOFT_DIFFUSED
    line_treatment: str = "clean"         # clean, sketchy, none, bold
    texture_treatment: str = "smooth"     # smooth, subtle_grain, textured, none
    shadow_style: str = "subtle"          # none, subtle, medium, strong

    # ── Mood & tone ───────────────────────────────────────────────
    visual_mood: str = "professional"     # professional, friendly, bold, elegant, technical
    abstraction_degree: str = "moderate"  # literal, low, moderate, high, fully_abstract
    iconographic_language: str = ""       # description of icon/symbol conventions
    typography_safe: bool = True          # images should leave space for text overlays?

    # ── Category-level overrides ──────────────────────────────────
    # Different site sections may have different visual treatments
    category_overrides: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    # ── Negative constraints ──────────────────────────────────────
    never_include: List[str] = field(default_factory=list)   # things to always exclude
    style_anti_patterns: List[str] = field(default_factory=list)  # styles to avoid

    def to_dict(self) -> Dict[str, Any]:
        """Serialize for storage."""
        d = {}
        for k, v in self.__dict__.items():
            if isinstance(v, Enum):
                d[k] = v.value
            elif isinstance(v, list) and v and isinstance(v[0], Enum):
                d[k] = [item.value for item in v]
            else:
                d[k] = v
        return d

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StylePolicy":
        """Deserialize from stored dict."""
        policy = cls()
        enum_fields = {
            "primary_style": IllustrationStyle,
            "visual_density": VisualDensity,
            "background_treatment": BackgroundTreatment,
            "lighting_style": LightingStyle,
        }
        list_enum_fields = {
            "allowed_styles": IllustrationStyle,
            "forbidden_styles": IllustrationStyle,
        }

        for k, v in data.items():
            if k in enum_fields and isinstance(v, str):
                try:
                    setattr(policy, k, enum_fields[k](v))
                except ValueError:
                    pass
            elif k in list_enum_fields and isinstance(v, list):
                try:
                    setattr(policy, k, [list_enum_fields[k](item) for item in v])
                except ValueError:
                    pass
            elif hasattr(policy, k):
                setattr(policy, k, v)
        return policy

    def get_category_policy(self, category: str) -> Dict[str, Any]:
        """Get style overrides for a specific site category/section."""
        return self.category_overrides.get(category, {})

    def to_prompt_constraints(self, category: Optional[str] = None) -> Dict[str, str]:
        """
        Convert policy into prompt-ready constraints.
        Returns a dict of constraint names → constraint text for the PromptBuilder.
        """
        overrides = self.get_category_policy(category) if category else {}

        palette_str = ", ".join(self.primary_colors[:4] + self.accent_colors[:2])
        avoid_str = ", ".join(self.avoid_colors) if self.avoid_colors else "none"
        never_str = ", ".join(self.never_include) if self.never_include else "none"

        style = overrides.get("primary_style", self.primary_style)
        if isinstance(style, IllustrationStyle):
            style = style.value

        return {
            "color_palette": f"Use these colors: {palette_str}. Color temperature: {self.color_temperature}. Saturation: {self.saturation_range}. Avoid: {avoid_str}.",
            "illustration_style": f"Style: {style.replace('_', ' ')}. "
                                  f"Rendering: {self.line_treatment} lines, {self.texture_treatment} textures, "
                                  f"{self.shadow_style} shadows.",
            "lighting": f"Lighting: {self.lighting_style.value.replace('_', ' ')}.",
            "composition": f"Visual density: {self.visual_density.value}. "
                          f"Background: {self.background_treatment.value.replace('_', ' ')}. "
                          f"{'Leave space for text overlays.' if self.typography_safe else ''}",
            "mood": f"Mood: {self.visual_mood}. Abstraction: {self.abstraction_degree}.",
            "negative_constraints": f"Never include: {never_str}. "
                                   f"Avoid styles: {', '.join(self.style_anti_patterns) if self.style_anti_patterns else 'none'}.",
        }


# ---------------------------------------------------------------------------
# Pre-built style profiles
# ---------------------------------------------------------------------------

STYLE_PROFILES: Dict[str, Dict[str, Any]] = {
    "editorial_minimal": {
        "primary_style": IllustrationStyle.EDITORIAL_MINIMAL,
        "visual_density": VisualDensity.MINIMAL,
        "background_treatment": BackgroundTreatment.SOLID_WHITE,
        "lighting_style": LightingStyle.FLAT,
        "line_treatment": "clean",
        "texture_treatment": "smooth",
        "shadow_style": "none",
        "visual_mood": "refined",
        "abstraction_degree": "moderate",
    },
    "premium_conceptual": {
        "primary_style": IllustrationStyle.PREMIUM_CONCEPTUAL,
        "visual_density": VisualDensity.MODERATE,
        "background_treatment": BackgroundTreatment.SUBTLE_GRADIENT,
        "lighting_style": LightingStyle.SOFT_DIFFUSED,
        "line_treatment": "none",
        "texture_treatment": "subtle_grain",
        "shadow_style": "subtle",
        "visual_mood": "elegant",
        "abstraction_degree": "high",
    },
    "technical_clean": {
        "primary_style": IllustrationStyle.TECHNICAL_CLEAN,
        "visual_density": VisualDensity.MODERATE,
        "background_treatment": BackgroundTreatment.SOLID_NEUTRAL,
        "lighting_style": LightingStyle.FLAT,
        "line_treatment": "clean",
        "texture_treatment": "smooth",
        "shadow_style": "subtle",
        "visual_mood": "precise",
        "abstraction_degree": "low",
    },
    "modern_flat": {
        "primary_style": IllustrationStyle.MODERN_FLAT,
        "visual_density": VisualDensity.MODERATE,
        "background_treatment": BackgroundTreatment.SOLID_BRAND,
        "lighting_style": LightingStyle.FLAT,
        "line_treatment": "none",
        "texture_treatment": "smooth",
        "shadow_style": "none",
        "visual_mood": "friendly",
        "abstraction_degree": "moderate",
    },
    "semi_dimensional_vector": {
        "primary_style": IllustrationStyle.SEMI_DIMENSIONAL_VECTOR,
        "visual_density": VisualDensity.MODERATE,
        "background_treatment": BackgroundTreatment.SUBTLE_GRADIENT,
        "lighting_style": LightingStyle.SOFT_DIFFUSED,
        "line_treatment": "clean",
        "texture_treatment": "smooth",
        "shadow_style": "medium",
        "visual_mood": "modern",
        "abstraction_degree": "moderate",
    },
    "construction_professional": {
        "primary_style": IllustrationStyle.PHOTOGRAPHIC_REALISTIC,
        "visual_density": VisualDensity.MODERATE,
        "background_treatment": BackgroundTreatment.SOLID_WHITE,
        "lighting_style": LightingStyle.NATURAL,
        "line_treatment": "clean",
        "texture_treatment": "smooth",
        "shadow_style": "subtle",
        "visual_mood": "professional",
        "abstraction_degree": "low",
        "category_notes": "Construction and engineered wood products. Real project photography "
                         "with professional before/after imagery. High contrast red + black + white. "
                         "Clean, minimal aesthetic with emphasis on structural clarity. "
                         "Imagery should feel precise, structural, and trustworthy. "
                         "Avoid clip-art, cartoonish renders, or overly abstract visuals.",
    },
}


# ---------------------------------------------------------------------------
# StyleMemory — persistence + analysis
# ---------------------------------------------------------------------------

class StyleMemory:
    """
    Maintains and persists the website's visual style policy.

    Can:
    - Build a policy from website analysis
    - Load/save policies to disk
    - Detect drift when the site changes
    - Provide prompt-ready style constraints
    - Apply category-level overrides
    """

    DEFAULT_STORAGE_DIR = "style_policies"

    def __init__(self, storage_dir: Optional[str] = None):
        self.storage_dir = Path(storage_dir) if storage_dir else Path(self.DEFAULT_STORAGE_DIR)
        self._current_policy: Optional[StylePolicy] = None

    @property
    def policy(self) -> Optional[StylePolicy]:
        return self._current_policy

    def load_policy(self, site_url: str) -> Optional[StylePolicy]:
        """Load a saved policy for a site, if one exists."""
        policy_path = self._policy_path(site_url)
        if policy_path.exists():
            try:
                data = json.loads(policy_path.read_text(encoding="utf-8"))
                self._current_policy = StylePolicy.from_dict(data)
                logger.info("Loaded style policy for %s (v%s)", site_url, self._current_policy.policy_version)
                return self._current_policy
            except Exception as e:
                logger.error("Failed to load style policy: %s", e)
        return None

    def save_policy(self, policy: StylePolicy) -> Path:
        """Save a policy to disk."""
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        policy_path = self._policy_path(policy.site_url)
        policy_path.write_text(
            json.dumps(policy.to_dict(), indent=2, default=str),
            encoding="utf-8",
        )
        self._current_policy = policy
        logger.info("Saved style policy to %s", policy_path)
        return policy_path

    def build_policy_from_analysis(
        self,
        site_url: str,
        css_variables: Optional[Dict[str, str]] = None,
        computed_colors: Optional[List[str]] = None,
        font_families: Optional[List[str]] = None,
        sample_image_analysis: Optional[Dict[str, Any]] = None,
        design_system_tokens: Optional[Dict[str, Any]] = None,
        manual_overrides: Optional[Dict[str, Any]] = None,
    ) -> StylePolicy:
        """
        Build a new style policy from website analysis data.

        This can be called with data from:
        - CSS variable extraction (via Webflow API or browser scraping)
        - Computed style analysis
        - Existing image analysis
        - Design system token files
        - Manual overrides
        """
        policy = StylePolicy(
            site_url=site_url,
            last_updated=datetime.now(timezone.utc).isoformat(),
            last_audited=datetime.now(timezone.utc).isoformat(),
        )

        # ── Colors from CSS variables ─────────────────────────────
        if css_variables:
            policy.primary_colors = self._extract_colors(css_variables, ["primary", "brand", "main"])
            policy.secondary_colors = self._extract_colors(css_variables, ["secondary", "accent"])
            policy.accent_colors = self._extract_colors(css_variables, ["accent", "highlight", "cta"])
            policy.neutral_colors = self._extract_colors(css_variables, ["neutral", "gray", "grey", "muted"])
            policy.background_colors = self._extract_colors(css_variables, ["bg", "background", "surface"])

        # ── Colors from computed styles ───────────────────────────
        if computed_colors and not policy.primary_colors:
            # Use frequency analysis: most common colors are likely primary/brand
            policy.primary_colors = computed_colors[:3]
            policy.secondary_colors = computed_colors[3:6]
            policy.neutral_colors = computed_colors[6:10]

        # ── Design system tokens ──────────────────────────────────
        if design_system_tokens:
            self._apply_design_tokens(policy, design_system_tokens)

        # ── Infer style from colors ───────────────────────────────
        self._infer_style_from_colors(policy)

        # ── Sample image analysis ─────────────────────────────────
        if sample_image_analysis:
            self._apply_image_analysis(policy, sample_image_analysis)

        # ── Manual overrides (always applied last) ────────────────
        if manual_overrides:
            self._apply_manual_overrides(policy, manual_overrides)

        # ── Default anti-patterns ─────────────────────────────────
        if not policy.style_anti_patterns:
            policy.style_anti_patterns = [
                "stock photo cliches",
                "handshake imagery",
                "generic office scenes",
                "oversaturated HDR",
                "obvious AI artifacts",
                "inconsistent perspective within scene",
                "text baked into images",
                "watermarks or logos from other brands",
            ]

        if not policy.never_include:
            policy.never_include = [
                "text or typography in the image",
                "watermarks",
                "stock photo overlays",
                "real human faces unless specifically requested",
                "competitor brand logos",
                "copyrighted characters or IP",
            ]

        self._current_policy = policy
        return policy

    def build_default_construction_policy(self, site_url: str = "https://redbuilt.co.uk") -> StylePolicy:
        """
        Build a construction/engineered-wood industry default policy.
        Tuned for redbuilt.co.uk's domain and audience.

        Real brand data extracted from red.builders (redbuilt.co.uk) — March 2026.
        """
        policy = StylePolicy(
            site_url=site_url,
            last_updated=datetime.now(timezone.utc).isoformat(),
            last_audited=datetime.now(timezone.utc).isoformat(),

            # Color system — professional construction palette
            primary_colors=["#e43737", "#000000"],                 # brand red and black
            secondary_colors=["#fcf8f2", "#333333"],               # cream off-white and dark grey
            accent_colors=["#e43737", "#c0392b"],                  # brand red and darker red
            neutral_colors=["#f5f5f5", "#e0e0e0", "#9e9e9e", "#424242"],
            background_colors=["#ffffff", "#fcf8f2", "#f5f5f5"],

            color_temperature="warm",
            contrast_behavior="high",
            saturation_range="vibrant",
            avoid_colors=["#ff00ff", "#00ff00", "#0000ff"],  # no neon/bright non-brand

            # Style
            primary_style=IllustrationStyle.PHOTOGRAPHIC_REALISTIC,
            allowed_styles=[
                IllustrationStyle.PHOTOGRAPHIC_REALISTIC,
                IllustrationStyle.TECHNICAL_CLEAN,
                IllustrationStyle.EDITORIAL_MINIMAL,
                IllustrationStyle.SEMI_DIMENSIONAL_VECTOR,
            ],
            forbidden_styles=[
                IllustrationStyle.LINE_ART,  # too casual for construction
            ],

            # Composition
            visual_density=VisualDensity.MODERATE,
            background_treatment=BackgroundTreatment.SOLID_WHITE,
            preferred_aspect_ratios=["16:9", "3:2", "4:3"],
            composition_notes="Professional project photography with before/after construction imagery. "
                            "High contrast red + black + white palette. "
                            "Clean, minimal aesthetic with emphasis on structural clarity. "
                            "Allow breathing room around key elements. "
                            "Compositions should feel stable, grounded, and trustworthy — "
                            "appropriate for an engineering/construction audience.",

            # Rendering
            lighting_style=LightingStyle.NATURAL,
            line_treatment="clean",
            texture_treatment="subtle_grain",
            shadow_style="medium",

            # Mood
            visual_mood="professional",
            abstraction_degree="low",
            iconographic_language="Structural/engineering iconography: beams, load diagrams, "
                                "cross-sections, construction site elements, measurement tools.",
            typography_safe=True,

            # Category overrides
            category_overrides={
                "products": {
                    "primary_style": "technical_clean",
                    "abstraction_degree": "literal",
                    "notes": "Product pages should show the actual product or a clean representation. "
                            "Technical accuracy matters more than artistic impression.",
                },
                "resources": {
                    "primary_style": "editorial_minimal",
                    "abstraction_degree": "moderate",
                    "notes": "Resource/guide pages can be more conceptual. "
                            "Use diagrams, architectural illustrations, or symbolic representations.",
                },
                "case_studies": {
                    "primary_style": "photographic_realistic",
                    "abstraction_degree": "literal",
                    "notes": "Case studies should feel real and grounded. "
                            "Prefer site photography style or realistic renders.",
                },
                "news": {
                    "primary_style": "editorial_minimal",
                    "abstraction_degree": "moderate",
                    "notes": "News/updates can use editorial illustration. "
                            "Keep it timely and relevant, avoid decorative filler.",
                },
            },

            # Negative constraints
            never_include=[
                "text or typography in the image",
                "watermarks",
                "cartoon-style construction workers",
                "clipart",
                "competitor logos or products",
                "overly futuristic sci-fi aesthetics",
                "real human faces",
                "stock photo handshakes",
            ],
            style_anti_patterns=[
                "clipart or low-effort vector art",
                "overly glossy 3D renders",
                "generic stock photo style",
                "inconsistent scale between elements",
                "cinematic dramatic lighting (too theatrical for technical content)",
                "grunge or distressed textures",
                "neon color accents",
            ],
        )

        self._current_policy = policy
        return policy

    def detect_drift(self, new_analysis: Dict[str, Any]) -> Dict[str, Any]:
        """
        Compare current policy against fresh site analysis to detect drift.
        Returns a report of what changed and whether the policy needs updating.
        """
        if not self._current_policy:
            return {"drift_detected": True, "reason": "no_existing_policy", "changes": []}

        changes = []
        policy = self._current_policy

        # Check color drift
        new_colors = new_analysis.get("primary_colors", [])
        if new_colors and set(new_colors) != set(policy.primary_colors):
            changes.append({
                "field": "primary_colors",
                "old": policy.primary_colors,
                "new": new_colors,
                "severity": "high",
            })

        # Check style drift
        new_style = new_analysis.get("illustration_style")
        if new_style and new_style != policy.primary_style.value:
            changes.append({
                "field": "primary_style",
                "old": policy.primary_style.value,
                "new": new_style,
                "severity": "high",
            })

        # Check mood drift
        new_mood = new_analysis.get("visual_mood")
        if new_mood and new_mood != policy.visual_mood:
            changes.append({
                "field": "visual_mood",
                "old": policy.visual_mood,
                "new": new_mood,
                "severity": "medium",
            })

        return {
            "drift_detected": len(changes) > 0,
            "change_count": len(changes),
            "changes": changes,
            "recommendation": "update_policy" if any(c["severity"] == "high" for c in changes) else "monitor",
        }

    def get_prompt_constraints(self, category: Optional[str] = None) -> Dict[str, str]:
        """Get prompt-ready style constraints from current policy."""
        if not self._current_policy:
            logger.warning("No style policy loaded. Using empty constraints.")
            return {}
        return self._current_policy.to_prompt_constraints(category)

    # ══════════════════════════════════════════════════════════════
    # Internal helpers
    # ══════════════════════════════════════════════════════════════

    def _extract_colors(self, css_vars: Dict[str, str], keywords: List[str]) -> List[str]:
        """Extract color values from CSS variables matching keywords."""
        colors = []
        for var_name, value in css_vars.items():
            var_lower = var_name.lower()
            if any(kw in var_lower for kw in keywords):
                if value.startswith("#") or value.startswith("rgb"):
                    colors.append(value)
        return colors[:6]

    def _infer_style_from_colors(self, policy: StylePolicy) -> None:
        """Infer style attributes from the color palette."""
        all_colors = policy.primary_colors + policy.secondary_colors + policy.accent_colors

        if not all_colors:
            return

        # Simple heuristic: dark primary colors → professional/premium
        dark_count = sum(1 for c in policy.primary_colors if self._is_dark_color(c))
        if dark_count > len(policy.primary_colors) / 2:
            policy.visual_mood = "professional"
            policy.contrast_behavior = "high"
        else:
            policy.visual_mood = "friendly"
            policy.contrast_behavior = "medium"

    def _is_dark_color(self, hex_color: str) -> bool:
        """Check if a hex color is dark (luminance < 0.5)."""
        try:
            hex_color = hex_color.lstrip("#")
            if len(hex_color) != 6:
                return False
            r, g, b = int(hex_color[:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
            luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255
            return luminance < 0.5
        except (ValueError, IndexError):
            return False

    def _apply_design_tokens(self, policy: StylePolicy, tokens: Dict[str, Any]) -> None:
        """Apply design system tokens to the policy."""
        if "colors" in tokens:
            colors = tokens["colors"]
            policy.primary_colors = colors.get("primary", policy.primary_colors)
            policy.secondary_colors = colors.get("secondary", policy.secondary_colors)
            policy.accent_colors = colors.get("accent", policy.accent_colors)

        if "typography" in tokens:
            # Typography presence doesn't change image style directly
            # but indicates the site has a design system
            policy.typography_safe = True

        if "spacing" in tokens:
            # Dense spacing → denser visuals allowed
            spacing = tokens["spacing"]
            if spacing.get("base", 16) < 12:
                policy.visual_density = VisualDensity.RICH

    def _apply_image_analysis(self, policy: StylePolicy, analysis: Dict[str, Any]) -> None:
        """Apply insights from analyzing existing site images."""
        if "dominant_style" in analysis:
            try:
                policy.primary_style = IllustrationStyle(analysis["dominant_style"])
            except ValueError:
                pass

        if "average_brightness" in analysis:
            brightness = analysis["average_brightness"]
            if brightness > 0.7:
                policy.background_treatment = BackgroundTreatment.SOLID_WHITE
            elif brightness > 0.4:
                policy.background_treatment = BackgroundTreatment.SOLID_NEUTRAL
            else:
                policy.background_treatment = BackgroundTreatment.SOLID_BRAND

    def _apply_manual_overrides(self, policy: StylePolicy, overrides: Dict[str, Any]) -> None:
        """Apply manual overrides — always takes priority."""
        for key, value in overrides.items():
            if hasattr(policy, key):
                setattr(policy, key, value)

    def _policy_path(self, site_url: str) -> Path:
        """Generate a file path for a site's policy."""
        safe_name = site_url.replace("https://", "").replace("http://", "").replace("/", "_").replace(".", "_")
        return self.storage_dir / f"policy_{safe_name}.json"

    def apply_profile(self, profile_name: str, policy: Optional[StylePolicy] = None) -> StylePolicy:
        """Apply a named style profile to a policy."""
        if profile_name not in STYLE_PROFILES:
            logger.warning("Unknown style profile: %s", profile_name)
            return policy or self._current_policy or StylePolicy()

        policy = policy or self._current_policy or StylePolicy()
        profile = STYLE_PROFILES[profile_name]

        for key, value in profile.items():
            if hasattr(policy, key):
                setattr(policy, key, value)

        self._current_policy = policy
        return policy
