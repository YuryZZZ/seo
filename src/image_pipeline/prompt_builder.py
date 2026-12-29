"""
PromptBuilder — Multi-layer dynamic Leonardo AI prompt generation.

Assembles final prompts from 8 layers:
1. Page understanding — what the article is actually about
2. Intent — why the user views this page, what visual helps that goal
3. Brand/style — what the image must look like to match the website
4. Image-type decision — what kind of illustration is correct
5. Composition — framing, focal subject, spacing, aspect ratio
6. Semantic constraint — what must be included, what must be avoided
7. Compliance — SEO, accessibility, policy, editorial suitability
8. Output — WebP export, naming, metadata conventions

Generates DYNAMIC prompts, not static templates.
Each prompt is unique to the page context while following the brand framework.

PRODUCTION STRATEGY (Leonardo AI Best Practices):
─────────────────────────────────────────────────────
PhotoReal V2 + Kino XL: Photorealistic architectural/construction photography
- EDITORIAL_HERO, FEATURE_IMAGE, ENVIRONMENTAL_CONTEXT, ARCHITECTURAL_SCENE, PRODUCT_RENDER
- Preset styles: CINEMATIC, HDR, FILM, STOCK_PHOTO
- Guidance: 7.0 (slightly lower than Phoenix)
- CRITICAL: No style UUIDs with PhotoReal — use presetStyle only

Phoenix 1.0: Technical diagrams & illustrations only
- TECHNICAL_DIAGRAM, PROCESS_VISUALIZATION, COMPARISON_GRAPHIC, ICONOGRAPHIC, DATA_GRAPHIC, SYMBOLIC_ABSTRACT
- Supports alchemy, contrast, style UUIDs
- Use for non-photographic content

Prompt structure: 40-75 words
[Quality tag], [Subject], [Materials/textures], [Lighting], [Camera + film stock], [Composition]
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .page_analyzer import PageUnderstanding, ContentAbstraction
from .intent_classifier import IntentProfile, ArticleType
from .image_decisioner import ImageDecision, ImageType, CompositionApproach
from .style_memory import StylePolicy, IllustrationStyle

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Leonardo AI model & style constants (from API docs)
# ---------------------------------------------------------------------------

LEONARDO_MODELS = {
    "phoenix_1_0": {
        "id": "de7d3faf-762f-48e0-b3b7-9d0ac3a3fcf3",
        "name": "Leonardo Phoenix 1.0",
        "sd_version": "PHOENIX",
        "supports_alchemy": True,
        "supports_ultra": True,
        "supports_style_uuid": True,
        "supports_contrast": True,
        "contrast_values": [3, 3.5, 4],
        "best_for": ["technical diagrams", "illustrations", "symbolic graphics"],
    },
    "kino_xl": {
        "id": "aa77f04e-3eec-4034-9c07-d0f619684628",
        "name": "Leonardo Kino XL",
        "sd_version": "SDXL_1_0",
        "supports_alchemy": True,
        "supports_ultra": False,
        "supports_style_uuid": False,
        "supports_contrast": False,
        "best_for": ["PhotoReal V2 cinematic", "film-like photography"],
    },
    "vision_xl": {
        "id": "5c232a9e-9061-4777-980a-ddc8e65647c6",
        "name": "Leonardo Vision XL",
        "sd_version": "SDXL_1_0",
        "supports_alchemy": True,
        "supports_ultra": False,
        "supports_style_uuid": False,
        "supports_contrast": False,
        "best_for": ["PhotoReal V2 vision", "photography style"],
    },
}

# Style UUIDs for Phoenix illustrations only (NOT used with PhotoReal V2)
STYLE_UUIDS = {
    "cinematic": "a5632c7c-ddbb-4e2f-ba34-8456ab3ac436",
    "portrait": "8e2bc543-6ee2-45f9-bcd9-594b6ce84dcd",
    "illustration": "645e4195-f63d-4715-a3f2-3fb1e6eb8c70",
    "hdr": "97c20e5c-1af6-4d42-b227-54d03d8f0727",
}

# SDXL-compatible preset styles for Phoenix
PRESET_STYLES = [
    "BOKEH", "CINEMATIC", "CINEMATIC_CLOSEUP", "CREATIVE", "FASHION",
    "FILM", "FOOD", "HDR", "LONG_EXPOSURE", "MACRO", "MINIMALISTIC",
    "MONOCHROME", "MOODY", "NONE", "NEUTRAL", "PHOTOGRAPHY", "PORTRAIT",
    "RAYTRACED", "RENDER_3D", "RETRO", "SKETCH_BW", "SKETCH_COLOR",
    "STOCK_PHOTO", "VIBRANT", "UNPROCESSED", "ANIME", "DYNAMIC",
    "ENVIRONMENT", "GENERAL", "ILLUSTRATION", "LEONARDO",
]

# PhotoReal V2 preset styles (replaces style UUIDs for PhotoReal)
PHOTOREAL_PRESET_STYLES = {
    "CINEMATIC": "cinematic hero/editorial shots, dramatic lighting",
    "HDR": "interior/architectural, enhanced dynamic range",
    "FILM": "exterior/street photography, film stock qualities",
    "STOCK_PHOTO": "commercial, versatile photographic style",
}

# Schedulers
SCHEDULERS = [
    "KLMS", "EULER_ANCESTRAL_DISCRETE", "EULER_DISCRETE",
    "DDIM", "DPM_SOLVER", "PNDM", "LEONARDO",
]

# ControlNet preprocessor IDs for Phoenix
CONTROLNET_IDS = {
    "style_reference_phoenix": 166,
    "character_reference_phoenix": 397,
    "content_reference_phoenix": 364,
}


# ---------------------------------------------------------------------------
# LeonardoPrompt — the final output
# ---------------------------------------------------------------------------

@dataclass
class LeonardoPrompt:
    """
    Complete Leonardo AI generation request.
    Ready to be sent directly to the API.
    """

    # ── Core ──────────────────────────────────────────────────────
    prompt: str = ""
    negative_prompt: str = ""

    # ── Model ─────────────────────────────────────────────────────
    model_id: str = ""
    model_name: str = ""

    # ── Dimensions ────────────────────────────────────────────────
    width: int = 1472
    height: int = 832
    num_images: int = 2

    # ── Generation parameters ─────────────────────────────────────
    guidance_scale: float = 7.0
    num_inference_steps: int = 30
    scheduler: str = "EULER_DISCRETE"
    seed: Optional[int] = None

    # ── Style ─────────────────────────────────────────────────────
    preset_style: Optional[str] = None
    style_uuid: Optional[str] = None

    # ── Alchemy / Ultra / Phoenix ─────────────────────────────────
    alchemy: bool = True
    ultra: bool = False
    contrast: Optional[float] = None       # Phoenix: 3, 3.5, 4
    enhance_prompt: bool = False
    enhance_prompt_instruction: Optional[str] = None

    # ── PhotoReal ─────────────────────────────────────────────────
    photo_real: bool = False
    photo_real_version: Optional[str] = None
    photo_real_strength: Optional[float] = None

    # ── Image guidance ────────────────────────────────────────────
    init_image_id: Optional[str] = None
    init_strength: Optional[float] = None
    controlnets: Optional[List[Dict[str, Any]]] = None

    # ── Advanced ──────────────────────────────────────────────────
    transparency: str = "disabled"
    tiling: bool = False
    public: bool = False

    # ── Pipeline metadata (not sent to API) ───────────────────────
    page_id: str = ""
    decision_rationale: str = ""
    prompt_layers: Dict[str, str] = field(default_factory=dict)

    def to_api_payload(self) -> Dict[str, Any]:
        """Convert to Leonardo API request body."""
        payload: Dict[str, Any] = {
            "prompt": self.prompt,
            "modelId": self.model_id,
            "width": self.width,
            "height": self.height,
            "num_images": self.num_images,
            "guidance_scale": self.guidance_scale,
            "scheduler": self.scheduler,
            "alchemy": self.alchemy,
            "public": self.public,
        }

        if self.negative_prompt:
            payload["negative_prompt"] = self.negative_prompt
        if self.seed is not None:
            payload["seed"] = self.seed
        if self.preset_style:
            payload["presetStyle"] = self.preset_style
        if self.style_uuid:
            payload["styleUUID"] = self.style_uuid
        if self.ultra:
            payload["ultra"] = True
            payload.pop("alchemy", None)  # ultra is incompatible with alchemy
        if self.contrast is not None:
            payload["contrast"] = self.contrast
        if self.enhance_prompt:
            payload["enhancePrompt"] = True
            if self.enhance_prompt_instruction:
                payload["enhancePromptInstruction"] = self.enhance_prompt_instruction
        if self.photo_real:
            payload["photoReal"] = True
            if self.photo_real_version:
                payload["photoRealVersion"] = self.photo_real_version
            if self.photo_real_strength:
                payload["photoRealStrength"] = self.photo_real_strength
        if self.init_image_id:
            payload["init_image_id"] = self.init_image_id
            if self.init_strength is not None:
                payload["init_strength"] = self.init_strength
        if self.controlnets:
            payload["controlnets"] = self.controlnets
        if self.transparency != "disabled":
            payload["transparency"] = self.transparency
        if self.tiling:
            payload["tiling"] = True
        if self.num_inference_steps != 30:
            payload["num_inference_steps"] = self.num_inference_steps

        return payload


# ---------------------------------------------------------------------------
# Image type → model selection
# ---------------------------------------------------------------------------

IMAGE_TYPE_MODEL_MAP = {
    # PhotoReal V2 + Kino XL for photorealistic construction content
    ImageType.EDITORIAL_HERO: "kino_xl",
    ImageType.FEATURE_IMAGE: "kino_xl",
    ImageType.ENVIRONMENTAL_CONTEXT: "kino_xl",
    ImageType.ARCHITECTURAL_SCENE: "kino_xl",
    ImageType.PRODUCT_RENDER: "kino_xl",

    # PhotoReal V2 + Vision XL for conceptual but photographic
    ImageType.CONCEPTUAL_ILLUSTRATION: "vision_xl",

    # Phoenix 1.0 for technical diagrams and illustrations
    ImageType.TECHNICAL_DIAGRAM: "phoenix_1_0",
    ImageType.PROCESS_VISUALIZATION: "phoenix_1_0",
    ImageType.COMPARISON_GRAPHIC: "phoenix_1_0",
    ImageType.ICONOGRAPHIC: "phoenix_1_0",
    ImageType.SYMBOLIC_ABSTRACT: "phoenix_1_0",
    ImageType.DATA_GRAPHIC: "phoenix_1_0",
}

# Image type → PhotoReal preset style selection
PHOTOREAL_PRESET_STYLE_MAP = {
    ImageType.EDITORIAL_HERO: "CINEMATIC",
    ImageType.FEATURE_IMAGE: "CINEMATIC",
    ImageType.ENVIRONMENTAL_CONTEXT: "FILM",
    ImageType.ARCHITECTURAL_SCENE: "HDR",
    ImageType.PRODUCT_RENDER: "STOCK_PHOTO",
    ImageType.CONCEPTUAL_ILLUSTRATION: "STOCK_PHOTO",
}

# Image type → style UUID selection for Phoenix illustrations
IMAGE_TYPE_STYLE_MAP = {
    ImageType.TECHNICAL_DIAGRAM: None,
    ImageType.PROCESS_VISUALIZATION: None,
    ImageType.COMPARISON_GRAPHIC: None,
    ImageType.ICONOGRAPHIC: "illustration",
    ImageType.SYMBOLIC_ABSTRACT: "illustration",
    ImageType.DATA_GRAPHIC: None,
}


# ---------------------------------------------------------------------------
# Composition → prompt fragments
# ---------------------------------------------------------------------------

COMPOSITION_PROMPTS = {
    CompositionApproach.CENTERED_SUBJECT: "centered composition, balanced framing",
    CompositionApproach.RULE_OF_THIRDS: "rule of thirds, off-center focal point",
    CompositionApproach.SYMMETRICAL: "symmetrical composition, centered axis",
    CompositionApproach.LAYERED_DEPTH: "layered depth with foreground, midground, background",
    CompositionApproach.BIRD_EYE: "bird's eye view, top-down perspective",
    CompositionApproach.ISOMETRIC: "isometric view, 30-degree angle, technical perspective",
    CompositionApproach.CROSS_SECTION: "cross-section view, cutaway illustration",
    CompositionApproach.FLAT_LAY: "flat lay composition, arranged from above",
    CompositionApproach.WIDE_PANORAMIC: "wide panoramic, expansive horizontal framing",
    CompositionApproach.CLOSE_UP_DETAIL: "close-up detail shot, macro-level focus",
}


# ---------------------------------------------------------------------------
# Quality tags (rotating for photorealistic prompts)
# ---------------------------------------------------------------------------

QUALITY_TAGS = [
    "Award-winning architectural photography",
    "Professional real estate photography",
    "Magazine-quality interior photography",
    "Editorial construction photography",
    "Premium residential photography",
]

# Film stock references (use in PhotoReal prompts)
FILM_STOCK_REFERENCES = [
    "shot on Kodak Portra 400",
    "shot on Fujifilm Pro 400H",
    "shot on Kodak Ektar 100",
    "shot on Ilford HP5 Plus",
]

# Camera + lens references
CAMERA_LENS_REFERENCES = [
    "Canon EOS R5 with 16mm ultra-wide lens",
    "Sony A7R V with 24mm lens",
    "Canon EOS R5 with Canon 16mm tilt-shift lens",
    "Sony A7R V with 35mm lens",
    "Hasselblad with 50mm Zeiss lens",
]


# ---------------------------------------------------------------------------
# Service vocabulary (dynamic prompt building, not static templates)
# ---------------------------------------------------------------------------

SERVICE_VOCABULARY = {
    "loft": {
        "subjects": [
            "completed loft conversion",
            "dormer loft bedroom",
            "mansard loft with Juliet balcony",
            "loft conversion staircase",
            "en-suite bathroom in loft space",
        ],
        "materials": [
            "exposed timber rafters",
            "Velux skylights",
            "engineered oak flooring",
            "plastered walls",
            "built-in wardrobes under eaves",
            "white painted internal walls",
        ],
        "settings": [
            "Victorian terraced house",
            "Edwardian semi-detached",
            "period London townhouse",
            "London residential property",
        ],
        "details": [
            "dormer window",
            "recessed LED lighting",
            "en-suite bathroom",
            "built-in storage",
            "soft-close hinges",
            "contemporary pendant lighting",
        ],
        "lighting": [
            "natural skylight illumination",
            "warm afternoon light through dormers",
            "soft diffused daylight",
            "golden hour sunlight",
        ],
    },
    "extension": {
        "subjects": [
            "completed rear extension",
            "side-return extension",
            "wraparound extension",
            "two-storey rear extension",
            "single-storey extension with rooflight",
        ],
        "materials": [
            "bi-fold glass doors",
            "Crittal-style steel-framed glazing",
            "polished concrete floor",
            "flat roof with rooflight",
            "bespoke cabinetry",
            "marble worktops",
        ],
        "settings": [
            "Victorian terraced house",
            "London semi-detached",
            "period London property",
            "contemporary garden setting",
        ],
        "details": [
            "full-width bi-fold doors",
            "integrated appliances",
            "breakfast bar",
            "feature window",
            "underfloor heating",
            "recessed niche lighting",
        ],
        "lighting": [
            "evening golden hour light",
            "warm natural daylight",
            "bright overcast conditions",
            "soft diffused interior light",
        ],
    },
    "basement": {
        "subjects": [
            "completed basement conversion",
            "basement excavation in progress",
            "basement home cinema",
            "basement gym and wellness space",
            "basement living area with lightwell",
        ],
        "materials": [
            "engineered oak flooring",
            "underfloor heating",
            "acoustic fabric wall panels",
            "recessed LED lighting",
            "concrete underpinning",
            "waterproofing membrane",
        ],
        "settings": [
            "London Victorian terraced house",
            "London townhouse",
            "heritage property",
            "contemporary London home",
        ],
        "details": [
            "lightwell with natural light",
            "coffered ceiling",
            "built-in shelving",
            "tiered seating",
            "media wall",
            "structural support",
        ],
        "lighting": [
            "natural skylight from lightwell",
            "ambient LED strip lighting",
            "dramatic accent lighting",
            "bright even illumination",
        ],
    },
    "kitchen": {
        "subjects": [
            "luxury kitchen in extension",
            "Shaker-style kitchen",
            "contemporary kitchen installation",
            "bespoke kitchen detail",
            "family kitchen lifestyle shot",
        ],
        "materials": [
            "marble island with waterfall edge",
            "handleless cabinets in matt navy",
            "Carrara marble worktops",
            "polished concrete floor",
            "hand-painted sage green cabinetry",
            "integrated wine cooler",
        ],
        "settings": [
            "open-plan kitchen-diner extension",
            "Victorian side-return",
            "contemporary residential kitchen",
        ],
        "details": [
            "marble island with waterfall edge",
            "pendant cluster lighting",
            "soft-close mechanism",
            "Belfast sink",
            "Aga range cooker",
            "integrated LED under-cabinet lighting",
        ],
        "lighting": [
            "morning light flooding through glass",
            "warm natural daylight",
            "golden hour kitchen light",
            "under-cabinet task lighting",
        ],
    },
    "bathroom": {
        "subjects": [
            "luxury ensuite in loft conversion",
            "renovated family bathroom",
            "contemporary wet room",
            "walk-in rainfall shower",
            "freestanding bathtub detail",
        ],
        "materials": [
            "large-format marble-effect porcelain tiles",
            "frameless glass screen",
            "freestanding bathtub",
            "heated towel rail",
            "floating vanity unit",
            "metro wall tiles with dark grout",
        ],
        "settings": [
            "loft conversion bathroom",
            "Victorian London bathroom",
            "basement wet room",
            "contemporary ensuite",
        ],
        "details": [
            "rainfall shower head",
            "backlit LED mirror",
            "niche with accent lighting",
            "underfloor heating",
            "brass fixtures",
            "Velux skylight",
        ],
        "lighting": [
            "natural skylight illumination",
            "soft natural light from window",
            "recessed niche accent lighting",
            "clean bright artificial lighting",
        ],
    },
    "joinery": {
        "subjects": [
            "bespoke fitted wardrobes",
            "bookshelf and media unit",
            "joinery craftsmanship",
            "under-stairs storage solution",
            "bespoke kitchen dresser",
        ],
        "materials": [
            "hand-painted finish",
            "natural timber",
            "adjustable shelves",
            "brass knobs",
            "soft-close hinges",
            "oak panels",
        ],
        "settings": [
            "loft conversion master bedroom",
            "Victorian fireplace alcove",
            "workshop craftsmanship setting",
            "under-stairs space",
        ],
        "details": [
            "internal LED lighting",
            "dovetail joint detail",
            "concealed cable management",
            "pull-out drawers",
            "coat hooks",
            "shoe rack",
        ],
        "lighting": [
            "natural daylight",
            "warm workshop lighting",
            "internal LED illumination",
            "bright even light",
        ],
    },
    "new-build": {
        "subjects": [
            "completed new-build property",
            "contemporary new-home interior",
            "new-build exterior shot",
            "self-build project completion",
            "new-build living space",
        ],
        "materials": [
            "contemporary finishes",
            "polished concrete floors",
            "architectural glass",
            "modern cabinetry",
            "contemporary materials palette",
        ],
        "settings": [
            "contemporary residential property",
            "London new-build development",
            "ground-up construction site",
        ],
        "details": [
            "contemporary design features",
            "integrated smart home technology",
            "open-plan layouts",
            "floor-to-ceiling glazing",
        ],
        "lighting": [
            "natural daylight",
            "contemporary lighting design",
            "integrated accent lighting",
        ],
    },
    "garage": {
        "subjects": [
            "garage conversion to home office",
            "garage transformation",
            "garage studio conversion",
            "converted garage living space",
        ],
        "materials": [
            "glass doors replacing garage door",
            "polished concrete floor",
            "integrated desk",
            "built-in bookshelves",
        ],
        "settings": [
            "residential courtyard",
            "garage-to-home-office conversion",
            "contemporary home studio",
        ],
        "details": [
            "full-height glass doors",
            "underfloor heating",
            "workspace cabinetry",
            "ambient lighting",
        ],
        "lighting": [
            "natural daylight flooding in",
            "bright even illumination",
            "task lighting for workspace",
        ],
    },
    "commercial": {
        "subjects": [
            "office fit-out completion",
            "retail fit-out installation",
            "commercial kitchen setup",
            "restaurant interior design",
        ],
        "materials": [
            "commercial finishes",
            "polished concrete floors",
            "feature wall cladding",
            "steel structural elements",
        ],
        "settings": [
            "commercial London property",
            "office space interior",
            "retail storefront",
        ],
        "details": [
            "commercial lighting",
            "signage systems",
            "workspace layout",
            "wayfinding design",
        ],
        "lighting": [
            "professional commercial lighting",
            "bright even illumination",
            "accent feature lighting",
        ],
    },
    "period-property": {
        "subjects": [
            "period property renovation",
            "Victorian house refurbishment",
            "Georgian property interior",
            "heritage building restoration",
        ],
        "materials": [
            "original period features",
            "restored sash windows",
            "heritage plasterwork",
            "period-appropriate materials",
        ],
        "settings": [
            "Victorian London townhouse",
            "Edwardian property",
            "Georgian period home",
            "listed building",
        ],
        "details": [
            "ornate coving restoration",
            "original fireplaces",
            "sash windows",
            "period cornicing",
            "heritage features",
        ],
        "lighting": [
            "soft natural light from period windows",
            "warm afternoon light",
            "period-appropriate lighting design",
        ],
    },
    "structural": {
        "subjects": [
            "structural steel installation",
            "party wall works",
            "RSJ beam installation",
            "load-bearing wall removal",
        ],
        "materials": [
            "structural steel beam",
            "temporary support props",
            "concrete underpinning",
            "RSJ sections",
        ],
        "settings": [
            "construction site",
            "residential property interior",
            "heritage property",
        ],
        "details": [
            "structural support visible",
            "temporary props",
            "engineering documentation",
        ],
        "lighting": [
            "construction site lighting",
            "natural daylight",
            "task lighting",
        ],
    },
    "planning": {
        "subjects": [
            "planning approval visualization",
            "building regulation drawings",
            "architectural concept design",
            "planning permission success",
        ],
        "materials": [
            "architectural drawings",
            "visualization renders",
            "planning documentation",
        ],
        "settings": [
            "residential property setting",
            "proposed development view",
        ],
        "details": [
            "architectural accuracy",
            "regulatory compliance visual",
            "design concept clarity",
        ],
        "lighting": [
            "clear professional visualization",
            "architectural daylight simulation",
        ],
    },
    "refurbishment": {
        "subjects": [
            "whole-house refurbishment completion",
            "renovation before-after",
            "property transformation",
            "full house renovation",
        ],
        "materials": [
            "complete interior refresh",
            "contemporary finishes",
            "upgraded systems",
        ],
        "settings": [
            "period London home",
            "residential property",
        ],
        "details": [
            "comprehensive renovation",
            "systems upgrades",
            "contemporary finishes",
        ],
        "lighting": [
            "natural daylight",
            "updated lighting design",
            "contemporary illumination",
        ],
    },
    "london": {
        "subjects": [
            "London residential property",
            "Central London home",
            "London townhouse",
        ],
        "materials": [
            "period materials",
            "contemporary finishes",
        ],
        "settings": [
            "London property setting",
            "urban garden context",
            "London rooftops view",
        ],
        "details": [
            "London architectural context",
            "urban garden design",
        ],
        "lighting": [
            "London daylight",
            "natural urban light",
        ],
    },
    "blog": {
        "subjects": [
            "construction project documentation",
            "residential design showcase",
            "improvement before-after",
        ],
        "materials": [],
        "settings": [],
        "details": [],
        "lighting": ["natural daylight"],
    },
    "about": {
        "subjects": [
            "company workspace environment",
            "team collaboration space",
            "professional office setting",
        ],
        "materials": [],
        "settings": [],
        "details": [],
        "lighting": ["natural daylight", "professional workspace lighting"],
    },
}


# ---------------------------------------------------------------------------
# PromptBuilder
# ---------------------------------------------------------------------------

class PromptBuilder:
    """
    Assembles dynamic, multi-layer prompts for Leonardo AI.

    Each prompt is built from 8 layers, producing a unique prompt
    tailored to the page context while conforming to brand constraints.
    """

    def build(
        self,
        page_understanding: PageUnderstanding,
        intent_profile: IntentProfile,
        image_decision: ImageDecision,
        style_policy: Optional[StylePolicy] = None,
        style_reference_image_id: Optional[str] = None,
    ) -> LeonardoPrompt:
        """
        Build a complete Leonardo AI prompt from all context layers.

        Returns a LeonardoPrompt ready to be sent to the API.
        """
        pu = page_understanding
        ip = intent_profile
        dec = image_decision
        layers: Dict[str, str] = {}

        # ── Layer 1: Page understanding ───────────────────────────
        layers["page_understanding"] = self._build_page_layer(pu)

        # ── Layer 2: Intent ───────────────────────────────────────
        layers["intent"] = self._build_intent_layer(ip, dec)

        # ── Layer 3: Brand/style ──────────────────────────────────
        layers["brand_style"] = self._build_brand_layer(style_policy, pu.topic_cluster)

        # ── Layer 4: Image-type decision ──────────────────────────
        layers["image_type"] = self._build_image_type_layer(dec)

        # ── Layer 5: Composition ──────────────────────────────────
        layers["composition"] = self._build_composition_layer(dec)

        # ── Layer 6: Semantic constraints ─────────────────────────
        layers["semantic"] = self._build_semantic_layer(dec, pu)

        # ── Layer 7: Compliance ───────────────────────────────────
        layers["compliance"] = self._build_compliance_layer(pu, dec)

        # ── Assemble positive prompt ──────────────────────────────
        positive_prompt = self._assemble_positive_prompt(layers, dec, pu)

        # ── Assemble negative prompt ──────────────────────────────
        negative_prompt = self._assemble_negative_prompt()

        # ── Select model ──────────────────────────────────────────
        model_key = IMAGE_TYPE_MODEL_MAP.get(dec.image_type, "phoenix_1_0")
        model = LEONARDO_MODELS[model_key]

        # ── Determine if this is PhotoReal or Phoenix ──────────────
        is_photoreal = model_key in ("kino_xl", "vision_xl")

        # ── Configure parameters based on model type ──────────────
        if is_photoreal:
            # PhotoReal V2 configuration
            preset_style = PHOTOREAL_PRESET_STYLE_MAP.get(dec.image_type, "STOCK_PHOTO")
            guidance_scale = 7.0  # PhotoReal V2 works better with 7 vs 8
            style_uuid = None
            contrast = None
            alchemy = True
            num_images = 1  # PhotoReal V2 with alchemy max 1 image per request
        else:
            # Phoenix configuration
            preset_style = "CINEMATIC"
            guidance_scale = 8.0
            style_uuid = STYLE_UUIDS.get(IMAGE_TYPE_STYLE_MAP.get(dec.image_type))
            contrast = self._get_phoenix_contrast(dec)
            alchemy = True
            num_images = 2  # Phoenix with alchemy supports up to 2

        # ── Build ControlNet for style reference (Phoenix only) ────
        controlnets = None
        if style_reference_image_id and not is_photoreal:
            controlnets = [{
                "initImageId": style_reference_image_id,
                "initImageType": "UPLOADED",
                "preprocessorId": CONTROLNET_IDS["style_reference_phoenix"],
                "strengthType": "Mid",
            }]

        # ── Construct the LeonardoPrompt ──────────────────────────
        prompt = LeonardoPrompt(
            prompt=positive_prompt,
            negative_prompt=negative_prompt,
            model_id=model["id"],
            model_name=model["name"],
            width=dec.width,
            height=dec.height,
            num_images=num_images,
            guidance_scale=guidance_scale,
            num_inference_steps=30,
            scheduler="EULER_DISCRETE",
            preset_style=preset_style,
            style_uuid=style_uuid,
            alchemy=alchemy,
            ultra=False,
            contrast=contrast,
            enhance_prompt=False,
            enhance_prompt_instruction=None,
            photo_real=is_photoreal,
            photo_real_version="v2" if is_photoreal else None,
            controlnets=controlnets,
            page_id=pu.page_id,
            decision_rationale=dec.decision_rationale,
            prompt_layers=layers,
        )

        logger.info(
            "PromptBuilder: model=%s, photoreal=%s, preset=%s, guidance=%.1f, prompt_length=%d",
            model["name"],
            is_photoreal,
            preset_style,
            guidance_scale,
            len(positive_prompt),
        )

        return prompt

    # ══════════════════════════════════════════════════════════════
    # Helper methods
    # ══════════════════════════════════════════════════════════════

    def _get_phoenix_contrast(self, dec: ImageDecision) -> float:
        """Determine contrast value for Phoenix based on image type."""
        if dec.image_type in (ImageType.TECHNICAL_DIAGRAM, ImageType.PRODUCT_RENDER, ImageType.ARCHITECTURAL_SCENE):
            return 4.0
        elif dec.image_type in (ImageType.CONCEPTUAL_ILLUSTRATION, ImageType.SYMBOLIC_ABSTRACT):
            return 3.5
        else:
            return 3.5

    # ══════════════════════════════════════════════════════════════
    # Layer builders
    # ══════════════════════════════════════════════════════════════

    def _build_page_layer(self, pu: PageUnderstanding) -> str:
        """Layer 1: What the article is actually about."""
        parts = [pu.primary_subject]
        if pu.key_themes:
            parts.append(f"themes of {', '.join(pu.key_themes[:3])}")
        if pu.primary_subject_category != "general":
            parts.append(f"in the {pu.primary_subject_category} domain")
        return ", ".join(parts)

    def _build_intent_layer(self, ip: IntentProfile, dec: ImageDecision) -> str:
        """Layer 2: Why the user views this page and what visual supports that."""
        intent_visual_map = {
            "learn": "educational, clear, illuminating",
            "evaluate": "comparative, balanced, informative",
            "execute": "practical, step-oriented, guiding",
            "discover": "inviting, explorable, engaging",
            "purchase": "premium, confident, trustworthy",
            "reference": "precise, functional, clean",
            "validate": "credible, evidence-based, authoritative",
        }
        visual_quality = intent_visual_map.get(ip.primary_user_goal.value, "professional")
        return f"{visual_quality}, {dec.atmosphere}"

    def _build_brand_layer(self, policy: Optional[StylePolicy], category: str) -> str:
        """Layer 3: Brand/style constraints."""
        if not policy:
            return "professional, clean, modern aesthetic"

        constraints = policy.to_prompt_constraints(category)
        parts = []
        if constraints.get("illustration_style"):
            parts.append(constraints["illustration_style"])
        if constraints.get("mood"):
            parts.append(constraints["mood"])
        if constraints.get("lighting"):
            parts.append(constraints["lighting"])
        return " ".join(parts)

    def _build_image_type_layer(self, dec: ImageDecision) -> str:
        """Layer 4: What kind of illustration to create."""
        type_descriptions = {
            ImageType.CONCEPTUAL_ILLUSTRATION: "conceptual editorial photography",
            ImageType.TECHNICAL_DIAGRAM: "precise technical diagram or blueprint-style illustration",
            ImageType.PRODUCT_RENDER: "clean professional product photography",
            ImageType.EDITORIAL_HERO: "editorial hero photography for a feature article",
            ImageType.FEATURE_IMAGE: "feature image that sets the visual context",
            ImageType.PROCESS_VISUALIZATION: "process flow or step-by-step visualization",
            ImageType.COMPARISON_GRAPHIC: "comparison or side-by-side visualization",
            ImageType.ICONOGRAPHIC: "clean iconographic or symbolic graphic",
            ImageType.SYMBOLIC_ABSTRACT: "abstract symbolic illustration representing a concept",
            ImageType.ENVIRONMENTAL_CONTEXT: "environmental or contextual photograph",
            ImageType.DATA_GRAPHIC: "data-inspired or infographic-style graphic",
            ImageType.ARCHITECTURAL_SCENE: "architectural or structural photograph",
        }
        return type_descriptions.get(dec.image_type, "professional photograph")

    def _build_composition_layer(self, dec: ImageDecision) -> str:
        """Layer 5: Composition and framing."""
        return COMPOSITION_PROMPTS.get(
            dec.composition,
            "balanced composition, clear visual hierarchy"
        )

    def _build_semantic_layer(self, dec: ImageDecision, pu: PageUnderstanding) -> str:
        """Layer 6: What must be included semantically."""
        parts = []
        if dec.focal_subject:
            parts.append(f"depicting {dec.focal_subject}")
        if dec.supporting_elements:
            parts.append(f"with elements of {', '.join(dec.supporting_elements[:3])}")
        if pu.dominant_imagery_words:
            parts.append(f"visual qualities: {', '.join(pu.dominant_imagery_words[:5])}")
        return ", ".join(parts) if parts else ""

    def _build_compliance_layer(self, pu: PageUnderstanding, dec: ImageDecision) -> str:
        """Layer 7: Compliance constraints woven into the prompt."""
        parts = []
        if dec.abstraction_level in ("high", "fully_abstract"):
            parts.append("no identifiable real people or brands")
        parts.append("no text or typography in the image")
        parts.append("production-ready quality, no artifacts")
        return ", ".join(parts)

    # ══════════════════════════════════════════════════════════════
    # Prompt assembly
    # ══════════════════════════════════════════════════════════════

    def _assemble_positive_prompt(
        self,
        layers: Dict[str, str],
        dec: ImageDecision,
        pu: PageUnderstanding,
    ) -> str:
        """
        Assemble a photographic or illustration prompt (40-75 words).

        For PhotoReal V2:
        [Quality tag], [Subject], [Materials/textures], [Lighting], [Camera + film stock], [Composition]

        For Phoenix illustrations:
        [Image type description], [semantic], [composition], [compliance]
        """
        url_lower = (pu.url or '').lower()
        content_lower = (pu.primary_subject or '').lower() + ' ' + ' '.join(pu.key_themes[:5] if pu.key_themes else []).lower()

        # Detect service and page type
        service = self._detect_redbuilders_service(url_lower, content_lower)
        page_type = self._detect_page_type(url_lower)

        # Determine if this is a PhotoReal image type
        model_key = IMAGE_TYPE_MODEL_MAP.get(dec.image_type, "phoenix_1_0")
        is_photoreal = model_key in ("kino_xl", "vision_xl")

        if is_photoreal:
            # Build dynamic PhotoReal prompt (40-75 words)
            prompt = self._build_photoreal_prompt(dec, pu, service, page_type)
        else:
            # Build Phoenix illustration prompt
            prompt = self._build_phoenix_prompt(layers, dec, pu)

        # Safety: trim to 100 words max for PhotoReal, allow up to 150 for Phoenix
        max_words = 100 if is_photoreal else 150
        words = prompt.split()
        if len(words) > max_words:
            prompt = " ".join(words[:max_words])

        return prompt

    def _assemble_negative_prompt(self) -> str:
        """
        Negative prompt for both PhotoReal V2 and Phoenix.
        Concise, under 25 items. Focus on preventing AI artifacts.
        Do NOT exclude people/faces — construction sites need workers.
        """
        return (
            "text, words, letters, typography, watermark, logo, signature, "
            "blurry, low quality, pixelated, distorted, deformed, ugly, "
            "cartoon, clipart, anime, comic style, "
            "oversaturated, obvious AI artifacts, plastic texture, "
            "render artifacts, extra limbs, duplicate elements"
        )

    # ══════════════════════════════════════════════════════════════
    # PhotoReal V2 prompt building
    # ══════════════════════════════════════════════════════════════

    def _build_photoreal_prompt(
        self,
        dec: ImageDecision,
        pu: PageUnderstanding,
        service: str,
        page_type: str,
    ) -> str:
        """
        Build a PhotoReal V2 prompt (40-75 words).

        Structure:
        [Quality tag], [Subject in setting], [Material details],
        [Additional details], [Lighting], [Camera + film stock], [Composition]

        Uses DIFFERENT hash seeds per dimension so selections vary independently.
        """
        import hashlib

        seed_base = (pu.page_id or pu.primary_subject or pu.url or "default")

        def _pick(items: list, salt: str) -> str:
            """Deterministic pick using salted hash."""
            h = hashlib.md5(f"{seed_base}:{salt}".encode()).hexdigest()
            return items[int(h[:8], 16) % len(items)]

        def _pick_n(items: list, n: int, salt: str) -> list:
            """Deterministic pick of N unique items using salted hash."""
            if not items or n <= 0:
                return []
            h = int(hashlib.md5(f"{seed_base}:{salt}".encode()).hexdigest()[:8], 16)
            start = h % len(items)
            result = []
            for i in range(min(n, len(items))):
                result.append(items[(start + i) % len(items)])
            return result

        # ── Quality tag ───────────────────────────────────────────
        quality_tag = _pick(QUALITY_TAGS, "quality")

        # ── Film stock (exclude B&W for color photography) ────────
        color_film_stocks = [f for f in FILM_STOCK_REFERENCES if "HP5" not in f and "Tri-X" not in f]
        film_stock = _pick(color_film_stocks, "film")

        # ── Camera + lens ─────────────────────────────────────────
        camera_lens = _pick(CAMERA_LENS_REFERENCES, "camera")

        # ── Service vocabulary ────────────────────────────────────
        vocab = SERVICE_VOCABULARY.get(service, {})
        if not vocab or not vocab.get("subjects"):
            vocab = SERVICE_VOCABULARY.get("extension", {})  # safe fallback

        # Subject + setting combined for richer description
        subject = _pick(vocab.get("subjects", ["residential property"]), "subject")
        setting = _pick(vocab.get("settings", ["London residential property"]), "setting")

        # 2-3 materials for texture richness
        materials = _pick_n(vocab.get("materials", []), 2, "materials")
        material_phrase = ", ".join(materials) if materials else ""

        # 1-2 specific details for authenticity
        details = _pick_n(vocab.get("details", []), 2, "details")
        detail_phrase = ", ".join(details) if details else ""

        # Lighting
        lighting = _pick(vocab.get("lighting", ["natural daylight"]), "lighting")

        # Composition
        composition = COMPOSITION_PROMPTS.get(dec.composition, "balanced composition")

        # ── Assemble (target 45-70 words) ─────────────────────────
        parts = [quality_tag]
        parts.append(f"{subject} in a {setting}")
        if material_phrase:
            parts.append(material_phrase)
        if detail_phrase:
            parts.append(detail_phrase)
        parts.append(lighting)
        parts.append(f"{camera_lens}, {film_stock}")
        parts.append(composition)

        prompt = ", ".join(parts)

        return prompt

    def _build_phoenix_prompt(
        self,
        layers: Dict[str, str],
        dec: ImageDecision,
        pu: PageUnderstanding,
    ) -> str:
        """
        Build a Phoenix illustration prompt from layers.
        """
        parts = [
            layers.get("image_type", "professional illustration"),
            layers.get("semantic", ""),
            layers.get("composition", ""),
            layers.get("compliance", "no text, no watermarks"),
        ]
        return ", ".join([p for p in parts if p])

    # ══════════════════════════════════════════════════════════════
    # Red.Builders service and page detection
    # ══════════════════════════════════════════════════════════════

    def _detect_redbuilders_service(self, url_lower: str, content_lower: str) -> str:
        """
        Detect which Red.Builders service a page is about.

        Returns one of: loft, extension, basement, kitchen, bathroom,
        joinery, new-build, garage, commercial, period-property,
        structural, planning, refurbishment, london, general.
        """
        url_service_map = {
            'loft': ['loft', 'dormer', 'mansard', 'hip-to-gable', 'roofline'],
            'extension': ['extension', 'rear-extension', 'side-return', 'wraparound',
                          'single-storey', 'two-storey', 'double-storey'],
            'basement': ['basement', 'cellar', 'underpinning', 'tanking', 'lightwell'],
            'kitchen': ['kitchen', 'kitchen-extension', 'open-plan-kitchen'],
            'bathroom': ['bathroom', 'ensuite', 'en-suite', 'wet-room', 'wetroom', 'shower-room'],
            'joinery': ['joinery', 'carpentry', 'bespoke-furniture', 'fitted-wardrobe',
                        'bookshelf', 'cabinet', 'woodwork'],
            'new-build': ['new-build', 'new-home', 'self-build', 'ground-up'],
            'garage': ['garage-conversion', 'garage'],
            'commercial': ['commercial', 'office-fitout', 'retail-fitout', 'restaurant',
                           'shop-fit', 'commercial-fit'],
            'period-property': ['period-property', 'victorian', 'edwardian', 'georgian',
                                'heritage', 'listed-building', 'conservation'],
            'structural': ['structural', 'party-wall', 'rsj', 'steel-beam', 'load-bearing'],
            'planning': ['planning', 'planning-permission', 'permitted-development',
                         'building-regulations', 'building-control', 'architect'],
            'refurbishment': ['refurbishment', 'renovation', 'whole-house', 'full-refurb'],
            'london': ['london', 'south-london', 'north-london', 'east-london',
                       'west-london', 'central-london'],
        }

        # Check URL first
        for service, slugs in url_service_map.items():
            for slug in slugs:
                if slug in url_lower:
                    return service

        # Check content keywords
        content_service_map = {
            'loft': ['loft conversion', 'dormer window', 'mansard', 'loft room'],
            'extension': ['house extension', 'rear extension', 'side return'],
            'basement': ['basement conversion', 'cellar conversion', 'basement dig'],
            'kitchen': ['kitchen design', 'kitchen fitting', 'kitchen installation'],
            'bathroom': ['bathroom renovation', 'bathroom fitting', 'ensuite'],
            'joinery': ['bespoke joinery', 'fitted wardrobes', 'carpentry'],
            'new-build': ['new build', 'ground-up construction'],
            'garage': ['garage conversion'],
            'commercial': ['commercial fit-out', 'office fit-out', 'retail fit'],
            'period-property': ['period property', 'victorian house', 'edwardian home'],
            'structural': ['structural works', 'party wall', 'steel beam', 'rsj'],
            'planning': ['planning permission', 'building regulations'],
            'refurbishment': ['house refurbishment', 'full renovation'],
        }

        for service, keywords in content_service_map.items():
            for kw in keywords:
                if kw in content_lower:
                    return service

        return 'general'

    def _detect_page_type(self, url_lower: str) -> str:
        """
        Detect page type (service, blog, case-study, guide, about, location).
        """
        if '/blog' in url_lower or '/news' in url_lower or '/article' in url_lower or '/insight' in url_lower:
            return 'blog'
        elif '/case' in url_lower or '/project' in url_lower or '/portfolio' in url_lower:
            return 'case-study'
        elif '/guide' in url_lower or '/how-to' in url_lower or '/faq' in url_lower:
            return 'guide'
        elif '/about' in url_lower or '/team' in url_lower or '/contact' in url_lower:
            return 'about'
        elif '/area' in url_lower or '/location' in url_lower:
            return 'location'
        else:
            return 'service'

    def _sanitize_subject_for_prompt(self, subject: str) -> str:
        """
        Remove problematic content from a subject string for use in prompts.
        Removes addresses, specific names, brands.
        """
        # This is a placeholder — extend based on actual patterns found
        return subject
