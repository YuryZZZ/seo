"""
Leonardo AI Python SDK

A comprehensive client library for Leonardo.ai image generation API.
"""

from .client import LeonardoClient
from .models import (
    ImageGenerationRequest,
    GeneratedImage,
    GenerationResult,
    ModelInfo,
    PresetInfo,
    StyleInfo,
    VariationRequest,
    UpscaleRequest,
    TextureRequest,
    CanvasRequest,
    CanvasInit,
    SEOImageConfig,
    ImageFormat,
    ImageQuality,
    ModelType,
)
from .errors import (
    LeonardoError,
    AuthenticationError,
    RateLimitError,
    APIError,
    ValidationError,
)
from .rate_limiter import RateLimiter, rate_limit
from .presets import (
    SEO_PRESETS,
    BLOG_POST_PRESET,
    PRODUCT_IMAGE_PRESET,
    HERO_BANNER_PRESET,
    SOCIAL_MEDIA_PRESET,
    INFOGRAPHIC_PRESET,
    get_preset_for_content_type,
)

__version__ = "0.1.0"
__author__ = "SEO/GEO Framework"

__all__ = [
    # Client
    "LeonardoClient",
    
    # Models
    "ImageGenerationRequest",
    "GeneratedImage",
    "GenerationResult",
    "ModelInfo",
    "PresetInfo",
    "StyleInfo",
    "VariationRequest",
    "UpscaleRequest",
    "TextureRequest",
    "CanvasRequest",
    "CanvasInit",
    "SEOImageConfig",
    
    # Enums
    "ImageFormat",
    "ImageQuality",
    "ModelType",
    
    # Errors
    "LeonardoError",
    "AuthenticationError",
    "RateLimitError",
    "APIError",
    "ValidationError",
    
    # Rate Limiting
    "RateLimiter",
    "rate_limit",
    
    # Presets
    "SEO_PRESETS",
    "BLOG_POST_PRESET",
    "PRODUCT_IMAGE_PRESET",
    "HERO_BANNER_PRESET",
    "SOCIAL_MEDIA_PRESET",
    "INFOGRAPHIC_PRESET",
    "get_preset_for_content_type",
]
