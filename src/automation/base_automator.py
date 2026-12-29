"""
Base automator class for field automation.
All field automators should inherit from this class.
"""

from abc import ABC, abstractmethod
from typing import Any, Dict, Optional, Tuple
import logging

logger = logging.getLogger(__name__)

class BaseAutomator(ABC):
    """Base class for all field automators."""
    
    def __init__(self, field_name: str, field_config: Dict[str, Any]):
        """
        Initialize the automator.
        
        Args:
            field_name: Name of the field being automated
            field_config: Configuration for this field
        """
        self.field_name = field_name
        self.field_config = field_config
        self.required = field_config.get('required', False)
        self.max_length = field_config.get('max_length')
        self.min_length = field_config.get('min_length')
        self.pattern = field_config.get('pattern')
        
    @abstractmethod
    def automate(self, context: Dict[str, Any]) -> Any:
        """
        Generate automated value for this field.
        
        Args:
            context: Context data including post content, metadata, etc.
            
        Returns:
            Automated value for the field
        """
        pass
    
    @abstractmethod
    def validate(self, value: Any) -> Tuple[bool, str]:
        """
        Validate the generated or provided value.
        
        Args:
            value: Value to validate
            
        Returns:
            Tuple of (is_valid, error_message)
        """
        pass
    
    @abstractmethod
    def score(self, value: Any) -> float:
        """
        Score the quality of the value (0.0 to 1.0).
        
        Args:
            value: Value to score
            
        Returns:
            Score between 0.0 and 1.0
        """
        pass
    
    def get_field_info(self) -> Dict[str, Any]:
        """Get information about this field."""
        return {
            'field_name': self.field_name,
            'required': self.required,
            'max_length': self.max_length,
            'min_length': self.min_length,
            'pattern': self.pattern
        }
