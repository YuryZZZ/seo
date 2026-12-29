"""
LeonardoImageCreationAutomator - Automates image creation using Leonardo AI API.

This automator generates images based on SEO content using Leonardo AI's API,
handling prompt engineering, API calls, image generation, and result storage.
"""

import asyncio
import json
import logging
import os
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import aiohttp
from pydantic import BaseModel, Field

from .base_automator import BaseAutomator

logger = logging.getLogger(__name__)


class LeonardoImageRequest(BaseModel):
    """Request model for Leonardo AI image generation."""
    
    prompt: str = Field(..., description="Text prompt for image generation")
    negative_prompt: Optional[str] = Field(None, description="Negative prompt to avoid certain elements")
    model_id: str = Field("6b645859-0c4c-4c1d-9031-53c2e7b4c4c0", description="Leonardo AI model ID (default: Leonardo Diffusion XL)")
    width: int = Field(1024, description="Image width in pixels")
    height: int = Field(1024, description="Image height in pixels")
    num_images: int = Field(1, description="Number of images to generate")
    guidance_scale: float = Field(7.0, description="Guidance scale for generation")
    seed: Optional[int] = Field(None, description="Random seed for reproducibility")
    public: bool = Field(False, description="Whether the image should be public")
    tiling: bool = Field(False, description="Whether to generate tiling images")
    alchemy: bool = Field(True, description="Whether to use Alchemy (enhanced generation)")
    preset_style: str = Field("LEONARDO", description="Style preset")
    num_inference_steps: int = Field(30, description="Number of inference steps")


class LeonardoImageResponse(BaseModel):
    """Response model for Leonardo AI image generation."""
    
    image_id: str = Field(..., description="Generated image ID")
    image_url: str = Field(..., description="URL to the generated image")
    status: str = Field(..., description="Generation status")
    prompt: str = Field(..., description="Prompt used for generation")
    model_id: str = Field(..., description="Model used for generation")
    width: int = Field(..., description="Image width")
    height: int = Field(..., description="Image height")
    seed: Optional[int] = Field(None, description="Seed used for generation")
    created_at: str = Field(..., description="Creation timestamp")


class LeonardoImageCreationAutomator(BaseAutomator):
    """
    Automator for creating images using Leonardo AI API.
    
    This automator:
    1. Takes SEO content (title, description, keywords) as input
    2. Generates optimized prompts for image generation
    3. Calls Leonardo AI API to generate images
    4. Downloads and stores generated images
    5. Returns image URLs and metadata for SEO use
    """
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """
        Initialize the Leonardo image creation automator.
        
        Args:
            config: Configuration dictionary with Leonardo API settings
        """
        super().__init__(config)
        
        # Leonardo API configuration
        self.api_key = self.config.get("leonardo_api_key") or os.getenv("LEONARDO_API_KEY")
        self.base_url = self.config.get("leonardo_base_url", "https://cloud.leonardo.ai/api/rest/v1")
        
        # Default model configuration
        self.default_model_id = self.config.get("default_model_id", "6b645859-0c4c-4c1d-9031-53c2e7b4c4c0")
        self.default_width = self.config.get("default_width", 1024)
        self.default_height = self.config.get("default_height", 1024)
        
        # Prompt engineering configuration
        self.prompt_templates = self.config.get("prompt_templates", {
            "seo_article": "Professional digital art, {title}, {description}, detailed, high quality, 4k, trending on artstation",
            "product_image": "Product photography, {title}, clean background, professional lighting, e-commerce style",
            "infographic": "Infographic design, {title}, data visualization, clean, modern, professional",
            "social_media": "Social media graphic, {title}, engaging, vibrant colors, modern design"
        })
        
        # HTTP client session
        self.session: Optional[aiohttp.ClientSession] = None
        
    async def __aenter__(self):
        """Async context manager entry."""
        self.session = aiohttp.ClientSession(
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json"
            }
        )
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit."""
        if self.session:
            await self.session.close()
    
    def _build_headers(self) -> Dict[str, str]:
        """Build HTTP headers for Leonardo API requests."""
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json"
        }
    
    def generate_prompt(self, content: Dict[str, Any], style: str = "seo_article") -> str:
        """
        Generate an optimized prompt for image generation from SEO content.
        
        Args:
            content: Dictionary containing SEO content (title, description, keywords, etc.)
            style: Prompt style/template to use
            
        Returns:
            Optimized prompt string for image generation
        """
        template = self.prompt_templates.get(style, self.prompt_templates["seo_article"])
        
        # Extract content fields
        title = content.get("title", "")
        description = content.get("description", "")
        keywords = content.get("keywords", [])
        primary_entity = content.get("primary_entity", "")
        
        # Build prompt by replacing template variables
        prompt = template.format(
            title=title,
            description=description,
            keywords=", ".join(keywords) if isinstance(keywords, list) else keywords,
            entity=primary_entity
        )
        
        # Add SEO keywords to prompt if available
        if keywords and isinstance(keywords, list):
            keyword_str = ", ".join(keywords[:5])  # Use top 5 keywords
            prompt = f"{prompt}, {keyword_str}"
        
        # Clean up prompt (remove extra spaces, ensure proper formatting)
        prompt = " ".join(prompt.split())
        
        logger.info(f"Generated prompt: {prompt}")
        return prompt
    
    def generate_negative_prompt(self, content_type: str = "general") -> str:
        """
        Generate negative prompt based on content type.
        
        Args:
            content_type: Type of content (article, product, infographic, etc.)
            
        Returns:
            Negative prompt string
        """
        negative_prompts = {
            "article": "blurry, low quality, distorted, watermark, text, logo, signature",
            "product": "blurry, distorted, watermark, text, logo, background clutter, poor lighting",
            "infographic": "blurry, low quality, distorted, watermark, too much text, cluttered",
            "general": "blurry, low quality, distorted, watermark, text, logo, signature, ugly"
        }
        
        return negative_prompts.get(content_type, negative_prompts["general"])
    
    async def generate_image(self, request: LeonardoImageRequest) -> LeonardoImageResponse:
        """
        Generate an image using Leonardo AI API.
        
        Args:
            request: LeonardoImageRequest with generation parameters
            
        Returns:
            LeonardoImageResponse with generated image details
        """
        if not self.session:
            self.session = aiohttp.ClientSession(headers=self._build_headers())
        
        # Prepare request payload
        payload = {
            "prompt": request.prompt,
            "modelId": request.model_id,
            "width": request.width,
            "height": request.height,
            "num_images": request.num_images,
            "guidance_scale": request.guidance_scale,
            "seed": request.seed,
            "public": request.public,
            "tiling": request.tiling,
            "alchemy": request.alchemy,
            "presetStyle": request.preset_style,
            "num_inference_steps": request.num_inference_steps
        }
        
        # Add negative prompt if provided
        if request.negative_prompt:
            payload["negative_prompt"] = request.negative_prompt
        
        logger.info(f"Sending image generation request to Leonardo API: {json.dumps(payload, indent=2)}")
        
        try:
            # Make API request
            async with self.session.post(
                f"{self.base_url}/generations",
                json=payload
            ) as response:
                response.raise_for_status()
                result = await response.json()
                
                # Extract generation ID
                generation_id = result.get("sdGenerationJob", {}).get("generationId")
                
                if not generation_id:
                    raise ValueError("No generation ID returned from Leonardo API")
                
                logger.info(f"Image generation started with ID: {generation_id}")
                
                # Poll for completion
                image_url = await self._poll_generation_status(generation_id)
                
                # Build response
                return LeonardoImageResponse(
                    image_id=generation_id,
                    image_url=image_url,
                    status="completed",
                    prompt=request.prompt,
                    model_id=request.model_id,
                    width=request.width,
                    height=request.height,
                    seed=request.seed,
                    created_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                )
                
        except aiohttp.ClientError as e:
            logger.error(f"HTTP error during image generation: {e}")
            raise
        except Exception as e:
            logger.error(f"Error during image generation: {e}")
            raise
    
    async def _poll_generation_status(self, generation_id: str, max_attempts: int = 30, delay: int = 5) -> str:
        """
        Poll Leonardo API for generation status until complete.
        
        Args:
            generation_id: Generation ID to poll
            max_attempts: Maximum number of polling attempts
            delay: Delay between attempts in seconds
            
        Returns:
            URL of the generated image
            
        Raises:
            TimeoutError: If generation doesn't complete within max attempts
        """
        if not self.session:
            self.session = aiohttp.ClientSession(headers=self._build_headers())
        
        for attempt in range(max_attempts):
            logger.info(f"Polling generation status (attempt {attempt + 1}/{max_attempts})")
            
            try:
                async with self.session.get(
                    f"{self.base_url}/generations/{generation_id}"
                ) as response:
                    response.raise_for_status()
                    result = await response.json()
                    
                    generations = result.get("generations_by_pk", {})
                    status = generations.get("status")
                    
                    if status == "COMPLETE":
                        # Get the first generated image
                        generated_images = generations.get("generated_images", [])
                        if generated_images:
                            image_url = generated_images[0].get("url")
                            if image_url:
                                logger.info(f"Generation complete. Image URL: {image_url}")
                                return image_url
                    
                    elif status in ["FAILED", "CANCELLED"]:
                        error_msg = generations.get("error", "Unknown error")
                        raise ValueError(f"Generation failed with status {status}: {error_msg}")
                    
                    # Still processing, wait and retry
                    await asyncio.sleep(delay)
                    
            except aiohttp.ClientError as e:
                logger.warning(f"HTTP error during status polling (attempt {attempt + 1}): {e}")
                await asyncio.sleep(delay)
        
        raise TimeoutError(f"Generation did not complete within {max_attempts * delay} seconds")
    
    async def generate_images_for_seo_content(
        self, 
        content: Dict[str, Any], 
        num_images: int = 1,
        style: str = "seo_article"
    ) -> List[LeonardoImageResponse]:
        """
        Generate images for SEO content.
        
        Args:
            content: SEO content dictionary
            num_images: Number of images to generate
            style: Prompt style to use
            
        Returns:
            List of LeonardoImageResponse objects
        """
        # Generate prompt from SEO content
        prompt = self.generate_prompt(content, style)
        
        # Generate negative prompt based on content type
        negative_prompt = self.generate_negative_prompt(style)
        
        # Create request
        request = LeonardoImageRequest(
            prompt=prompt,
            negative_prompt=negative_prompt,
            model_id=self.default_model_id,
            width=self.default_width,
            height=self.default_height,
            num_images=num_images
        )
        
        # Generate image(s)
        responses = []
        for i in range(num_images):
            logger.info(f"Generating image {i + 1}/{num_images}")
            
            # Use different seed for each image if not specified
            if request.seed is None:
                request.seed = int(time.time()) + i
            
            response = await self.generate_image(request)
            responses.append(response)
            
            # Small delay between generations if multiple images
            if i < num_images - 1:
                await asyncio.sleep(1)
        
        return responses
    
    async def download_image(self, image_url: str, save_path: str) -> str:
        """
        Download an image from URL to local filesystem.
        
        Args:
            image_url: URL of the image to download
            save_path: Local path to save the image
            
        Returns:
            Path to the downloaded image
        """
        if not self.session:
            self.session = aiohttp.ClientSession(headers=self._build_headers())
        
        try:
            async with self.session.get(image_url) as response:
                response.raise_for_status()
                
                # Ensure directory exists
                os.makedirs(os.path.dirname(save_path), exist_ok=True)
                
                # Save image
                with open(save_path, 'wb') as f:
                    async for chunk in response.content.iter_chunked(8192):
                        f.write(chunk)
                
                logger.info(f"Image downloaded to: {save_path}")
                return save_path
                
        except aiohttp.ClientError as e:
            logger.error(f"HTTP error downloading image: {e}")
            raise
        except Exception as e:
            logger.error(f"Error downloading image: {e}")
            raise
    
    async def process(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process SEO content to generate images.
        
        Args:
            data: Dictionary containing SEO content and configuration
            
        Returns:
            Dictionary with generated image URLs and metadata
        """
        logger.info(f"Processing image generation for content: {data.get('title', 'Unknown')}")
        
        # Extract configuration from data
        content = data.get("content", {})
        num_images = data.get("num_images", 1)
        style = data.get("style", "seo_article")
        download_images = data.get("download_images", False)
        download_dir = data.get("download_dir", "./generated_images")
        
        # Generate images
        try:
            async with self:
                responses = await self.generate_images_for_seo_content(
                    content=content,
                    num_images=num_images,
                    style=style
                )
                
                # Download images if requested
                downloaded_paths = []
                if download_images:
                    for i, response in enumerate(responses):
                        # Create filename from content title and image ID
                        title_slug = content.get("title", "image").lower().replace(" ", "_")[:50]
                        filename = f"{title_slug}_{response.image_id}_{i}.png"
                        save_path = os.path.join(download_dir, filename)
                        
                        downloaded_path = await self.download_image(response.image_url, save_path)
                        downloaded_paths.append(downloaded_path)
                
                # Prepare result
                result = {
                    "success": True,
                    "generated_images": [response.dict() for response in responses],
                    "total_images": len(responses),
                    "prompt_used": self.generate_prompt(content, style),
                    "model_used": self.default_model_id,
                    "download_paths": downloaded_paths if download_images else []
                }
                
                logger.info(f"Image generation completed successfully. Generated {len(responses)} images.")
                return result
                
        except Exception as e:
            logger.error(f"Error in image generation process: {e}")
            return {
                "success": False,
                "error": str(e),
                "generated_images": [],
                "total_images": 0
            }
    
    def validate_config(self) -> Tuple[bool, List[str]]:
        """
        Validate automator configuration.
        
        Returns:
            Tuple of (is_valid, error_messages)
        """
        errors = []
        
        # Check API key
        if not self.api_key:
            errors.append("Leonardo API key not found in config or environment variables")
        
        # Check base URL
        if not self.base_url:
            errors.append("Leonardo base URL not configured")
        
        # Check default model ID
        if not self.default_model_id:
            errors.append("Default model ID not configured")
        
        return len(errors) == 0, errors
