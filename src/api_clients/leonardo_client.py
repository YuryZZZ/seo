"""
Leonardo AI API Client for image generation.
Supports text-to-image, image-to-image, and model training.
"""
import os
import time
import logging
from typing import Dict, Any, Optional, List, BinaryIO
from dataclasses import dataclass, asdict
from enum import Enum
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)


class LeonardoModel(Enum):
    """Available Leonardo AI models."""
    DREAMSHAPER = "dreamshaper"
    ABSOLUTE_REALITY = "absolute-reality"
    ANIMATED_DIFFUSION = "animated-diffusion"
    STABLE_DIFFUSION = "stable-diffusion"
    LEONARDO_DIFFUSION = "leonardo-diffusion"
    LEONARDO_KINO = "leonardo-kino"
    LEONARDO_SELECT = "leonardo-select"


@dataclass
class GenerationParams:
    """Parameters for image generation."""
    prompt: str
    negative_prompt: str = ""
    width: int = 1024
    height: int = 1024
    model: str = "leonardo-diffusion"
    num_images: int = 1
    guidance_scale: float = 7.0
    steps: int = 30
    seed: Optional[int] = None
    photo_real: bool = False
    photo_real_strength: float = 0.5
    preset_style: Optional[str] = None
    enhance_prompt: bool = False
    public: bool = False
    
    def to_api_dict(self) -> Dict[str, Any]:
        """Convert to API format."""
        data = {
            "prompt": self.prompt,
            "negative_prompt": self.negative_prompt,
            "width": self.width,
            "height": self.height,
            "modelId": self.model,
            "num_images": self.num_images,
            "guidance_scale": self.guidance_scale,
            "steps": self.steps,
            "photoReal": self.photo_real,
            "photoRealStrength": self.photo_real_strength,
            "enhancePrompt": self.enhance_prompt,
            "public": self.public,
        }
        if self.seed is not None:
            data["seed"] = self.seed
        if self.preset_style:
            data["presetStyle"] = self.preset_style
        return data


@dataclass
class GenerationResult:
    """Result from image generation."""
    generation_id: str
    status: str
    images: List[str]
    prompt: str
    model: str
    width: int
    height: int
    seed: Optional[int] = None
    error: Optional[str] = None


class LeonardoClient:
    """Client for Leonardo AI API."""
    
    BASE_URL = "https://cloud.leonardo.ai/api/rest/v1"
    
    def __init__(self, api_key: Optional[str] = None, timeout: int = 120):
        self.api_key = api_key or os.getenv("LEONARDO_API_KEY")
        if not self.api_key:
            raise ValueError("Leonardo API key required. Set LEONARDO_API_KEY env var.")
        
        self.timeout = timeout
        self.session = requests.Session()
        
        # Configure retries
        retry_strategy = Retry(
            total=3,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        self.session.mount("https://", adapter)
        
        self.session.headers.update({
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        })
    
    def _request(self, method: str, endpoint: str, **kwargs) -> Dict[str, Any]:
        """Make API request with error handling."""
        url = f"{self.BASE_URL}/{endpoint}"
        try:
            response = self.session.request(
                method, url, timeout=self.timeout, **kwargs
            )
            response.raise_for_status()
            return response.json()
        except requests.exceptions.HTTPError as e:
            logger.error(f"Leonardo API HTTP error: {e}")
            if response.status_code == 401:
                raise ValueError("Invalid Leonardo API key")
            elif response.status_code == 429:
                raise RuntimeError("Rate limit exceeded")
            raise
        except requests.exceptions.Timeout:
            logger.error("Leonardo API timeout")
            raise RuntimeError("Request timeout")
        except Exception as e:
            logger.error(f"Leonardo API error: {e}")
            raise
    
    def generate_image(self, params: GenerationParams) -> GenerationResult:
        """Generate image from text prompt."""
        data = params.to_api_dict()
        logger.info(f"Generating image with prompt: {params.prompt[:50]}...")
        
        response = self._request("POST", "generations", json=data)
        generation_id = response["sdGenerationJob"]["generationId"]
        
        # Poll for completion
        result = self.wait_for_generation(generation_id)
        return result
    
    def wait_for_generation(
        self, 
        generation_id: str, 
        max_wait: int = 300,
        poll_interval: int = 5
    ) -> GenerationResult:
        """Poll generation status until complete."""
        start_time = time.time()
        
        while (time.time() - start_time) < max_wait:
            response = self._request("GET", f"generations/{generation_id}")
            generation = response.get("generations_by_pk", {})
            status = generation.get("status", "UNKNOWN")
            
            if status == "COMPLETE":
                images = generation.get("generated_images", [])
                image_urls = [img.get("url") for img in images if img.get("url")]
                
                return GenerationResult(
                    generation_id=generation_id,
                    status=status,
                    images=image_urls,
                    prompt=generation.get("prompt", ""),
                    model=generation.get("modelId", ""),
                    width=generation.get("width", 0),
                    height=generation.get("height", 0),
                    seed=generation.get("seed"),
                )
            elif status == "FAILED":
                error_msg = generation.get("failure_reason", "Unknown error")
                logger.error(f"Generation failed: {error_msg}")
                return GenerationResult(
                    generation_id=generation_id,
                    status=status,
                    images=[],
                    prompt="",
                    model="",
                    width=0,
                    height=0,
                    error=error_msg,
                )
            
            time.sleep(poll_interval)
        
        raise TimeoutError(f"Generation {generation_id} did not complete within {max_wait}s")
    
    def get_user_info(self) -> Dict[str, Any]:
        """Get user account information."""
        return self._request("GET", "me")
    
    def list_models(self) -> List[Dict[str, Any]]:
        """List available custom models."""
        response = self._request("GET", "models")
        return response.get("custom_models_by_pk", [])
    
    def upload_image(self, image_data: BinaryIO, content_type: str = "image/png") -> str:
        """Upload image for training or variations."""
        # Get upload URL
        upload_data = {"extension": content_type.split("/")[-1]}
        response = self._request("POST", "init-image", json=upload_data)
        
        upload_url = response["uploadInitImage"]["url"]
        image_id = response["uploadInitImage"]["id"]
        
        # Upload to presigned URL
        upload_response = requests.put(
            upload_url, 
            data=image_data, 
            headers={"Content-Type": content_type}
        )
        upload_response.raise_for_status()
        
        return image_id
