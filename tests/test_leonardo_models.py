"""
Tests for Leonardo AI SDK Models and Utilities.
"""

import pytest
from pathlib import Path
import sys

# Add project root to path so src.leonardo is never shadowed by tests/api/leonardo
_ROOT = str(Path(__file__).parent.parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from src.leonardo.models import (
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
from src.leonardo.utils import (
    generate_seo_filename,
    generate_alt_text,
    build_image_prompt,
    calculate_aspect_ratio,
    get_dimensions_for_ratio,
    validate_dimensions,
    calculate_token_cost,
    ImageBatchProcessor,
)
from src.leonardo.errors import (
    LeonardoError,
    AuthenticationError,
    RateLimitError,
    APIError,
    ValidationError,
)


class TestImageGenerationRequest:
    """Tests for ImageGenerationRequest model."""
    
    def test_basic_request(self):
        """Test creating a basic image generation request."""
        request = ImageGenerationRequest(prompt="A beautiful sunset")
        assert request.prompt == "A beautiful sunset"
        assert request.num_images == 1
        assert request.width == 512
        assert request.height == 512
        assert request.steps == 30
    
    def test_request_to_dict(self):
        """Test converting request to API dictionary."""
        request = ImageGenerationRequest(
            prompt="Test prompt",
            negative_prompt="bad quality",
            num_images=2,
            width=768,
            height=512,
            seed=12345
        )
        data = request.to_dict()
        
        assert data["prompt"] == "Test prompt"
        assert data["negative_prompt"] == "bad quality"
        assert data["num_images"] == 2
        assert data["width"] == 768
        assert data["height"] == 512
        assert data["seed"] == 12345
    
    def test_request_with_alchemy(self):
        """Test request with alchemy enabled."""
        request = ImageGenerationRequest(
            prompt="Test",
            alchemy=True,
            photo_real=True,
            ultra=True
        )
        data = request.to_dict()
        
        assert data["alchemy"] is True
        assert data["photo_real"] is True
        assert data["ultra"] is True


class TestGeneratedImage:
    """Tests for GeneratedImage model."""
    
    def test_from_dict(self):
        """Test creating GeneratedImage from API response."""
        data = {
            "id": "img-123",
            "url": "https://example.com/image.png",
            "generated_at": "2024-01-15T10:00:00Z",
            "status": "complete",
            "width": 1024,
            "height": 768,
            "nsfw": False,
            "seed": 42
        }
        image = GeneratedImage.from_dict(data)
        
        assert image.id == "img-123"
        assert image.url == "https://example.com/image.png"
        assert image.width == 1024
        assert image.height == 768
        assert image.seed == 42


class TestGenerationResult:
    """Tests for GenerationResult model."""
    
    def test_from_dict_with_images(self):
        """Test creating GenerationResult with images."""
        data = {
            "generation_id": "gen-456",
            "status": "complete",
            "images": [
                {"id": "img-1", "url": "https://example.com/1.png", "generated_at": "2024-01-15T10:00:00Z"},
                {"id": "img-2", "url": "https://example.com/2.png", "generated_at": "2024-01-15T10:00:00Z"},
            ]
        }
        result = GenerationResult.from_dict(data)
        
        assert result.generation_id == "gen-456"
        assert result.status == "complete"
        assert len(result.images) == 2
        assert result.images[0].id == "img-1"


class TestSEOImageConfig:
    """Tests for SEOImageConfig model."""
    
    def test_generate_prompt(self):
        """Test SEO prompt generation."""
        config = SEOImageConfig(
            title="Best Coffee Makers 2024",
            alt_text="Coffee maker comparison",
            focus_keyword="coffee maker",
            add_text_overlay=True
        )
        prompt = config.generate_prompt()
        
        assert "coffee maker" in prompt.lower()
        assert "text overlay" in prompt.lower()
    
    def test_generate_filename(self):
        """Test SEO filename generation."""
        config = SEOImageConfig(
            title="Best Coffee Makers 2024",
            alt_text="Coffee maker comparison",
            focus_keyword="coffee maker",
            folder="product-images"
        )
        filename = config.generate_filename()
        
        assert filename.startswith("product-images/")
        assert filename.endswith(".webp")
        assert "coffee-maker" in filename.lower()


class TestUtils:
    """Tests for utility functions."""
    
    def test_generate_seo_filename(self):
        """Test SEO filename generation."""
        filename = generate_seo_filename(
            title="Best Coffee Makers 2024",
            focus_keyword="coffee maker"
        )
        
        assert filename.endswith(".webp")
        assert "coffee-maker" in filename
        assert " " not in filename
    
    def test_generate_alt_text(self):
        """Test alt text generation."""
        alt = generate_alt_text(
            title="Ultimate Guide to Espresso",
            focus_keyword="espresso machine"
        )
        
        assert len(alt) <= 125
        assert "espresso" in alt.lower()
    
    def test_build_image_prompt(self):
        """Test prompt building."""
        prompt, negative = build_image_prompt(
            base_subject="modern office desk",
            style="professional photography",
            mood="bright and airy",
            color_palette=["blue", "white", "gray"]
        )
        
        assert "modern office desk" in prompt
        assert "professional photography" in prompt
        assert "blue" in prompt
        assert "blurry" in negative
        assert "watermark" in negative
    
    def test_calculate_aspect_ratio(self):
        """Test aspect ratio calculation."""
        assert calculate_aspect_ratio(1920, 1080) == "16:9"
        assert calculate_aspect_ratio(1024, 1024) == "1:1"
        assert calculate_aspect_ratio(768, 1024) == "3:4"
    
    def test_get_dimensions_for_ratio(self):
        """Test dimension calculation from ratio."""
        width, height = get_dimensions_for_ratio("16:9", 1024)
        assert width == 1024
        assert height == 576
    
    def test_validate_dimensions(self):
        """Test dimension validation."""
        assert validate_dimensions(512, 512) is True
        assert validate_dimensions(2048, 2048) is True
        assert validate_dimensions(31, 512) is False
        assert validate_dimensions(512, 3000) is False
    
    def test_calculate_token_cost(self):
        """Test token cost estimation."""
        cost = calculate_token_cost(
            num_images=1,
            width=512,
            height=512,
            steps=30
        )
        assert cost > 0
        
        # Alchemy should increase cost
        cost_alchemy = calculate_token_cost(
            num_images=1,
            width=512,
            height=512,
            steps=30,
            alchemy=True
        )
        assert cost_alchemy > cost


class TestImageBatchProcessor:
    """Tests for ImageBatchProcessor."""
    
    def test_add_image(self, tmp_path):
        """Test adding images to batch."""
        processor = ImageBatchProcessor(str(tmp_path))
        
        info = processor.add_image(
            image_url="https://example.com/img1.png",
            filename="test-image.webp",
            alt_text="Test image",
            metadata={"keyword": "test"}
        )
        
        assert info["filename"] == "test-image.webp"
        assert info["alt_text"] == "Test image"
        assert len(processor.processed) == 1
    
    def test_get_manifest(self, tmp_path):
        """Test getting batch manifest."""
        processor = ImageBatchProcessor(str(tmp_path))
        processor.add_image("https://example.com/1.png", "img1.webp", "Alt 1")
        processor.add_image("https://example.com/2.png", "img2.webp", "Alt 2")
        
        manifest = processor.get_manifest()
        
        assert manifest["total_images"] == 2
        assert len(manifest["images"]) == 2
    
    def test_generate_wordpress_import(self, tmp_path):
        """Test WordPress import generation."""
        processor = ImageBatchProcessor(str(tmp_path))
        processor.add_image("https://example.com/1.png", "test.webp", "Test alt")
        
        wp_data = processor.generate_wordpress_import()
        
        assert len(wp_data) == 1
        assert wp_data[0]["type"] == "attachment"
        assert wp_data[0]["alt_text"] == "Test alt"


class TestErrors:
    """Tests for error classes."""
    
    def test_leonardo_error(self):
        """Test base Leonardo error."""
        err = LeonardoError("Something went wrong")
        assert str(err) == "Something went wrong"
    
    def test_authentication_error(self):
        """Test authentication error."""
        err = AuthenticationError("Invalid API key")
        assert isinstance(err, LeonardoError)
    
    def test_rate_limit_error(self):
        """Test rate limit error with retry info."""
        err = RateLimitError("Rate limit exceeded", retry_after=60)
        assert err.retry_after == 60
        assert "Rate limit exceeded" in str(err)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
