"""Prebuilt SEO image configurations for Leonardo AI."""

from dataclasses import dataclass
from typing import Optional


@dataclass
class ModelConfig:
    model_id: str
    api_version: str = "v1"
    width: int = 1472
    height: int = 832
    contrast: float = 3.5
    style_uuid: Optional[str] = None
    alchemy: bool = False
    ultra: bool = False
    description: str = ""


class SEOImageConfigs:
    BLOG_HERO: ModelConfig = ModelConfig(
        model_id="b2614463-296c-462a-9586-aafdb8f00e36",
        width=1472,
        height=832,
        contrast=3.5,
        style_uuid="111dc692-d470-4eec-b791-3475abac4c46",
        description="Blog hero image 16:9, Flux Dev",
    )
    FEATURED: ModelConfig = ModelConfig(
        model_id="05ce0082-2d80-4a2d-8653-4d1c85e2418e",
        width=1024,
        height=576,
        contrast=3.5,
        style_uuid="5bdc3f2a-1be6-4d1c-8e77-992a30824a2c",
        description="Featured image 16:9, Lucid Realism",
    )
    SOCIAL_SQUARE: ModelConfig = ModelConfig(
        model_id="de7d3faf-762f-48e0-b3b7-9d0ac3a3fcf3",
        width=1024,
        height=1024,
        contrast=3.5,
        style_uuid="dee282d3-891f-4f73-ba02-7f8131e5541b",
        alchemy=True,
        description="Social media card 1:1, Phoenix",
    )
    THUMBNAIL: ModelConfig = ModelConfig(
        model_id="1dd50843-d653-4516-a8e3-f0238ee453ff",
        width=512,
        height=288,
        contrast=3.5,
        style_uuid="111dc692-d470-4eec-b791-3475abac4c46",
        description="Thumbnail 16:9, Flux Schnell",
    )
    OG_IMAGE: ModelConfig = ModelConfig(
        model_id="b2614463-296c-462a-9586-aafdb8f00e36",
        width=1200,
        height=630,
        contrast=3.5,
        style_uuid="a5632c7c-ddbb-4e2f-ba34-8456ab3ac436",
        description="Open Graph image 1.9:1, Flux Dev",
    )
    INFOGRAPHIC: ModelConfig = ModelConfig(
        model_id="b2614463-296c-462a-9586-aafdb8f00e36",
        width=1024,
        height=1536,
        contrast=3.5,
        style_uuid="645e4195-f63d-4715-a3f2-3fb1e6eb8c70",
        description="Infographic 2:3, Flux Dev",
    )
    PINTEREST: ModelConfig = ModelConfig(
        model_id="de7d3faf-762f-48e0-b3b7-9d0ac3a3fcf3",
        width=1000,
        height=1500,
        contrast=3.5,
        style_uuid="111dc692-d470-4eec-b791-3475abac4c46",
        alchemy=True,
        description="Pinterest pin 2:3, Phoenix",
    )

    @classmethod
    def list_configs(cls) -> list[str]:
        return [
            name
            for name in vars(cls)
            if not name.startswith("_") and isinstance(getattr(cls, name), ModelConfig)
        ]
