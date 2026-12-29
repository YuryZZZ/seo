"""Base plugin classes for SEO/GEO Framework."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Callable, Tuple, Any


@dataclass
class PluginMetadata:
    """Plugin metadata container.
    
    Attributes:
        id: Unique plugin identifier (e.g., "my_company.seo_analyzer")
        name: Human-readable plugin name
        version: Semantic version string
        description: Brief plugin description
        author: Plugin author or organization
        dependencies: List of required plugin IDs
    """
    id: str
    name: str
    version: str
    description: str = ""
    author: str = ""
    dependencies: List[str] = field(default_factory=list)


class Plugin(ABC):
    """Abstract base class for all plugins.
    
    All plugins must inherit from this class and implement
    the required lifecycle methods.
    
    Attributes:
        metadata: PluginMetadata instance
        enabled: Whether plugin is currently enabled
    """
    
    metadata: PluginMetadata
    enabled: bool = False
    
    @abstractmethod
    def on_enable(self) -> None:
        """Called when plugin is enabled.
        
        Implement initialization logic here.
        """
        pass
    
    @abstractmethod
    def on_disable(self) -> None:
        """Called when plugin is disabled.
        
        Implement cleanup logic here.
        """
        pass
    
    def register_hooks(self) -> List[Tuple[str, Callable]]:
        """Return list of hook registrations.
        
        Returns:
            List of (hook_name, callback) tuples.
            Called automatically when plugin is enabled.
        """
        return []
    
    def get_config_schema(self) -> Optional[Dict[str, Any]]:
        """Return JSON schema for plugin configuration.
        
        Returns:
            JSON schema dict or None if no configuration needed.
        """
        return None
    
    def validate_config(self, config: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """Validate plugin configuration.
        
        Args:
            config: Configuration dictionary to validate
            
        Returns:
            Tuple of (is_valid, list_of_error_messages)
        """
        schema = self.get_config_schema()
        if not schema:
            return True, []
        
        # Basic validation - can be extended with jsonschema
        errors = []
        required = schema.get("required", [])
        for field in required:
            if field not in config:
                errors.append(f"Missing required field: {field}")
        
        return len(errors) == 0, errors
