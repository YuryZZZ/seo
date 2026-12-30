"""Authentication Manager for SEO/GEO Framework.

Handles API key management, credential validation, and header
generation for various authentication schemes (Bearer, OAuth2, etc.).
"""

import logging
from typing import Dict, Optional, Any
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)


@dataclass
class Credentials:
    """Container for API credentials."""
    api_key: Optional[str] = None
    api_secret: Optional[str] = None
    access_token: Optional[str] = None
    refresh_token: Optional[str] = None
    expires_at: Optional[datetime] = None
    extra: Dict[str, Any] = field(default_factory=dict)


class APIAuthManager:
    """Manages authentication for API clients.
    
    Supports multiple auth schemes:
    - Bearer token (API key)
    - OAuth2 (with refresh)
    - Custom header auth
    
    Attributes:
        credentials: Stored credentials
        auto_refresh: Whether to auto-refresh OAuth tokens
    """
    
    def __init__(
        self,
        api_key: Optional[str] = None,
        api_secret: Optional[str] = None,
        access_token: Optional[str] = None,
        auth_scheme: str = "bearer"
    ):
        """Initialize auth manager.
        
        Args:
            api_key: API key for Bearer auth
            api_secret: API secret for HMAC or OAuth
            access_token: OAuth access token
            auth_scheme: Auth scheme to use (bearer, oauth2, basic)
        """
        self.credentials = Credentials(
            api_key=api_key,
            api_secret=api_secret,
            access_token=access_token
        )
        self.auth_scheme = auth_scheme.lower()
        self.auto_refresh = False
        self._refresh_callback = None
        
    def get_auth_headers(self) -> Dict[str, str]:
        """Generate authentication headers for requests.
        
        Returns:
            Dictionary of HTTP headers for authentication
            
        Raises:
            ValueError: If credentials are invalid for scheme
        """
        if self.auth_scheme == "bearer":
            token = self.credentials.access_token or self.credentials.api_key
            if not token:
                raise ValueError("Bearer auth requires api_key or access_token")
            return {"Authorization": f"Bearer {token}"}
            
        elif self.auth_scheme == "basic":
            import base64
            if not self.credentials.api_key or not self.credentials.api_secret:
                raise ValueError("Basic auth requires api_key and api_secret")
            credentials = f"{self.credentials.api_key}:{self.credentials.api_secret}"
            encoded = base64.b64encode(credentials.encode()).decode()
            return {"Authorization": f"Basic {encoded}"}
            
        elif self.auth_scheme == "api_key":
            if not self.credentials.api_key:
                raise ValueError("API key auth requires api_key")
            return {"X-API-Key": self.credentials.api_key}
            
        elif self.auth_scheme == "custom":
            return self.credentials.extra.get("headers", {})
            
        else:
            raise ValueError(f"Unknown auth scheme: {self.auth_scheme}")
    
    def validate_credentials(self) -> bool:
        """Validate that credentials are present and properly formatted.
        
        Returns:
            True if credentials are valid for the auth scheme
        """
        try:
            if self.auth_scheme == "bearer":
                return bool(self.credentials.access_token or self.credentials.api_key)
            elif self.auth_scheme == "basic":
                return bool(self.credentials.api_key and self.credentials.api_secret)
            elif self.auth_scheme == "api_key":
                return bool(self.credentials.api_key)
            elif self.auth_scheme == "oauth2":
                return bool(self.credentials.access_token)
            elif self.auth_scheme == "custom":
                return bool(self.credentials.extra.get("headers"))
            return False
        except Exception as e:
            logger.warning(f"Credential validation failed: {e}")
            return False
    
    def is_token_expired(self, buffer_seconds: int = 60) -> bool:
        """Check if OAuth token is expired or about to expire.
        
        Args:
            buffer_seconds: Consider expired if within this many seconds
            
        Returns:
            True if token is expired or None
        """
        if not self.credentials.expires_at:
            return self.credentials.access_token is None
        expires_at = self.credentials.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        else:
            expires_at = expires_at.astimezone(timezone.utc)
        return datetime.now(timezone.utc) >= (expires_at - timedelta(seconds=buffer_seconds))
    
    def set_refresh_callback(self, callback) -> None:
        """Set callback function for token refresh.
        
        Args:
            callback: Async or sync function that returns new access_token
        """
        self._refresh_callback = callback
        self.auto_refresh = callback is not None
    
    async def refresh_if_needed(self) -> bool:
        """Refresh token if expired and auto_refresh enabled.
        
        Returns:
            True if token is now valid
        """
        if not self.is_token_expired():
            return True
            
        if not self.auto_refresh or not self._refresh_callback:
            logger.warning("Token expired but no refresh mechanism configured")
            return False
        
        try:
            if asyncio.iscoroutinefunction(self._refresh_callback):
                new_token = await self._refresh_callback()
            else:
                new_token = self._refresh_callback()
            
            self.credentials.access_token = new_token
            logger.info("Token refreshed successfully")
            return True
        except Exception as e:
            logger.error(f"Token refresh failed: {e}")
            return False
    
    def update_credentials(self, **kwargs) -> None:
        """Update stored credentials.
        
        Args:
            **kwargs: Credential fields to update
        """
        for key, value in kwargs.items():
            if hasattr(self.credentials, key):
                setattr(self.credentials, key, value)
                logger.debug(f"Updated credential: {key}")
            else:
                self.credentials.extra[key] = value
    
    def clear_credentials(self) -> None:
        """Clear all stored credentials."""
        self.credentials = Credentials()
        logger.info("Credentials cleared")
