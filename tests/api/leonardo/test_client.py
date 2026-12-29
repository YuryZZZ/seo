"""Tests for LeonardoClient."""

import pytest
from unittest.mock import Mock, patch, AsyncMock
import os

from src.api.leonardo.client import LeonardoClient
from src.api.leonardo.models import (
    GenerationRequest,
    GenerationResponse,
    UpscaleRequest,
    UpscaleResponse,
    RemoveBackgroundRequest,
    RemoveBackgroundResponse,
    DatasetCreateRequest,
    DatasetCreateResponse,
    DatasetItem,
    ModelInfo,
    UserInfo,
    GenerationStatus
)


class TestLeonardoClient:
    """Test LeonardoClient."""
    
    def setup_method(self):
        """Set up test fixtures."""
        self.api_key = "test_api_key_123"
        self.client = LeonardoClient(api_key=self.api_key)
    
    def teardown_method(self):
        """Clean up after tests."""
        if hasattr(self, 'client'):
            self.client.close()
    
    def test_init_with_api_key(self):
        """Test initialization with API key."""
        client = LeonardoClient(api_key="test_key")
        assert client.api_key == "test_key"
        client.close()
    
    def test_init_with_env_var(self, monkeypatch):
        """Test initialization with environment variable."""
        monkeypatch.setenv("LEONARDO_API_KEY", "env_key")
        client = LeonardoClient()
        assert client.api_key == "env_key"
        client.close()
    
    def test_init_no_api_key(self):
        """Test initialization without API key raises error."""
        # Temporarily remove env var if it exists
        original_key = os.environ.get("LEONARDO_API_KEY")
        if original_key:
            del os.environ["LEONARDO_API_KEY"]
        
        try:
            with pytest.raises(ValueError, match="API key is required"):
                LeonardoClient()
        finally:
            # Restore env var
            if original_key:
                os.environ["LEONARDO_API_KEY"] = original_key
    
    def test_make_request_success(self):
        """Test successful API request."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"success": True}
        
        with patch.object(self.client.client, 'request', return_value=mock_response) as mock_request:
            result = self.client._make_request("GET", "/test")
            
            mock_request.assert_called_once_with(
                method="GET",
                url="/test",
                json=None,
                params=None
            )
            assert result == {"success": True}
    
    def test_make_request_http_error(self):
        """Test API request with HTTP error."""
        mock_response = Mock()
        mock_response.status_code = 400
        mock_response.text = "Bad Request"
        
        with patch.object(self.client.client, 'request', side_effect=Exception("HTTP error")):
            with pytest.raises(Exception):
                self.client._make_request("GET", "/test")
    
    @patch.object(LeonardoClient, '_make_request')
    def test_generate_image(self, mock_make_request):
        """Test image generation."""
        # Mock initial generation response
        mock_make_request.return_value = {
            "sdGenerationJob": {
                "generationId": "gen_123"
            }
        }
        
        # Mock polling response
        mock_make_request.side_effect = [
            {"sdGenerationJob": {"generationId": "gen_123"}},
            {
                "generations_by_pk": {
                    "status": "COMPLETE",
                    "generated_images": [{"url": "https://example.com/image.jpg"}]
                }
            }
        ]
        
        request = GenerationRequest(
            prompt="A beautiful sunset",
            width=512,
            height=512,
            steps=30
        )
        
        response = self.client.generate_image(request)
        
        assert isinstance(response, GenerationResponse)
        assert response.generation_id == "gen_123"
        assert response.status == GenerationStatus.COMPLETE
        assert response.image_url == "https://example.com/image.jpg"
    
    @patch.object(LeonardoClient, '_make_request')
    def test_upscale_image(self, mock_make_request):
        """Test image upscaling."""
        # Mock initial upscale response
        mock_make_request.return_value = {
            "upscalerJobId": "upscale_123"
        }
        
        # Mock polling response
        mock_make_request.side_effect = [
            {"upscalerJobId": "upscale_123"},
            {
                "status": "COMPLETE",
                "url": "https://example.com/upscaled.jpg"
            }
        ]
        
        request = UpscaleRequest(
            image_id="img_123",
            upscale_factor=2
        )
        
        response = self.client.upscale_image(request)
        
        assert isinstance(response, UpscaleResponse)
        assert response.upscale_id == "upscale_123"
        assert response.status == GenerationStatus.COMPLETE
        assert response.image_url == "https://example.com/upscaled.jpg"
    
    @patch.object(LeonardoClient, '_make_request')
    def test_remove_background(self, mock_make_request):
        """Test background removal."""
        # Mock initial response
        mock_make_request.return_value = {
            "jobId": "bg_removal_123"
        }
        
        # Mock polling response
        mock_make_request.side_effect = [
            {"jobId": "bg_removal_123"},
            {
                "status": "COMPLETE",
                "url": "https://example.com/no_bg.jpg"
            }
        ]
        
        request = RemoveBackgroundRequest(
            image_id="img_123"
        )
        
        response = self.client.remove_background(request)
        
        assert isinstance(response, RemoveBackgroundResponse)
        assert response.job_id == "bg_removal_123"
        assert response.status == GenerationStatus.COMPLETE
        assert response.image_url == "https://example.com/no_bg.jpg"
    
    @patch.object(LeonardoClient, '_make_request')
    def test_create_dataset(self, mock_make_request):
        """Test dataset creation."""
        mock_make_request.return_value = {
            "id": "dataset_123",
            "name": "Test Dataset"
        }
        
        request = DatasetCreateRequest(
            name="Test Dataset",
            description="A test dataset"
        )
        
        response = self.client.create_dataset(request)
        
        assert isinstance(response, DatasetCreateResponse)
        assert response.dataset_id == "dataset_123"
        assert response.name == "Test Dataset"
    
    @patch.object(LeonardoClient, '_make_request')
    def test_get_models(self, mock_make_request):
        """Test getting available models."""
        mock_make_request.return_value = {
            "custom_models": [
                {
                    "id": "model_1",
                    "name": "Leonardo Creative",
                    "description": "Creative model",
                    "createdAt": "2024-01-01",
                    "updatedAt": "2024-01-02"
                }
            ]
        }
        
        models = self.client.get_models()
        
        assert len(models) == 1
        assert isinstance(models[0], ModelInfo)
        assert models[0].id == "model_1"
        assert models[0].name == "Leonardo Creative"
    
    @patch.object(LeonardoClient, '_make_request')
    def test_get_user_info(self, mock_make_request):
        """Test getting user information."""
        mock_make_request.return_value = {
            "id": "user_123",
            "username": "testuser",
            "email": "test@example.com",
            "subscriptionTier": "PRO",
            "remaining_credits": 150.5
        }
        
        user_info = self.client.get_user_info()
        
        assert isinstance(user_info, UserInfo)
        assert user_info.user_id == "user_123"
        assert user_info.username == "testuser"
        assert user_info.email == "test@example.com"
        assert user_info.subscription_tier == "PRO"
        assert user_info.credits == 150.5
    
    def test_context_manager(self):
        """Test client as context manager."""
        with LeonardoClient(api_key="test_key") as client:
            assert isinstance(client, LeonardoClient)
            # Client should be open
            assert client.client is not None
        
        # Client should be closed after context manager
        # Note: httpx client doesn't expose a closed property, so we can't directly test
    
    def test_close(self):
        """Test closing client."""
        client = LeonardoClient(api_key="test_key")
        client.close()
        # Should not raise any errors
