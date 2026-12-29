"""Plugin Configuration for SEO/GEO Framework.
Provides configuration management for plugins with schema validation.
"""
from dataclasses import dataclass, field
from typing import Dict, Any, Optional, List
import json
import copy


@dataclass
class PluginConfig:
    """Configuration container for plugins.
    
    Attributes:
        plugin_id: Unique identifier for the plugin
        _config: Internal configuration dictionary
        _schema: JSON schema for validation
    """
    plugin_id: str
    _config: Dict[str, Any] = field(default_factory=dict)
    _schema: Dict[str, Any] = field(default_factory=dict)
    
    def get(self, key: str, default: Any = None) -> Any:
        """Get a configuration value by key.
        
        Args:
            key: Configuration key (supports dot notation)
            default: Default value if key not found
            
        Returns:
            Configuration value or default
        """
        keys = key.split('.')
        value = self._config
        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default
        return value
    
    def set(self, key: str, value: Any) -> None:
        """Set a configuration value.
        
        Args:
            key: Configuration key (supports dot notation)
            value: Value to set
        """
        keys = key.split('.')
        config = self._config
        for k in keys[:-1]:
            if k not in config:
                config[k] = {}
            config = config[k]
        config[keys[-1]] = value
    
    def delete(self, key: str) -> bool:
        """Delete a configuration key.
        
        Args:
            key: Configuration key to delete
            
        Returns:
            True if key was deleted, False if not found
        """
        keys = key.split('.')
        config = self._config
        for k in keys[:-1]:
            if k not in config:
                return False
            config = config[k]
        if keys[-1] in config:
            del config[keys[-1]]
            return True
        return False
    
    def validate(self) -> bool:
        """Validate configuration against schema.
        
        Returns:
            True if valid, False otherwise
        """
        if not self._schema:
            return True
        
        # Basic type validation against schema
        return self._validate_against_schema(self._config, self._schema)
    
    def _validate_against_schema(self, data: Any, schema: Dict[str, Any]) -> bool:
        """Recursively validate data against schema."""
        if not schema:
            return True
        
        schema_type = schema.get('type')
        
        if schema_type == 'object':
            if not isinstance(data, dict):
                return False
            properties = schema.get('properties', {})
            required = schema.get('required', [])
            
            for req_key in required:
                if req_key not in data:
                    return False
            
            for key, prop_schema in properties.items():
                if key in data:
                    if not self._validate_against_schema(data[key], prop_schema):
                        return False
            return True
        
        elif schema_type == 'string':
            return isinstance(data, str)
        elif schema_type == 'number':
            return isinstance(data, (int, float))
        elif schema_type == 'integer':
            return isinstance(data, int)
        elif schema_type == 'boolean':
            return isinstance(data, bool)
        elif schema_type == 'array':
            if not isinstance(data, list):
                return False
            items_schema = schema.get('items')
            if items_schema:
                return all(self._validate_against_schema(item, items_schema) for item in data)
            return True
        
        return True
    
    def merge(self, parent: 'PluginConfig') -> 'PluginConfig':
        """Merge with parent configuration.
        
        Args:
            parent: Parent configuration to merge with
            
        Returns:
            New merged PluginConfig instance
        """
        merged_config = copy.deepcopy(parent._config)
        self._deep_merge(merged_config, self._config)
        return PluginConfig(
            plugin_id=self.plugin_id,
            _config=merged_config,
            _schema=self._schema
        )
    
    def _deep_merge(self, base: Dict[str, Any], override: Dict[str, Any]) -> None:
        """Deep merge override into base dictionary."""
        for key, value in override.items():
            if key in base and isinstance(base[key], dict) and isinstance(value, dict):
                self._deep_merge(base[key], value)
            else:
                base[key] = value
    
    def to_dict(self) -> Dict[str, Any]:
        """Export configuration as dictionary.
        
        Returns:
            Copy of configuration dictionary
        """
        return copy.deepcopy(self._config)
    
    def to_json(self) -> str:
        """Export configuration as JSON string.
        
        Returns:
            JSON string representation
        """
        return json.dumps(self._config, indent=2)
    
    @classmethod
    def from_dict(cls, plugin_id: str, config: Dict[str, Any], schema: Dict[str, Any] = None) -> 'PluginConfig':
        """Create PluginConfig from dictionary.
        
        Args:
            plugin_id: Plugin identifier
            config: Configuration dictionary
            schema: Optional validation schema
            
        Returns:
            New PluginConfig instance
        """
        return cls(
            plugin_id=plugin_id,
            _config=copy.deepcopy(config),
            _schema=copy.deepcopy(schema) if schema else {}
        )
    
    @classmethod
    def from_json(cls, plugin_id: str, json_str: str, schema: Dict[str, Any] = None) -> 'PluginConfig':
        """Create PluginConfig from JSON string.
        
        Args:
            plugin_id: Plugin identifier
            json_str: JSON configuration string
            schema: Optional validation schema
            
        Returns:
            New PluginConfig instance
        """
        config = json.loads(json_str)
        return cls.from_dict(plugin_id, config, schema)
    
    def keys(self) -> List[str]:
        """Get all top-level configuration keys.
        
        Returns:
            List of keys
        """
        return list(self._config.keys())
    
    def __contains__(self, key: str) -> bool:
        """Check if key exists in configuration."""
        return self.get(key) is not None
    
    def __repr__(self) -> str:
        return f"PluginConfig(plugin_id='{self.plugin_id}', keys={len(self._config)})"
