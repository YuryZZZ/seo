"""
Leonardo AI API Client for image generation and management.

This client handles all interactions with the Leonardo AI API including:
- Image generation with various models
- Image upscaling and enhancement
- Background removal
- Dataset management
- User account information
"""

import os
import time
import logging
from typing import Dict, List, Optional, Any, Union
import requests
from dataclasses import dataclass, asdict
from enum import Enum

logger = logging.getLogger(__name__)


class LeonardoModel(str, Enum):
    """Available Leonardo AI models for image generation."""
    LEONARDO = "leonardo"
    LEONARDO_KINO = "leonardo_kino"
    LEONARDO_SIGNATURE = "leonardo_signature"
    LEONARDO_VISION = "leonardo_vision"
    LEONARDO_SELECT = "leonardo_select"
    SDXL = "sdxl"
    FLUX = "flux"
    FLUX_SCHNELL = "flux_schnell"
    ALBEDOBASE_XL = "albedobase_xl"
    DREAM_SHAPER_V7 = "dream_shaper_v7"
    RPG_V5 = "rpg_v5"
    MAGIC_ANIME = "magic_anime"


class ImageGenerationStyle(str, Enum):
    """Available styles for image generation."""
    NONE = "NONE"
    ANIME = "ANIME"
    CINEMATIC = "CINEMATIC"
    DYNAMIC = "DYNAMIC"
    ENVIRONMENT = "ENVIRONMENT"
    GENERAL = "GENERAL"
    ILLUSTRATION = "ILLUSTRATION"
    PHOTOGRAPHY = "PHOTOGRAPHY"
    RAYTRACED = "RAYTRACED"
    RENDER_3D = "RENDER_3D"
    SKETCH_BW = "SKETCH_BW"
    SKETCH_COLOR = "SKETCH_COLOR"


