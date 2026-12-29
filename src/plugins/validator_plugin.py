"""Validator Plugin Interface for SEO/GEO Framework.
Provides abstract base class for creating custom validator plugins.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any


@dataclass
class ValidationResult:
    """Result of a validation operation.
    
    Attributes:
        is_valid: Whether the content passed validation
        errors: List of validation errors found
        warnings: List of validation warnings
        metadata: Additional metadata about the validation
    """
    is_valid: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def add_error(self, error: str) -> None:
        """Add an error to the result."""
        self.errors.append(error)
        self.is_valid = False
    
    def add_warning(self, warning: str) -> None:
        """Add a warning to the result."""
        self.warnings.append(warning)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert result to dictionary."""
        return {
            "is_valid": self.is_valid,
            "errors": self.errors,
            "warnings": self.warnings,
            "metadata": self.metadata
        }


class ValidatorPlugin(ABC):
    """Abstract base class for validator plugins.
    
    Validator plugins allow extending the framework with custom
    validation logic for different content types.
    """
    
    @abstractmethod
    def validate(self, content: str, options: Optional[Dict[str, Any]] = None) -> ValidationResult:
        """Validate the given content.
        
        Args:
            content: The content string to validate
            options: Optional validation options/configuration
            
        Returns:
            ValidationResult containing validation outcome
        """
        pass
    
    @abstractmethod
    def get_name(self) -> str:
        """Get the plugin name.
        
        Returns:
            The name of this validator plugin
        """
        pass
    
    @abstractmethod
    def get_version(self) -> str:
        """Get the plugin version.
        
        Returns:
            Version string in semantic versioning format
        """
        pass
    
    def get_supported_types(self) -> List[str]:
        """Get list of supported content types.
        
        Override this method to specify which content types
        this validator can process.
        
        Returns:
            List of supported content type identifiers
        """
        return ["text"]
    
    def get_description(self) -> str:
        """Get plugin description.
        
        Returns:
            Human-readable description of the plugin
        """
        return f"{self.get_name()} v{self.get_version()} - Validator Plugin"
    
    def can_validate(self, content_type: str) -> bool:
        """Check if this validator supports a content type.
        
        Args:
            content_type: The content type to check
            
        Returns:
            True if this validator can handle the content type
        """
        return content_type in self.get_supported_types()
    
    def initialize(self, config: Optional[Dict[str, Any]] = None) -> None:
        """Initialize the plugin with configuration.
        
        Override this method to perform setup operations.
        
        Args:
            config: Optional configuration dictionary
        """
        pass
    
    def cleanup(self) -> None:
        """Clean up plugin resources.
        
        Override this method to perform cleanup operations.
        """
        pass
