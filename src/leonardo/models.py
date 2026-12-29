"""
Leonardo AI API Data Models.

Type-safe dataclasses for API request/response handling.
"""

from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any
from enum import Enum


class ImageFormat(str, Enum):
    """Supported image output formats."""
    PNG = "PNG"
    JPG = "JPG"
    WEBP = "WEBP"


class ImageQuality(str, Enum):
    """Image generation quality levels."""
    STANDARD = "standard"
    PREMIUM = "premium"


class ModelType(str, Enum):
    """Leonardo AI model identifiers."""
    PHOENIX = "phoenix"
    LEONARDO = "leonardo"
    ALCHEMY = "alchemy"


@dataclass
class ImageGenerationRequest:
    """Request payload for image generation."""
    prompt: str
    model_id: Optional[str] = None
    negative_prompt: Optional[str] = None
    num_images: int = 1
    width: int = 512
    height: int = 512
    steps: int = 30
    guidance_scale: float = 7.0
    seed: Optional[int] = None
    scheduler: str = "LEONARDO"
    preset: Optional[str] = None
    public: bool = False
    alchemy: bool = False
    photo_real: bool = False
    ultra: bool = False
    style_uuid: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to API request dictionary."""
        payload = {
            "prompt": self.prompt,
            "num_images": self.num_images,
            "width": self.width,
            "height": self.height,
            "num_inference_steps": self.steps,
            "guidance_scale": self.guidance_scale,
            "scheduler": self.scheduler,
            "public": self.public,
        }
        if self.model_id:
            payload["model_id"] = self.model_id
        if self.negative_prompt:
            payload["negative_prompt"] = self.negative_prompt
        if self.seed is not None:
            payload["seed"] = self.seed
        if self.preset:
            payload["preset_style"] = self.preset
        if self.alchemy:
            payload["alchemy"] = self.alchemy
        if self.photo_real:
            payload["photo_real"] = self.photo_real
        if self.ultra:
            payload["ultra"] = self.ultra
        if self.style_uuid:
            payload["style_uuid"] = self.style_uuid
        return payload


@dataclass
class GeneratedImage:
    """A single generated image from Leonardo AI."""
    id: str
    url: str
    generated_at: str = ""
    status: str = "complete"
    width: int = 512
    height: int = 512
    nsfw: bool = False
    seed: Optional[int] = None
    num_tokens: Optional[int] = None
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "GeneratedImage":
        """Create from API response dictionary."""
        return cls(
            id=data.get("id", ""),
            url=data.get("url", ""),
            generated_at=data.get("generated_at", ""),
            status=data.get("status", "complete"),
            width=data.get("width", 512),
            height=data.get("height", 512),
            nsfw=data.get("nsfw", False),
            seed=data.get("seed"),
        )


@dataclass
class GenerationResult:
    """Result from image generation request."""
    generation_id: str
    status: str
    images: List[GeneratedImage] = field(default_factory=list)
    created_at: Optional[str] = None
    prompt: Optional[str] = None
    model_id: Optional[str] = None
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "GenerationResult":
        """Create from API response dictionary."""
        images = []
        if "images" in data:
            images = [GeneratedImage.from_dict(img) for img in data["images"]]
        
        return cls(
            generation_id=data.get("generation_id", data.get("id", "")),
            status=data.get("status", "pending"),
            images=images,
            created_at=data.get("created_at"),
            prompt=data.get("prompt"),
            model_id=data.get("model_id"),
        )


@dataclass
class ModelInfo:
    """Information about a Leonardo AI model."""
    id: str
    name: str
    description: Optional[str] = None
    type: Optional[str] = None
    public: bool = True
    created_at: Optional[str] = None
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ModelInfo":
        """Create from API response dictionary."""
        return cls(
            id=data.get("id", ""),
            name=data.get("name", ""),
            description=data.get("description"),
            type=data.get("type"),
            public=data.get("public", True),
            created_at=data.get("created_at"),
        )


@dataclass
class PresetInfo:
    """Information about a Leonardo preset."""
    id: str
    name: str
    description: Optional[str] = None
    settings: Dict[str, Any] = field(default_factory=dict)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PresetInfo":
        """Create from API response dictionary."""
        return cls(
            id=data.get("id", ""),
            name=data.get("name", ""),
            description=data.get("description"),
            settings=data.get("settings", {}),
        )


@dataclass
class StyleInfo:
    """Information about a Leonardo style."""
    uuid: str
    name: str
    description: Optional[str] = None
    thumbnail_url: Optional[str] = None
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StyleInfo":
        """Create from API response dictionary."""
        return cls(
            uuid=data.get("uuid", ""),
            name=data.get("name", ""),
            description=data.get("description"),
            thumbnail_url=data.get("thumbnail_url"),
        )


@dataclass
class VariationRequest:
    """Request for creating image variations."""
    source_image_id: str
    num_images: int = 1
    strength: float = 0.7
    prompt: Optional[str] = None
    negative_prompt: Optional[str] = None
    seed: Optional[int] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to API request dictionary."""
        payload = {
            "source_image_id": self.source_image_id,
            "num_images": self.num_images,
            "strength": self.strength,
        }
        if self.prompt:
            payload["prompt"] = self.prompt
        if self.negative_prompt:
            payload["negative_prompt"] = self.negative_prompt
        if self.seed is not None:
            payload["seed"] = self.seed
        return payload