@dataclass
class ImageGenerationRequest:
    """Request parameters for image generation."""
    prompt: str
    model_id: LeonardoModel = LeonardoModel.LEONARDO
    width: int = 1024
    height: int = 1024
    num_images: int = 4
    guidance_scale: float = 7.0
    prompt_magic: bool = True
    prompt_magic_version: str = "v2"
    prompt_magic_strength: float = 0.5
    public: bool = False
    tiling: bool = False
    negative_prompt: Optional[str] = None
    style: Optional[ImageGenerationStyle] = None
    seed: Optional[int] = None
    photo_real: bool = False
    photo_real_strength: float = 0.5
    photo_real_version: str = "v2"
    alchemy: bool = True
    preset_style: str = "DYNAMIC"
    scheduler: str = "LEONARDO"
    num_inference_steps: int = 30
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for API request."""
        data = asdict(self)
        # Convert enums to strings
        if 'model_id' in data and data['model_id']:
            data['modelId'] = data.pop('model_id')
        if 'style' in data and data['style']:
            data['style'] = data['style'].value
        # Remove None values
        return {k: v for k, v in data.items() if v is not None}


@dataclass
class GeneratedImage:
    """Represents a generated image from Leonardo AI."""
    id: str
    url: str
    nsfw: bool
    like_count: int
    generated_image_variation_generic: Optional[str] = None
    created_at: Optional[str] = None
    prompt: Optional[str] = None
    model_id: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    
    @classmethod
    def from_api_response(cls, data: Dict[str, Any]) -> 'GeneratedImage':
        """Create from API response."""
        return cls(
            id=data.get('id', ''),
            url=data.get('url', ''),
            nsfw=data.get('nsfw', False),
            like_count=data.get('likeCount', 0),
            generated_image_variation_generic=data.get('generated_image_variation_generic'),
            created_at=data.get('createdAt'),
            prompt=data.get('prompt'),
            model_id=data.get('modelId'),
            width=data.get('width'),
            height=data.get('height')
        )


@dataclass
class GenerationStatus:
    """Status of an image generation request."""
    generation_id: str
    status: str  # PENDING, COMPLETE, FAILED
    images: List[GeneratedImage] = None
    
    def __post_init__(self):
        if self.images is None:
            self.images = []
    
    @classmethod
    def from_api_response(cls, data: Dict[str, Any]) -> 'GenerationStatus':
        """Create from API response."""
        images = []
        if data.get('images'):
            images = [GeneratedImage.from_api_response(img) for img in data['images']]
        
        return cls(
            generation_id=data.get('generationId', ''),
            status=data.get('status', 'PENDING'),
            images=images
        )


class LeonardoClient:
    """Client for interacting with Leonardo AI API."""
    
    BASE_URL = "https://cloud.leonardo.ai/api/rest/v1"
    
    def __init__(self, api_key: Optional[str] = None):
        """
        Initialize Leonardo AI client.
        
        Args:
            api_key: Leonardo AI API key. If not provided, will try to get from 
                    LEONARDO_API_KEY environment variable.
        """
        self.api_key = api_key or os.getenv("LEONARDO_API_KEY")
        if not self.api_key:
            raise ValueError(
                "API key is required. Either pass it to constructor or set "
                "LEONARDO_API_KEY environment variable."
            )
        
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json"
        })
        self.session.timeout = 30
    
    def _make_request(
        self, 
        method: str, 
        endpoint: str, 
        data: Optional[Dict] = None,
        params: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """
        Make HTTP request to Leonardo API.
        
        Args:
            method: HTTP method (GET, POST, etc.)
            endpoint: API endpoint
            data: Request body data
            params: Query parameters
            
        Returns:
            API response as dictionary
            
        Raises:
            requests.exceptions.RequestException: On HTTP error
            ValueError: On API error response
        """
        url = f"{self.BASE_URL}/{endpoint.lstrip('/')}"
        
        try:
            response = self.session.request(
                method=method,
                url=url,
                json=data,
                params=params
            )
            response.raise_for_status()
            
            # Some endpoints return empty response on success
            if response.status_code == 204:
                return {}
            
            return response.json()
        except requests.exceptions.RequestException as e:
            logger.error(f"HTTP error for {method} {url}: {e}")
            raise
    
    def generate_images(self, request: ImageGenerationRequest) -> GenerationStatus:
        """
        Generate images based on prompt.
        
        Args:
            request: Image generation request parameters
            
        Returns:
            Generation status with generation ID
        """
        endpoint = "generations"
        data = request.to_dict()
        
        response = self._make_request("POST", endpoint, data=data)
        
        # The API returns a generation ID that we need to poll
        generation_id = response.get('sdGenerationJob', {}).get('generationId')
        if not generation_id:
            raise ValueError("No generation ID returned from API")
        
        return GenerationStatus(
            generation_id=generation_id,
            status="PENDING",
            images=[]
        )
    
    def get_generation_status(self, generation_id: str) -> GenerationStatus:
        """
        Get status of a generation request.
        
        Args:
            generation_id: Generation ID from generate_images()
            
        Returns:
            Current generation status with images if complete
        """
        endpoint = f"generations/{generation_id}"
        
        response = self._make_request("GET", endpoint)
        
        return GenerationStatus.from_api_response(response)
    
    def wait_for_generation(
        self, 
        generation_id: str, 
        timeout: int = 300, 
        poll_interval: int = 5
    ) -> GenerationStatus:
        """
        Wait for generation to complete.
        
        Args:
            generation_id: Generation ID to wait for
            timeout: Maximum time to wait in seconds
            poll_interval: Time between status checks in seconds
            
        Returns:
            Final generation status
            
        Raises:
            TimeoutError: If generation doesn't complete within timeout
        """
        start_time = time.time()
        
        while time.time() - start_time < timeout:
            status = self.get_generation_status(generation_id)
            
            if status.status == "COMPLETE":
                return status
            elif status.status == "FAILED":
                logger.warning(f"Generation {generation_id} failed")
                return status
            
            time.sleep(poll_interval)
        
        raise TimeoutError(f"Generation {generation_id} timed out after {timeout} seconds")
    
    def upscale_image(self, image_id: str, upscale_factor: int = 2) -> Dict[str, Any]:
        """
        Upscale an existing image.
        
        Args:
            image_id: ID of image to upscale
            upscale_factor: Upscale factor (2 or 4)
            
        Returns:
            Upscale job information
        """
        endpoint = "upscaler"
        data = {
            "imageId": image_id,
            "upscalingFactor": upscale_factor
        }
        
        return self._make_request("POST", endpoint, data=data)
    
    def remove_background(self, image_id: str) -> Dict[str, Any]:
        """
        Remove background from an image.
        
        Args:
            image_id: ID of image to process
            
        Returns:
            Background removal job information
        """
        endpoint = "background-removal"
        data = {
            "imageId": image_id
        }
        
        return self._make_request("POST", endpoint, data=data)
    
    def get_user_info(self) -> Dict[str, Any]:
        """
        Get current user information.
        
        Returns:
            User information including remaining credits
        """
        endpoint = "me"
        
        return self._make_request("GET", endpoint)
    
    def get_remaining_credits(self) -> int:
        """
        Get remaining API credits.
        
        Returns:
            Number of remaining credits
        """
        user_info = self.get_user_info()
        return user_info.get('user', {}).get('subscriptionTokens', 0)
    
    def list_models(self) -> List[Dict[str, Any]]:
        """
        List available models.
        
        Returns:
            List of available models
        """
        endpoint = "platformModels"
        
        response = self._make_request("GET", endpoint)
        return response.get('custom_models', [])
    
    def create_dataset(
        self, 
        name: str, 
        description: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Create a new dataset for training.
        
        Args:
            name: Dataset name
            description: Optional description
            
        Returns:
            Created dataset information
        """
        endpoint = "datasets"
        data = {
            "name": name,
            "description": description or ""
        }
        
        return self._make_request("POST", endpoint, data=data)
    
    def upload_to_dataset(
        self, 
        dataset_id: str, 
        image_urls: List[str],
        captions: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        Upload images to a dataset.
        
        Args:
            dataset_id: Dataset ID
            image_urls: List of image URLs
            captions: Optional list of captions (one per image)
            
        Returns:
            Upload result
        """
        endpoint = f"datasets/{dataset_id}/upload"
        
        # Prepare upload data
        upload_data = []
        for i, url in enumerate(image_urls):
            item = {"imageUrl": url}
            if captions and i < len(captions):
                item["caption"] = captions[i]
            upload_data.append(item)
        
        data = {"items": upload_data}
        
        return self._make_request("POST", endpoint, data=data)
    
    def train_model(
        self,
        dataset_id: str,
        name: str,
        base_model: str = "sd3",
        description: Optional[str] = None,
        instance_prompt: str = "a photo of TOK",
        class_prompt: str = "a photo of a person",
        num_train_epochs: int = 10,
        resolution: int = 1024
    ) -> Dict[str, Any]:
        """
        Train a new model on a dataset.
        
        Args:
            dataset_id: Dataset ID to train on
            name: Model name
            base_model: Base model to fine-tune
            description: Optional model description
            instance_prompt: Instance prompt for training
            class_prompt: Class prompt for training
            num_train_epochs: Number of training epochs
            resolution: Training resolution
            
        Returns:
            Training job information
        """
        endpoint = "models"
        data = {
            "datasetId": dataset_id,
            "name": name,
            "baseModel": base_model,
            "description": description or "",
            "instancePrompt": instance_prompt,
            "classPrompt": class_prompt,
            "numTrainEpochs": num_train_epochs,
            "resolution": resolution
        }
        
        return self._make_request("POST", endpoint, data=data)
