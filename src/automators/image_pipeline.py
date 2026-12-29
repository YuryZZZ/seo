"""Image pipeline automator integrating Leonardo AI with image storage."""

import asyncio
import logging
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

from leonardo.client import LeonardoClient
from leonardo.configs import SEOImageConfigs, ModelConfig
from leonardo.prompts import SEOPromptTemplates
from leonardo.exceptions import LeonardoAPIError

logger = logging.getLogger(__name__)


class ImagePipelineConfig(BaseModel):
    """Configuration for the image pipeline."""

    output_dir: str = "tania_production/assets/images"
    default_config: str = "BLOG_HERO"
    max_concurrent: int = 3
    retry_attempts: int = 2
    webp_quality: int = 85
    generate_responsive: bool = True


class ImageResult(BaseModel):
    """Result of a single image generation."""

    config_name: str
    prompt: str
    image_paths: list[str] = []
    generation_id: str = ""
    credits_used: float = 0.0


class ImagePipeline:
    """Async pipeline for generating SEO-optimized images via Leonardo AI."""

    def __init__(self, api_key: str, config: Optional[ImagePipelineConfig] = None):
        self.api_key = api_key
        self.config = config or ImagePipelineConfig()
        self._client = LeonardoClient(api_key=api_key)
        self._output_dir = Path(self.config.output_dir)
        self._output_dir.mkdir(parents=True, exist_ok=True)

    async def generate_image(
        self,
        topic: str,
        config_name: str = "BLOG_HERO",
        **prompt_kwargs,
    ) -> ImageResult:
        """Generate a single SEO-optimized image.

        Args:
            topic: The blog/content topic for prompt generation.
            config_name: One of SEOImageConfigs presets.
            **prompt_kwargs: Additional args passed to prompt template.

        Returns:
            ImageResult with paths to downloaded images.
        """
        # Get model config
        model_config = self._get_model_config(config_name)

        # Generate prompt
        prompt = SEOPromptTemplates.prompt_for_config(config_name, topic, **prompt_kwargs)

        logger.info(f"Generating image for '{topic}' with config '{config_name}'")

        try:
            response = await self._client.generate(
                prompt=prompt,
                model_id=model_config.model_id,
                width=model_config.width,
                height=model_config.height,
                contrast=model_config.contrast,
                style_uuid=model_config.style_uuid,
                alchemy=model_config.alchemy,
                ultra=model_config.ultra,
            )

            # Download images
            image_paths = []
            for img in response.generated_images:
                filename = self._make_filename(topic, config_name, len(image_paths))
                save_path = self._output_dir / filename
                await self._client.download_image(img.url, str(save_path))
                image_paths.append(str(save_path))

            return ImageResult(
                config_name=config_name,
                prompt=prompt,
                image_paths=image_paths,
                generation_id=response.generation_id,
                credits_used=response.credits_used or 0.0,
            )

        except LeonardoAPIError as e:
            logger.error(f"Image generation failed for '{topic}': {e}")
            return ImageResult(
                config_name=config_name,
                prompt=prompt,
                generation_id="",
            )

    async def generate_batch(
        self,
        topics: list[str],
        config_name: str = "BLOG_HERO",
    ) -> list[ImageResult]:
        """Generate images for multiple topics with concurrency control.

        Args:
            topics: List of content topics.
            config_name: SEOImageConfigs preset to use.

        Returns:
            List of ImageResult objects.
        """
        semaphore = asyncio.Semaphore(self.config.max_concurrent)

        async def _limited_generate(topic: str) -> ImageResult:
            async with semaphore:
                return await self.generate_image(topic, config_name)

        tasks = [_limited_generate(topic) for topic in topics]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        final = []
        for topic, result in zip(topics, results):
            if isinstance(result, Exception):
                logger.error(f"Batch generation failed for '{topic}': {result}")
                final.append(ImageResult(config_name=config_name, prompt=""))
            else:
                final.append(result)

        return final

    async def close(self) -> None:
        """Clean up resources."""
        await self._client.close()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()

    def _get_model_config(self, config_name: str) -> ModelConfig:
        """Get ModelConfig from SEOImageConfigs by name."""
        config = getattr(SEOImageConfigs, config_name, None)
        if config is None:
            raise ValueError(
                f"Unknown config '{config_name}'. Available: {SEOImageConfigs.list_configs()}"
            )
        return config

    def _make_filename(self, topic: str, config_name: str, index: int) -> str:
        """Generate SEO-friendly filename."""
        from utils.image_utils import slugify

        slug = slugify(topic)
        return f"{slug}-{config_name.lower()}-{index}.png"