@dataclass
class UpscaleRequest:
    """Request for upscaling an image."""
    source_image_id: str
    scale: float = 2.0
    creativity: float = 0.5
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to API request dictionary."""
        return {
            "source_image_id": self.source_image_id,
            "scale": self.scale,
            "creativity": self.creativity,
        }


@dataclass
class TextureRequest:
    """Request for texture generation."""
    source_image_id: str
    alchemy: bool = True
    high_contrast: bool = False
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to API request dictionary."""
        return {
            "source_image_id": self.source_image_id,
            "alchemy": self.alchemy,
            "high_contrast": self.high_contrast,
        }


@dataclass
class CanvasInit:
    """Canvas initialization parameters."""
    source_image_id: str
    mask_image_id: Optional[str] = None
    x: int = 0
    y: int = 0
    width: int = 512
    height: int = 512
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to API request dictionary."""
        payload = {
            "source_image_id": self.source_image_id,
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
        }
        if self.mask_image_id:
            payload["mask_image_id"] = self.mask_image_id
        return payload


@dataclass
class CanvasRequest:
    """Request for canvas-based editing."""
    prompt: str
    init: CanvasInit
    negative_prompt: Optional[str] = None
    steps: int = 30
    guidance_scale: float = 7.0
    seed: Optional[int] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to API request dictionary."""
        payload = {
            "prompt": self.prompt,
            "init": self.init.to_dict(),
            "num_inference_steps": self.steps,
            "guidance_scale": self.guidance_scale,
        }
        if self.negative_prompt:
            payload["negative_prompt"] = self.negative_prompt
        if self.seed is not None:
            payload["seed"] = self.seed
        return payload


@dataclass
class SEOImageConfig:
    """Configuration for SEO-optimized image generation."""
    title: str
    alt_text: str
    focus_keyword: str
    folder: str = "images"
    filename_slug: Optional[str] = None
    width: int = 1024
    height: int = 768
    style_preset: str = "professional_photo"
    add_text_overlay: bool = False
    brand_colors: Optional[List[str]] = None
    
    def generate_prompt(self) -> str:
        """Generate a prompt optimized for SEO context."""
        base_prompt = f"Professional {self.focus_keyword}"
        if self.add_text_overlay:
            base_prompt += f", with text overlay space for {self.title}"
        return base_prompt
    
    def generate_filename(self) -> str:
        """Generate SEO-friendly filename."""
        slug = self.filename_slug or self.title.lower().replace(" ", "-")
        slug = "".join(c for c in slug if c.isalnum() or c == "-").strip("-")
        return f"{self.folder}/{slug}.webp"


class APIVersion(str, Enum):
    """API version identifier."""
    V1 = "v1"
    V2 = "v2"


class GenerationStatus(str, Enum):
    """Image generation status."""
    PENDING = "PENDING"
    COMPLETE = "COMPLETE"
    FAILED = "FAILED"


@dataclass
class GenerationResponse:
    """Response payload for image generation."""
    generation_id: str
    status: GenerationStatus
    created_at: Optional[str] = None
    completed_at: Optional[str] = None
    generated_images: List[GeneratedImage] = field(default_factory=list)
    error_message: Optional[str] = None
    credits_used: Optional[int] = None


GenerationRequestV1 = ImageGenerationRequest
GenerationRequestV2 = ImageGenerationRequest
