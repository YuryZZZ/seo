"""
Security configuration for Leonardo AI client.
"""

from typing import List, Dict, Any

# Allowed image dimensions
ALLOWED_DIMENSIONS = {
    'min_width': 256,
    'max_width': 2048,
    'min_height': 256,
    'max_height': 2048,
    'step': 64  # Must be divisible by this
}

# Maximum lengths for various fields
MAX_LENGTHS = {
    'prompt': 5000,
    'negative_prompt': 5000,
    'model_id': 100,
    'image_id': 100,
    'api_key': 100
}

# Rate limiting configuration
RATE_LIMITS = {
    'requests_per_minute': 60,
    'requests_per_hour': 1000,
    'concurrent_requests': 5
}

# Blocked patterns for security
BLOCKED_PATTERNS = [
    # SQL injection patterns
    r"(\%27)|(\')|(\-\-)|(\%23)|(#)",
    r"(?i)\b(union|select|insert|update|delete|drop|create|alter)\b",
    
    # XSS patterns
    r"<script[^>]*>.*?</script>",
    r"javascript:",
    r"on\w+\s*=",
    
    # Path traversal
    r"\.\./",
    r"\.\.\\",
    
    # Command injection
    r"[;&|`]",
    
    # SSRF patterns
    r"localhost",
    r"127\.0\.0\.1",
    r"0\.0\.0\.0",
    r"::1",
    r"192\.168\.\d+\.\d+",
    r"10\.\d+\.\d+\.\d+",
    r"172\.(1[6-9]|2[0-9]|3[0-1])\.\d+\.\d+"
]

# Allowed file extensions for uploads
ALLOWED_EXTENSIONS = {
    'images': ['.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp'],
    'masks': ['.png', '.jpg', '.jpeg']
}

# Security headers to enforce
SECURITY_HEADERS = {
    'Content-Security-Policy': "default-src 'self'; img-src https: data:;",
    'X-Content-Type-Options': 'nosniff',
    'X-Frame-Options': 'DENY',
    'X-XSS-Protection': '1; mode=block'
}

def get_security_config() -> Dict[str, Any]:
    """
    Get complete security configuration.
    
    Returns:
        Dictionary with all security configuration
    """
    return {
        'allowed_dimensions': ALLOWED_DIMENSIONS,
        'max_lengths': MAX_LENGTHS,
        'rate_limits': RATE_LIMITS,
        'blocked_patterns': BLOCKED_PATTERNS,
        'allowed_extensions': ALLOWED_EXTENSIONS,
        'security_headers': SECURITY_HEADERS
    }
