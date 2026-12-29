"""Credential Management for SEO/GEO Framework.

Securely manages API keys and passwords with hashing support.
Note: In production, use dedicated secret management services.
"""

import os
import hashlib
import secrets
from typing import Optional, Dict


class CredentialManager:
    """Manages API keys and password hashing."""
    
    def __init__(self) -> None:
        """Initialize the CredentialManager."""
        self._api_keys: Dict[str, str] = {}
        self._salt_length: int = 32
    
    def get_api_key(self, service: str) -> Optional[str]:
        """Retrieve API key for a service.
        
        Checks environment variables first, then internal cache.
        Expected env var format: {SERVICE}_API_KEY (uppercase)
        
        Args:
            service: Service name (e.g., 'google', 'bing')
            
        Returns:
            API key string or None if not found
        """
        if not service or not isinstance(service, str):
            return None
        
        env_var = f"{service.upper()}_API_KEY"
        
        # Check environment first
        env_key = os.environ.get(env_var)
        if env_key:
            return env_key
        
        # Check internal cache
        return self._api_keys.get(service.lower())
    
    def set_api_key(self, service: str, key: str) -> None:
        """Store API key for a service.
        
        Stores in internal cache only (session lifetime).
        For persistence, set environment variables externally.
        
        Args:
            service: Service name (e.g., 'google', 'bing')
            key: API key string
        """
        if not service or not isinstance(service, str):
            raise ValueError("Service name must be a non-empty string")
        if not key or not isinstance(key, str):
            raise ValueError("API key must be a non-empty string")
        
        self._api_keys[service.lower()] = key
    
    def hash_password(self, password: str) -> str:
        """Hash a password using PBKDF2 with random salt.
        
        Args:
            password: Plain text password
            
        Returns:
            Hashed password string (salt:hash format)
        """
        if not password or not isinstance(password, str):
            raise ValueError("Password must be a non-empty string")
        
        # Generate random salt
        salt = secrets.token_hex(self._salt_length)
        
        # Hash password with salt
        password_hash = hashlib.pbkdf2_hmac(
            'sha256',
            password.encode('utf-8'),
            salt.encode('utf-8'),
            100000  # iterations
        ).hex()
        
        # Return salt and hash combined
        return f"{salt}:{password_hash}"
    
    def verify_password(self, password: str, hashed: str) -> bool:
        """Verify a password against its hash.
        
        Args:
            password: Plain text password to verify
            hashed: Stored hash (salt:hash format)
            
        Returns:
            True if password matches, False otherwise
        """
        if not password or not isinstance(password, str):
            return False
        if not hashed or not isinstance(hashed, str):
            return False
        
        try:
            # Split stored hash into salt and hash
            salt, stored_hash = hashed.split(':', 1)
            
            # Hash provided password with same salt
            password_hash = hashlib.pbkdf2_hmac(
                'sha256',
                password.encode('utf-8'),
                salt.encode('utf-8'),
                100000
            ).hex()
            
            # Constant-time comparison to prevent timing attacks
            return secrets.compare_digest(password_hash, stored_hash)
        except (ValueError, AttributeError):
            return False
    
    def clear_stored_keys(self) -> None:
        """Clear all internally stored API keys."""
        self._api_keys.clear()
    
    def list_configured_services(self) -> list:
        """List services with configured API keys.
        
        Returns:
            List of service names with keys in environment or cache
        """
        services = set()
        
        # Check environment variables
        for key in os.environ:
            if key.endswith('_API_KEY'):
                service = key.replace('_API_KEY', '').lower()
                services.add(service)
        
        # Add cached services
        services.update(self._api_keys.keys())
        
        return sorted(list(services))
