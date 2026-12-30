"""
Validation and security module for Leonardo AI client.

Provides schema validation, input sanitization, and security checks
for Leonardo AI API requests and responses.
"""

import re
import json
from typing import Any, Dict, List, Optional, Union, Tuple
from datetime import datetime
from urllib.parse import urlparse

from .errors import ValidationError, SecurityError


class SchemaValidator:
    """Validates data against predefined schemas."""
    
    @staticmethod
    def validate_image_generation_params(params: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
        """
        Validate parameters for image generation.
        
        Args:
            params: Dictionary of parameters for image generation
            
        Returns:
            Tuple of (is_valid, error_message)
        """
        required_fields = ['prompt']
        
        # Check required fields
        for field in required_fields:
            if field not in params:
                return False, f"Missing required field: {field}"
        
        # Validate prompt
        prompt = params.get('prompt', '')
        if not isinstance(prompt, str):
            return False, "Prompt must be a string"
        if len(prompt.strip()) == 0:
            return False, "Prompt cannot be empty"
        if len(prompt) > 5000:
            return False, "Prompt exceeds maximum length of 5000 characters"
        
        # Validate width and height if provided
        width = params.get('width')
        height = params.get('height')
        
        if width is not None:
            if not isinstance(width, int):
                return False, "Width must be an integer"
            if width < 256 or width > 2048:
                return False, "Width must be between 256 and 2048"
            if width % 64 != 0:
                return False, "Width must be divisible by 64"
        
        if height is not None:
            if not isinstance(height, int):
                return False, "Height must be an integer"
            if height < 256 or height > 2048:
                return False, "Height must be between 256 and 2048"
            if height % 64 != 0:
                return False, "Height must be divisible by 64"
        
        # Validate modelId if provided
        model_id = params.get('modelId')
        if model_id is not None:
            if not isinstance(model_id, str):
                return False, "modelId must be a string"
            if len(model_id.strip()) == 0:
                return False, "modelId cannot be empty"
        
        # Validate negative prompt if provided
        negative_prompt = params.get('negative_prompt')
        if negative_prompt is not None:
            if not isinstance(negative_prompt, str):
                return False, "negative_prompt must be a string"
            if len(negative_prompt) > 5000:
                return False, "Negative prompt exceeds maximum length of 5000 characters"
        
        # Validate number of images if provided
        num_images = params.get('num_images', 1)
        if not isinstance(num_images, int):
            return False, "num_images must be an integer"
        if num_images < 1 or num_images > 10:
            return False, "num_images must be between 1 and 10"
        
        return True, None
    
    @staticmethod
    def validate_upscale_params(params: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
        """
        Validate parameters for image upscaling.
        
        Args:
            params: Dictionary of parameters for upscaling
            
        Returns:
            Tuple of (is_valid, error_message)
        """
        required_fields = ['image_id', 'upscale_factor']
        
        for field in required_fields:
            if field not in params:
                return False, f"Missing required field: {field}"
        
        # Validate image_id
        image_id = params.get('image_id')
        if not isinstance(image_id, str):
            return False, "image_id must be a string"
        if len(image_id.strip()) == 0:
            return False, "image_id cannot be empty"
        
        # Validate upscale_factor
        upscale_factor = params.get('upscale_factor')
        if not isinstance(upscale_factor, (int, float)):
            return False, "upscale_factor must be a number"
        if upscale_factor < 1 or upscale_factor > 4:
            return False, "upscale_factor must be between 1 and 4"
        
        return True, None
    
    @staticmethod
    def validate_element_removal_params(params: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
        """
        Validate parameters for element removal.
        
        Args:
            params: Dictionary of parameters for element removal
            
        Returns:
            Tuple of (is_valid, error_message)
        """
        required_fields = ['image_id', 'mask_image']
        
        for field in required_fields:
            if field not in params:
                return False, f"Missing required field: {field}"
        
        # Validate image_id
        image_id = params.get('image_id')
        if not isinstance(image_id, str):
            return False, "image_id must be a string"
        if len(image_id.strip()) == 0:
            return False, "image_id cannot be empty"
        
        # Validate mask_image (should be base64 encoded string)
        mask_image = params.get('mask_image')
        if not isinstance(mask_image, str):
            return False, "mask_image must be a string"
        if len(mask_image) < 100:  # Minimum reasonable base64 length
            return False, "mask_image appears to be invalid base64"
        
        return True, None


class InputSanitizer:
    """Sanitizes input to prevent injection attacks and malformed data."""
    
    @staticmethod
    def sanitize_prompt(prompt: str) -> str:
        """
        Sanitize a prompt string to remove potentially harmful content.
        
        Args:
            prompt: Input prompt string
            
        Returns:
            Sanitized prompt string
        """
        if not isinstance(prompt, str):
            raise ValidationError("Prompt must be a string")
        
        # Trim whitespace
        prompt = prompt.strip()
        
        # Remove excessive whitespace
        prompt = re.sub(r'\s+', ' ', prompt)
        
        # Remove control characters (except newline and tab)
        prompt = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', prompt)
        
        # Limit length (already validated in SchemaValidator)
        if len(prompt) > 5000:
            prompt = prompt[:5000]
        
        return prompt
    
    @staticmethod
    def sanitize_filename(filename: str) -> str:
        """
        Sanitize a filename to prevent path traversal attacks.
        
        Args:
            filename: Input filename
            
        Returns:
            Sanitized filename
        """
        if not isinstance(filename, str):
            raise ValidationError("Filename must be a string")
        
        # Remove directory traversal attempts
        filename = re.sub(r'\.\./', '', filename)
        filename = re.sub(r'\.\.\\', '', filename)
        
        # Remove null bytes
        filename = filename.replace('\x00', '')
        
        # Remove control characters
        filename = re.sub(r'[\x00-\x1F\x7F]', '', filename)
        
        # Replace problematic characters
        filename = re.sub(r'[<>:"|?*/\\]', '_', filename)
        
        # Trim whitespace
        filename = filename.strip()
        
        # Ensure it's not empty
        if len(filename) == 0:
            raise ValidationError("Filename cannot be empty after sanitization")
        
        return filename
    
    @staticmethod
    def sanitize_url(url: str) -> str:
        """
        Sanitize a URL to prevent SSRF and other attacks.
        
        Args:
            url: Input URL
            
        Returns:
            Sanitized URL
        """
        if not isinstance(url, str):
            raise ValidationError("URL must be a string")
        
        url = url.strip()
        if not url:
            raise ValidationError("URL cannot be empty")
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in url):
            raise ValidationError("URL must not contain control characters")
        
        # Parse URL to check scheme and port
        try:
            parsed = urlparse(url)
            _ = parsed.port
        except ValueError as exc:
            raise ValidationError(f"Malformed URL: {exc}") from exc
        
        # Only allow http and https schemes
        if parsed.scheme not in ['http', 'https']:
            raise SecurityError(f"Invalid URL scheme: {parsed.scheme}. Only http and https are allowed.")
        
        # Check for localhost or private IP addresses (basic SSRF protection)
        hostname = parsed.hostname or ''
        if not hostname:
            raise ValidationError("URL must include a valid hostname")
        if hostname.lower() in ['localhost', '127.0.0.1', '::1']:
            raise SecurityError("Access to localhost is not allowed")
        
        # Check for private IP ranges
        if hostname.startswith('192.168.') or hostname.startswith('10.') or hostname.startswith('172.'):
            # More thorough check for 172.16.0.0/12
            if hostname.startswith('172.'):
                try:
                    second_octet = int(hostname.split('.')[1])
                    if 16 <= second_octet <= 31:
                        raise SecurityError("Access to private IP ranges is not allowed")
                except (IndexError, ValueError):
                    pass
        
        return url
    
    @staticmethod
    def sanitize_json(data: Union[str, Dict, List]) -> Dict[str, Any]:
        """
        Sanitize JSON data to prevent injection attacks.
        
        Args:
            data: JSON string or dict/list
            
        Returns:
            Sanitized dictionary
        """
        if isinstance(data, str):
            data = data.replace('\x00', '')
            try:
                parsed = json.loads(data)
            except json.JSONDecodeError as e:
                raise ValidationError(f"Invalid JSON: {str(e)}")
        elif isinstance(data, (dict, list)):
            parsed = data
        else:
            raise ValidationError("Data must be JSON string, dict, or list")
        
        # Recursively sanitize strings in the structure
        def _sanitize(obj):
            if isinstance(obj, str):
                # Remove control characters from strings
                return re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', obj)
            elif isinstance(obj, dict):
                return {k: _sanitize(v) for k, v in obj.items()}
            elif isinstance(obj, list):
                return [_sanitize(item) for item in obj]
            else:
                return obj
        
        return _sanitize(parsed)


class SecurityChecker:
    """Performs security checks on requests and responses."""
    
    @staticmethod
    def check_api_key(api_key: str) -> bool:
        """
        Check if an API key appears to be valid format.
        
        Args:
            api_key: API key string
            
        Returns:
            True if format appears valid
        """
        if not isinstance(api_key, str):
            return False
        
        api_key = api_key.strip()
        
        # Leonardo API keys are typically alphanumeric with possible dashes
        # This is a basic format check
        if len(api_key) < 15 or len(api_key) > 100:
            return False
        
        # Should not contain whitespace
        if re.search(r'\s', api_key):
            return False
        
        # Should be mostly alphanumeric with possible special chars
        if not re.match(r'^[a-zA-Z0-9\-_\.]+$', api_key):
            return False
        
        return True
    
    @staticmethod
    def check_rate_limit(headers: Dict[str, str]) -> Tuple[bool, Optional[int]]:
        """
        Check rate limit headers from API response.
        
        Args:
            headers: Response headers dictionary
            
        Returns:
            Tuple of (is_within_limit, remaining_requests)
        """
        remaining = headers.get('X-RateLimit-Remaining')
        limit = headers.get('X-RateLimit-Limit')
        
        if remaining is not None:
            try:
                remaining_int = int(remaining)
                if remaining_int <= 0:
                    return False, 0
                return True, remaining_int
            except ValueError:
                pass
        
        return True, None
    
    @staticmethod
    def check_response_for_malicious_content(response_data: Dict[str, Any]) -> bool:
        """
        Check API response for potentially malicious content.
        
        Args:
            response_data: API response data
            
        Returns:
            True if response appears safe
        """
        # Check for common injection patterns in strings
        def _check_string(value: str) -> bool:
            if not isinstance(value, str):
                return True
            
            # Check for script tags
            if re.search(r'<script[^>]*>', value, re.IGNORECASE):
                return False
            
            # Check for JavaScript event handlers
            if re.search(r'on\w+\s*=', value, re.IGNORECASE):
                return False
            
            # Check for data URLs (could be malicious)
            if re.search(r'data:[^;]+;base64,', value, re.IGNORECASE):
                return False
            
            return True
        
        # Recursively check the response
        def _recursive_check(obj):
            if isinstance(obj, str):
                return _check_string(obj)
            elif isinstance(obj, dict):
                return all(_recursive_check(v) for v in obj.values())
            elif isinstance(obj, list):
                return all(_recursive_check(item) for item in obj)
            else:
                return True
        
        return _recursive_check(response_data)


class ValidationManager:
    """Main validation manager that coordinates all validation checks."""
    
    def __init__(self, strict_mode: bool = True):
        """
        Initialize validation manager.
        
        Args:
            strict_mode: If True, raises exceptions on validation failures.
                         If False, returns validation results.
        """
        self.strict_mode = strict_mode
        self.schema_validator = SchemaValidator()
        self.sanitizer = InputSanitizer()
        self.security_checker = SecurityChecker()
    
    def validate_image_generation(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """
        Validate and sanitize image generation parameters.
        
        Args:
            params: Image generation parameters
            
        Returns:
            Validated and sanitized parameters
        """
        # Validate schema
        is_valid, error = self.schema_validator.validate_image_generation_params(params)
        if not is_valid:
            if self.strict_mode:
                raise ValidationError(f"Image generation validation failed: {error}")
            else:
                return {'valid': False, 'error': error, 'params': params}
        
        # Sanitize inputs
        sanitized = params.copy()
        
        if 'prompt' in sanitized:
            sanitized['prompt'] = self.sanitizer.sanitize_prompt(sanitized['prompt'])
        
        if 'negative_prompt' in sanitized:
            sanitized['negative_prompt'] = self.sanitizer.sanitize_prompt(sanitized['negative_prompt'])
        
        if 'modelId' in sanitized and isinstance(sanitized['modelId'], str):
            sanitized['modelId'] = sanitized['modelId'].strip()
        
        return {'valid': True, 'params': sanitized}
    
    def validate_upscale_request(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """
        Validate and sanitize upscale request parameters.
        
        Args:
            params: Upscale parameters
            
        Returns:
            Validated and sanitized parameters
        """
        is_valid, error = self.schema_validator.validate_upscale_params(params)
        if not is_valid:
            if self.strict_mode:
                raise ValidationError(f"Upscale validation failed: {error}")
            else:
                return {'valid': False, 'error': error, 'params': params}
        
        # Sanitize inputs
        sanitized = params.copy()
        
        if 'image_id' in sanitized:
            sanitized['image_id'] = sanitized['image_id'].strip()
        
        return {'valid': True, 'params': sanitized}
    
    def validate_element_removal(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """
        Validate and sanitize element removal parameters.
        
        Args:
            params: Element removal parameters
            
        Returns:
            Validated and sanitized parameters
        """
        is_valid, error = self.schema_validator.validate_element_removal_params(params)
        if not is_valid:
            if self.strict_mode:
                raise ValidationError(f"Element removal validation failed: {error}")
            else:
                return {'valid': False, 'error': error, 'params': params}
        
        # Sanitize inputs
        sanitized = params.copy()
        
        if 'image_id' in sanitized:
            sanitized['image_id'] = sanitized['image_id'].strip()
        
        return {'valid': True, 'params': sanitized}
    
    def validate_api_key(self, api_key: str) -> bool:
        """
        Validate API key format.
        
        Args:
            api_key: API key string
            
        Returns:
            True if API key appears valid
        """
        is_valid = self.security_checker.check_api_key(api_key)
        
        if not is_valid and self.strict_mode:
            raise SecurityError("Invalid API key format")
        
        return is_valid
    
    def check_response_security(self, response_data: Dict[str, Any]) -> bool:
        """
        Check API response for security issues.
        
        Args:
            response_data: API response data
            
        Returns:
            True if response appears safe
        """
        is_safe = self.security_checker.check_response_for_malicious_content(response_data)
        
        if not is_safe and self.strict_mode:
            raise SecurityError("Response contains potentially malicious content")
        
        return is_safe


# Convenience functions
def validate_image_generation_params(params: Dict[str, Any], strict: bool = True) -> Dict[str, Any]:
    """Convenience function for validating image generation parameters."""
    validator = ValidationManager(strict_mode=strict)
    return validator.validate_image_generation(params)


def validate_upscale_params(params: Dict[str, Any], strict: bool = True) -> Dict[str, Any]:
    """Convenience function for validating upscale parameters."""
    validator = ValidationManager(strict_mode=strict)
    return validator.validate_upscale_request(params)


def validate_api_key(api_key: str, strict: bool = True) -> bool:
    """Convenience function for validating API key format."""
    validator = ValidationManager(strict_mode=strict)
    return validator.validate_api_key(api_key)
