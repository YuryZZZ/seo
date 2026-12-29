"""Secret Manager for SEO/GEO Framework.

Secure storage and retrieval of sensitive configuration values.
Supports file-based and environment-based secret sources.
"""

import os
import json
from typing import Optional, Dict, List


class SecretManager:
    """Manage secrets from files and environment variables.
    
    Provides unified interface for accessing secrets stored in
    a secrets directory, environment variables, or JSON files.
    
    Args:
        secrets_dir: Directory containing secret files (default: ".secrets")
    """
    
    def __init__(self, secrets_dir: str = ".secrets"):
        self.secrets_dir = secrets_dir
        self._secrets_cache: Dict[str, str] = {}
        self._ensure_secrets_dir()
    
    def _ensure_secrets_dir(self) -> None:
        """Create secrets directory if it does not exist."""
        if not os.path.exists(self.secrets_dir):
            os.makedirs(self.secrets_dir, exist_ok=True)
    
    def _get_secret_path(self, name: str) -> str:
        """Get filesystem path for secret file.
        
        Args:
            name: Secret name
            
        Returns:
            Absolute path to secret file
        """
        return os.path.join(self.secrets_dir, name)
    
    def get_secret(self, name: str) -> Optional[str]:
        """Retrieve secret value by name.
        
        Checks cache first, then file system, then environment
        variables (prefixed with SECRET_).
        
        Args:
            name: Secret identifier
            
        Returns:
            Secret value or None if not found
        """
        # Check cache first
        if name in self._secrets_cache:
            return self._secrets_cache[name]
        
        # Check file
        secret_path = self._get_secret_path(name)
        if os.path.exists(secret_path):
            with open(secret_path, "r", encoding="utf-8") as f:
                value = f.read().strip()
                self._secrets_cache[name] = value
                return value
        
        # Check environment
        env_key = f"SECRET_{name.upper()}"
        value = os.environ.get(env_key)
        if value:
            self._secrets_cache[name] = value
            return value
        
        return None
    
    def set_secret(self, name: str, value: str) -> None:
        """Store secret value.
        
        Saves to file in secrets directory and updates cache.
        
        Args:
            name: Secret identifier
            value: Secret value to store
        """
        self._ensure_secrets_dir()
        secret_path = self._get_secret_path(name)
        with open(secret_path, "w", encoding="utf-8") as f:
            f.write(value)
        self._secrets_cache[name] = value
    
    def delete_secret(self, name: str) -> bool:
        """Delete secret by name.
        
        Removes from file system and cache if exists.
        
        Args:
            name: Secret identifier
            
        Returns:
            True if deleted, False if not found
        """
        secret_path = self._get_secret_path(name)
        deleted = False
        
        if os.path.exists(secret_path):
            os.remove(secret_path)
            deleted = True
        
        if name in self._secrets_cache:
            del self._secrets_cache[name]
            deleted = True
        
        return deleted
    
    def list_secrets(self) -> List[str]:
        """List all stored secret names.
        
        Returns:
            List of secret identifiers from files and cache
        """
        secrets = set()
        
        # From directory
        if os.path.exists(self.secrets_dir):
            for filename in os.listdir(self.secrets_dir):
                filepath = os.path.join(self.secrets_dir, filename)
                if os.path.isfile(filepath):
                    secrets.add(filename)
        
        # From cache (may have env-only secrets)
        secrets.update(self._secrets_cache.keys())
        
        return sorted(list(secrets))
    
    def load_from_env(self) -> Dict[str, str]:
        """Load all secrets from environment variables.
        
        Finds all variables prefixed with SECRET_ and returns
        them with the prefix removed.
        
        Returns:
            Dictionary of secret names to values
        """
        secrets = {}
        prefix = "SECRET_"
        
        for key, value in os.environ.items():
            if key.startswith(prefix):
                name = key[len(prefix):].lower()
                secrets[name] = value
                self._secrets_cache[name] = value
        
        return secrets
    
    def load_from_file(self, filepath: str) -> Dict[str, str]:
        """Load secrets from JSON file.
        
        Args:
            filepath: Path to JSON file containing secrets
            
        Returns:
            Dictionary of loaded secrets
            
        Raises:
            FileNotFoundError: If file does not exist
            json.JSONDecodeError: If file is not valid JSON
        """
        with open(filepath, "r", encoding="utf-8") as f:
            secrets = json.load(f)
        
        if not isinstance(secrets, dict):
            raise ValueError("Secrets file must contain a JSON object")
        
        # Update cache
        for name, value in secrets.items():
            self._secrets_cache[name] = str(value)
        
        return secrets
