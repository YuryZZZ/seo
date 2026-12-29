"""Configuration Validator for SEO/GEO Framework.

Validates configuration dictionaries against schemas with
support for required fields, type checking, and range validation.
"""

from dataclasses import dataclass
from typing import Dict, List, Any, Optional


@dataclass
class ConfigError:
    """Configuration validation error.
    
    Attributes:
        field: Configuration field path that failed validation
        message: Human-readable error description
        value: The invalid value that was provided
    """
    field: str
    message: str
    value: Any


class ConfigValidator:
    """Validate configuration dictionaries against schemas.
    
    Provides methods to validate configuration data for:
    - Required field presence
    - Type correctness
    - Value ranges
    """
    
    def __init__(self):
        self.errors: List[ConfigError] = []
    
    def validate(self, config: Dict, schema: Dict) -> List[ConfigError]:
        """Validate config against a comprehensive schema.
        
        Schema format:
        {
            "field_name": {
                "required": bool,
                "type": type,
                "min": number (optional),
                "max": number (optional)
            }
        }
        
        Args:
            config: Configuration dictionary to validate
            schema: Validation schema dictionary
            
        Returns:
            List of ConfigError objects (empty if valid)
        """
        self.errors = []
        
        for field, rules in schema.items():
            value = config.get(field)
            
            # Check required
            if rules.get("required", False) and value is None:
                self.errors.append(ConfigError(
                    field=field,
                    message=f"Required field '{field}' is missing",
                    value=None
                ))
                continue
            
            if value is None:
                continue
            
            # Check type
            expected_type = rules.get("type")
            if expected_type and not isinstance(value, expected_type):
                self.errors.append(ConfigError(
                    field=field,
                    message=f"Field '{field}' must be {expected_type.__name__}, got {type(value).__name__}",
                    value=value
                ))
                continue
            
            # Check range for numbers
            if isinstance(value, (int, float)):
                min_val = rules.get("min")
                max_val = rules.get("max")
                
                if min_val is not None and value < min_val:
                    self.errors.append(ConfigError(
                        field=field,
                        message=f"Field '{field}' must be >= {min_val}",
                        value=value
                    ))
                
                if max_val is not None and value > max_val:
                    self.errors.append(ConfigError(
                        field=field,
                        message=f"Field '{field}' must be <= {max_val}",
                        value=value
                    ))
        
        return self.errors
    
    def validate_required(self, config: Dict, fields: List[str]) -> List[ConfigError]:
        """Validate that required fields are present.
        
        Args:
            config: Configuration dictionary
            fields: List of required field names
            
        Returns:
            List of ConfigError for missing fields
        """
        self.errors = []
        
        for field in fields:
            if field not in config or config[field] is None:
                self.errors.append(ConfigError(
                    field=field,
                    message=f"Required field '{field}' is missing",
                    value=None
                ))
        
        return self.errors
    
    def validate_types(self, config: Dict, type_map: Dict[str, type]) -> List[ConfigError]:
        """Validate field types.
        
        Args:
            config: Configuration dictionary
            type_map: Dictionary mapping field names to expected types
            
        Returns:
            List of ConfigError for type mismatches
        """
        self.errors = []
        
        for field, expected_type in type_map.items():
            value = config.get(field)
            if value is not None and not isinstance(value, expected_type):
                self.errors.append(ConfigError(
                    field=field,
                    message=f"Field '{field}' must be {expected_type.__name__}, got {type(value).__name__}",
                    value=value
                ))
        
        return self.errors
    
    def validate_ranges(self, config: Dict, ranges: Dict[str, tuple]) -> List[ConfigError]:
        """Validate numeric ranges.
        
        Args:
            config: Configuration dictionary
            ranges: Dictionary mapping field names to (min, max) tuples
            
        Returns:
            List of ConfigError for out-of-range values
        """
        self.errors = []
        
        for field, (min_val, max_val) in ranges.items():
            value = config.get(field)
            
            if value is None:
                continue
            
            if not isinstance(value, (int, float)):
                self.errors.append(ConfigError(
                    field=field,
                    message=f"Field '{field}' must be numeric for range validation",
                    value=value
                ))
                continue
            
            if min_val is not None and value < min_val:
                self.errors.append(ConfigError(
                    field=field,
                    message=f"Field '{field}' must be >= {min_val}",
                    value=value
                ))
            
            if max_val is not None and value > max_val:
                self.errors.append(ConfigError(
                    field=field,
                    message=f"Field '{field}' must be <= {max_val}",
                    value=value
                ))
        
        return self.errors
    
    def is_valid(self, errors: Optional[List[ConfigError]] = None) -> bool:
        """Check if validation produced errors.
        
        Args:
            errors: Optional list of errors to check (uses self.errors if None)
            
        Returns:
            True if no errors, False otherwise
        """
        if errors is None:
            errors = self.errors
        return len(errors) == 0
