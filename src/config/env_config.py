"""Environment Configuration Loader for SEO/GEO Framework.

Loads configuration from environment variables with type conversion
and prefix filtering.
"""

import os
from dataclasses import dataclass
from typing import Optional, List


@dataclass
class EnvConfig:
    """Standard environment configuration."""
    debug: bool
    log_level: str
    api_timeout: int
    max_retries: int


class ConfigLoader:
    """Load and manage environment-based configuration.
    
    Loads environment variables filtered by prefix, with type conversion
    utilities for common data types.
    
    Args:
        env_prefix: Prefix for environment variables to load (default: "SEO_")
    """
    
    def __init__(self, env_prefix: str = "SEO_"):
        self.env_prefix = env_prefix
        self._cache: Dict[str, str] = {}
    
    def load(self) -> EnvConfig:
        """Load standard environment configuration.
        
        Returns:
            EnvConfig with values from environment variables.
        """
        return EnvConfig(
            debug=self.get_bool("DEBUG", False),
            log_level=self.get("LOG_LEVEL", "INFO"),
            api_timeout=self.get_int("API_TIMEOUT", 30),
            max_retries=self.get_int("MAX_RETRIES", 3)
        )
    
    def get(self, key: str, default: Optional[str] = None) -> Optional[str]:
        """Get raw string value from environment.
        
        Args:
            key: Variable name (without prefix)
            default: Default if not found
            
        Returns:
            String value or default
        """
        full_key = f"{self.env_prefix}{key}"
        return os.environ.get(full_key, default)
    
    def require(self, key: str) -> str:
        """Get required value, raise if missing.
        
        Args:
            key: Variable name (without prefix)
            
        Returns:
            String value
            
        Raises:
            ValueError: If environment variable is not set
        """
        value = self.get(key)
        if value is None:
            raise ValueError(f"Required env var {self.env_prefix}{key} not set")
        return value
    
    def get_int(self, key: str, default: int) -> int:
        """Get integer value from environment.
        
        Args:
            key: Variable name (without prefix)
            default: Default if not found
            
        Returns:
            Integer value
        """
        value = self.get(key)
        if value is None:
            return default
        try:
            return int(value)
        except ValueError:
            return default
    
    def get_bool(self, key: str, default: bool) -> bool:
        """Get boolean value from environment.
        
        Recognizes: true, yes, 1, on as True; false, no, 0, off as False.
        
        Args:
            key: Variable name (without prefix)
            default: Default if not found
            
        Returns:
            Boolean value
        """
        value = self.get(key)
        if value is None:
            return default
        return value.lower() in ("true", "yes", "1", "on")
    
    def get_list(self, key: str, default: List[str]) -> List[str]:
        """Get comma-separated list from environment.
        
        Args:
            key: Variable name (without prefix)
            default: Default if not found
            
        Returns:
            List of trimmed string values
        """
        value = self.get(key)
        if value is None:
            return default
        return [item.strip() for item in value.split(",") if item.strip()]


# Import Dict for type hints in cache
from typing import Dict
