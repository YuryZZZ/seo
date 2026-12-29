"""
Type definitions and data models for Leonardo AI API.
"""

from enum import Enum
from typing import Optional, List, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field, validator


class LeonardoModel(str, Enum):
    """Available Leonardo AI models."""
    
    LEONARDO_V1 = "leonardo-v1"
    LEONARDO_V2 = "leonardo-v2"
    LEONARDO_V3 = "leonardo-v3"
    LEONARDO_DIFFUSION = "leonardo-diffusion"
    LEONARDO_CREATIVE = "leonardo-creative"
    LEONARDO_SELECT = "leonardo-select"
    LEONARDO_PHOTOREAL = "leonardo-photoreal"


class LeonardoStyle(str, Enum):
    """Available styles for image generation."""
    
    ANIME = "anime"
    CINEMATIC = "cinematic"
    CREATIVE = "creative"
    DYNAMIC = "dynamic"
    ENVIRONMENT = "environment"
    GENERAL = "general"
    ILLUSTRATION = "illustration"
    PHOTOGRAPHY = "photography"
    RAYTRACED = "raytraced"
    THREE_D_MODEL = "3d-model"
    TWO_D_ILLUSTRATION = "2d-illustration"


class LeonardoPreset(str, Enum):
    """Available presets for image generation."""
    
    DYNAMIC = "dynamic"
    CREATIVE = "creative"
    PHOTOREALISTIC = "photorealistic"
    ANIME = "anime"
    CINEMATIC = "cinematic"
    ILLUSTRATION = "illustration"


class ImageGenerationStatus(str, Enum):
    """Status of image generation job."""
    
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    COMPLETE = "COMPLETE"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class LeonardoImageGenerationRequest(BaseModel):
    """
    Request model for Leonardo AI image generation.
    
    Reference: https://docs.leonardo.ai/reference/creategeneration
    """
    
    prompt: str = Field(..., min_length=1, max_length=1000, description="Text prompt for image generation")
    model_id: LeonardoModel = Field(default=LeonardoModel.LEONARDO_V1, description="Model to use for generation")
    width: int = Field(default=512, ge=256, le=1024, description="Width of generated image")
    height: int = Field(default=512, ge=256, le=1024, description="Height of generated image")
    num_images: int = Field(default=1, ge=1, le=4, description="Number of images to generate")
    guidance_scale: float = Field(default=7.0, ge=1.0, le=20.0, description="Guidance scale for generation")
    seed: Optional[int] = Field(default=None, ge=0, le=4294967295, description="Random seed for reproducibility")
    style: Optional[LeonardoStyle] = Field(default=None, description="Style to apply to generated images")
    preset: Optional[LeonardoPreset] = Field(default=None, description="Preset to apply to generated images")
    negative_prompt: Optional[str] = Field(default=None, max_length=1000, description="Negative prompt")
    tiling: bool = Field(default=False, description="Whether to generate tiling/seamless images")
    public: bool = Field(default=False, description="Whether the generated image should be public")
    scheduler: str = Field(default="LEONARDO", description="Scheduler to use")
    num_inference_steps: int = Field(default=30, ge=10, le=60, description="Number of inference steps")
    
    @validator('width', 'height')
    def validate_dimensions(cls, v):
        """Validate dimensions are multiples of 8."""
        if v % 8 != 0:
            raise ValueError(f"Dimension must be multiple of 8, got {v}")
        return v
    
    class Config:
        use_enum_values = True
        schema_extra = {
            "example": {
                "prompt": "A beautiful sunset over mountains, digital art",
                "model_id": "leonardo-v1",
                "width": 512,
                "height": 512,
                "num_images": 1,
                "guidance_scale": 7.0,
                "style": "cinematic",
                "preset": "dynamic"
            }
        }


class GeneratedImage(BaseModel):
    """Model for a single generated image."""
    
    id: str = Field(..., description="Unique identifier for the generated image")
    url: str = Field(..., description="URL to access the generated image")
    width: int = Field(..., description="Width of the image")
    height: int = Field(..., description="Height of the image")
    seed: Optional[int] = Field(default=None, description="Seed used for generation")
    nsfw: bool = Field(default=False, description="Whether the image is NSFW")
    generated_at: datetime = Field(default_factory=datetime.now, description="When the image was generated")
    
    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }


class LeonardoImageGenerationResponse(BaseModel):
    """
    Response model for Leonardo AI image generation.
    
    Reference: https://docs.leonardo.ai/reference/getgenerationbyid
    """
    
    generation_id: str = Field(..., description="Unique identifier for the generation job")
    status: ImageGenerationStatus = Field(..., description="Current status of the generation")
    created_at: datetime = Field(..., description="When the generation was created")
    completed_at: Optional[datetime] = Field(default=None, description="When the generation completed")
    images: List[GeneratedImage] = Field(default_factory=list, description="Generated images")
    error_message: Optional[str] = Field(default=None, description="Error message if generation failed")
    request_data: Optional[Dict[str, Any]] = Field(default=None, description="Original request data")
    
    @property
    def is_complete(self) -> bool:
        """Check if generation is complete."""
        return self.status == ImageGenerationStatus.COMPLETE
    
    @property
    def is_failed(self) -> bool:
        """Check if generation failed."""
        return self.status == ImageGenerationStatus.FAILED
    
    @property
    def is_processing(self) -> bool:
        """Check if generation is still processing."""
        return self.status == ImageGenerationStatus.PROCESSING
    
    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }


class LeonardoAccountInfo(BaseModel):
    """Model for Leonardo AI account information."""
    
    user_id: str = Field(..., description="User ID")
    email: Optional[str] = Field(default=None, description="User email")
    credits: int = Field(..., description="Available credits")
    subscription_tier: Optional[str] = Field(default=None, description="Subscription tier")
    created_at: datetime = Field(..., description="When account was created")
    
    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }
