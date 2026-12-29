"""
Leonardo AI API Client for image generation and management.
"""
import os
import logging
import asyncio
from typing import Dict, List, Optional, Any, Union
from dataclasses import dataclass
from datetime import datetime
import aiohttp
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


@dataclass
class LeonardoImageGenerationConfig:
    """Configuration for Leonardo AI image generation."""
    prompt: str
    model_id: str = "6bef9f1b-29cb-40c7-b9df-32b51c1f67d3"  # Leonardo Creative
    width: int = 1024
    height: int = 1024
    num_images: int = 1
    guidance_scale: float = 7.0
    prompt_magic: bool = True
    prompt_magic_version: str = "v2"
    preset_style: str = "LEONARDO"
    negative_prompt: Optional[str] = None
    seed: Optional[int] = None
    public: bool = False
    tiling: bool = False
    sd_version: str = "v2"
    scheduler: str = "LEONARDO"


class LeonardoImageGenerationRequest(BaseModel):
    """Pydantic model for Leonardo image generation request."""
    prompt: str = Field(..., description="Text prompt for image generation")
    modelId: str = Field(default="6bef9f1b-29cb-40c7-b9df-32b51c1f67d3", description="Model ID")
    width: int = Field(default=1024, ge=512, le=2048, description="Image width")
    height: int = Field(default=1024, ge=512, le=2048, description="Image height")
    num_images: int = Field(default=1, ge=1, le=4, description="Number of images to generate")
    guidance_scale: float = Field(default=7.0, ge=1.0, le=20.0, description="Guidance scale")
    prompt_magic: bool = Field(default=True, description="Enable prompt magic")
    prompt_magic_version: str = Field(default="v2", description="Prompt magic version")
    preset_style: str = Field(default="LEONARDO", description="Preset style")
    negative_prompt: Optional[str] = Field(default=None, description="Negative prompt")
    seed: Optional[int] = Field(default=None, description="Random seed")
    public: bool = Field(default=False, description="Make image public")
    tiling: bool = Field(default=False, description="Enable tiling")
    sd_version: str = Field(default="v2", description="Stable Diffusion version")
    scheduler: str = Field(default="LEONARDO", description="Scheduler")


class LeonardoImageGenerationResponse(BaseModel):
    """Pydantic model for Leonardo image generation response."""
    generation_id: str = Field(..., alias="generationId")
    status: str
    created_at: datetime = Field(..., alias="createdAt")
    images: Optional[List[Dict[str, Any]]] = None
    error: Optional[str] = None


class LeonardoAPIClient:
    """Async client for Leonardo AI API."""
    
    BASE_URL = "https://cloud.leonardo.ai/api/rest/v1"
    
    def __init__(self, api_key: Optional[str] = None):
        """
        Initialize Leonardo API client.
        
        Args:
            api_key: Leonardo AI API key. If None, reads from LEONARDO_API_KEY env var.
        """
        self.api_key = api_key or os.getenv("LEONARDO_API_KEY")
        if not self.api_key:
            raise ValueError("Leonardo API key not provided and LEONARDO_API_KEY env var not set")
        
        self.session: Optional[aiohttp.ClientSession] = None
        self.headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json"
        }
    
    async def __aenter__(self):
        """Async context manager entry."""
        self.session = aiohttp.ClientSession(headers=self.headers)
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit."""
        if self.session:
            await self.session.close()
    
    async def generate_images(self, config: LeonardoImageGenerationConfig) -> LeonardoImageGenerationResponse:
        """
        Generate images using Leonardo AI.
        
        Args:
            config: Image generation configuration
            
        Returns:
            LeonardoImageGenerationResponse with generation details
        """
        if not self.session:
            self.session = aiohttp.ClientSession(headers=self.headers)
        
        # Prepare request payload
        payload = {
            "prompt": config.prompt,
            "modelId": config.model_id,
            "width": config.width,
            "height": config.height,
            "num_images": config.num_images,
            "guidance_scale": config.guidance_scale,
            "prompt_magic": config.prompt_magic,
            "prompt_magic_version": config.prompt_magic_version,
            "preset_style": config.preset_style,
            "negative_prompt": config.negative_prompt,
            "seed": config.seed,
            "public": config.public,
            "tiling": config.tiling,
            "sd_version": config.sd_version,
            "scheduler": config.scheduler
        }
        
        # Remove None values
        payload = {k: v for k, v in payload.items() if v is not None}
        
        url = f"{self.BASE_URL}/generations"
        
        try:
            async with self.session.post(url, json=payload) as response:
                response.raise_for_status()
                data = await response.json()
                
                # Map response to our model
                return LeonardoImageGenerationResponse(
                    generationId=data.get("generationId"),
                    status=data.get("status", "PENDING"),
                    createdAt=datetime.fromisoformat(data.get("createdAt").replace("Z", "+00:00")),
                    images=data.get("images"),
                    error=data.get("error")
                )
                
        except aiohttp.ClientError as e:
            logger.error(f"Leonardo API request failed: {e}")
            raise
    
    async def get_generation(self, generation_id: str) -> LeonardoImageGenerationResponse:
        """
        Get generation status and results.
        
        Args:
            generation_id: Generation ID to check
            
        Returns:
            LeonardoImageGenerationResponse with current status
        """
        if not self.session:
            self.session = aiohttp.ClientSession(headers=self.headers)
        
        url = f"{self.BASE_URL}/generations/{generation_id}"
        
        try:
            async with self.session.get(url) as response:
                response.raise_for_status()
                data = await response.json()
                
                return LeonardoImageGenerationResponse(
                    generationId=data.get("generationId"),
                    status=data.get("status", "PENDING"),
                    createdAt=datetime.fromisoformat(data.get("createdAt").replace("Z", "+00:00")),
                    images=data.get("images"),
                    error=data.get("error")
                )
                
        except aiohttp.ClientError as e:
            logger.error(f"Leonardo API request failed: {e}")
            raise
    
    async def wait_for_generation(
        self, 
        generation_id: str, 
        poll_interval: int = 5, 
        timeout: int = 300
    ) -> LeonardoImageGenerationResponse:
        """
        Wait for generation to complete.
        
        Args:
            generation_id: Generation ID to wait for
            poll_interval: Seconds between polls
            timeout: Maximum seconds to wait
            
        Returns:
            Completed generation response
        """
        start_time = datetime.now()
        
        while True:
            # Check timeout
            elapsed = (datetime.now() - start_time).seconds
            if elapsed > timeout:
                raise TimeoutError(f"Generation {generation_id} timed out after {timeout} seconds")
            
            # Get current status
            response = await self.get_generation(generation_id)
            
            if response.status in ["COMPLETE", "FAILED"]:
                return response
            
            # Wait before polling again
            await asyncio.sleep(poll_interval)
    
    async def generate_and_wait(
        self, 
        config: LeonardoImageGenerationConfig,
        poll_interval: int = 5,
        timeout: int = 300
    ) -> LeonardoImageGenerationResponse:
        """
        Generate images and wait for completion.
        
        Args:
            config: Image generation configuration
            poll_interval: Seconds between polls
            timeout: Maximum seconds to wait
            
        Returns:
            Completed generation response
        """
        # Start generation
        initial_response = await self.generate_images(config)
        
        # Wait for completion
        return await self.wait_for_generation(
            initial_response.generation_id,
            poll_interval=poll_interval,
            timeout=timeout
        )
    
    async def get_user_info(self) -> Dict[str, Any]:
        """
        Get current user information.
        
        Returns:
            User information dictionary
        """
        if not self.session:
            self.session = aiohttp.ClientSession(headers=self.headers)
        
        url = f"{self.BASE_URL}/me"
        
        try:
            async with self.session.get(url) as response:
                response.raise_for_status()
                return await response.json()
                
        except aiohttp.ClientError as e:
            logger.error(f"Leonardo API request failed: {e}")
            raise
    
    async def get_models(self) -> List[Dict[str, Any]]:
        """
        Get available models.
        
        Returns:
            List of available models
        """
        if not self.session:
            self.session = aiohttp.ClientSession(headers=self.headers)
        
        url = f"{self.BASE_URL}/models"
        
        try:
            async with self.session.get(url) as response:
                response.raise_for_status()
                data = await response.json()
                return data.get("models", [])
                
        except aiohttp.ClientError as e:
            logger.error(f"Leonardo API request failed: {e}")
            raise
