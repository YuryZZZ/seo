"""
Base Field Automator Module for SEO/GEO Framework
Provides common automation methods for all field types.
"""

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Union
from dataclasses import dataclass
from enum import Enum
import re
import json
import logging
from datetime import datetime
try:
    from automation.base_automator import BaseAutomator
except ImportError:
    from ..base_automator import BaseAutomator

logger = logging.getLogger(__name__)


class AutomationLevel(Enum):
    """Automation level for fields."""
    AUTO = "auto"  # Fully automated, no human input
    SEMI = "semi"  # Requires human review/input
    MANUAL = "manual"  # Human-only


class FieldType(Enum):
    """Supported field types."""
    STRING = "string"
    INTEGER = "integer"
    FLOAT = "float"
    BOOLEAN = "boolean"
    URL = "url"
    DATETIME = "datetime"
    ARRAY = "array"
    OBJECT = "object"
    ENUM = "enum"
    TEXT = "text"


@dataclass
class ValidationResult:
    """Result of field validation."""
    is_valid: bool
    value: Any
    error_message: Optional[str] = None
    warnings: List[str] = None
    
    def __post_init__(self):
        if self.warnings is None:
            self.warnings = []


@dataclass
class FieldSpec:
    """Specification for a field."""
    field_id: str
    name: str
    field_type: FieldType
    automation_level: AutomationLevel
    required: bool = False
    max_length: Optional[int] = None
    min_value: Optional[Union[int, float]] = None
    max_value: Optional[Union[int, float]] = None
    options: Optional[List[str]] = None  # For enum fields
    default_value: Optional[Any] = None
    research_insight: Optional[str] = None
    agent_mapping: Optional[str] = None  # Which agent handles this field


    depends_on: Optional[List[str]] = None  # Field dependencies


class BaseFieldAutomator(ABC):
    """
    Base class for all field automators.
    Provides validation, type conversion, and error handling.
    """
    
    def __init__(self, spec: FieldSpec, logger_instance: Optional[logging.Logger] = None):
        self.spec = spec
        self.logger = logger_instance or logging.getLogger(f"{__name__}.{spec.field_id}")
    
    @abstractmethod
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        """
        Main automation method. Must be implemented by subclasses.
        
        Args:
            input_data: Input data dictionary
            context: Optional context from previous fields
            
        Returns:
            ValidationResult with validated/converted value
        """
        pass
    
    def validate_type(self, value: Any) -> ValidationResult:
        """Validate field type."""
        try:
            if self.spec.field_type == FieldType.STRING:
                if not isinstance(value, str):
                    return ValidationResult(False, None, f"Expected string, got {type(value).__name__}")
                if self.spec.max_length and len(value) > self.spec.max_length:
                    return ValidationResult(False, None, f"String exceeds max length {self.spec.max_length}")
                return ValidationResult(True, value)
                
            elif self.spec.field_type == FieldType.INTEGER:
                if isinstance(value, str):
                    value = int(value)
                if not isinstance(value, int):
                    return ValidationResult(False, None, f"Expected integer, got {type(value).__name__}")
                if self.spec.min_value is not None and value < self.spec.min_value:
                    return ValidationResult(False, None, f"Value {value} below minimum {self.spec.min_value}")
                if self.spec.max_value is not None and value > self.spec.max_value:
                    return ValidationResult(False, None, f"Value {value} above maximum {self.spec.max_value}")
                return ValidationResult(True, value)
                
            elif self.spec.field_type == FieldType.FLOAT:
                if isinstance(value, str):
                    value = float(value)
                if not isinstance(value, (int, float)):
                    return ValidationResult(False, None, f"Expected float, got {type(value).__name__}")
                value = float(value)
                if self.spec.min_value is not None and value < self.spec.min_value:
                    return ValidationResult(False, None, f"Value {value} below minimum {self.spec.min_value}")
                if self.spec.max_value is not None and value > self.spec.max_value:
                    return ValidationResult(False, None, f"Value {value} above maximum {self.spec.max_value}")
                return ValidationResult(True, value)
                
            elif self.spec.field_type == FieldType.BOOLEAN:
                if isinstance(value, str):
                    value = value.lower() in ('true', '1', 'yes', 'on')
                return ValidationResult(True, bool(value))
                
            elif self.spec.field_type == FieldType.URL:
                if not isinstance(value, str):
                    return ValidationResult(False, None, f"Expected URL string, got {type(value).__name__}")
                url_pattern = re.compile(
                    r'^https?://'  # http or https
                    r'(?:\.[a-zA-Z]{2,})+'  # domain
                    r'(?:/.*)?$'  # optional path
                )
                if not url_pattern.match(value):
                    return ValidationResult(False, None, f"Invalid URL format: {value}")
                return ValidationResult(True, value)
                
            elif self.spec.field_type == FieldType.DATETIME:
                if isinstance(value, str):
                    # Try common formats
                    for fmt in ['%Y-%m-%d %H:%M:%S', '%Y-%m-%d', '%Y-%m-%dT%H:%M:%S']:
                        try:
                            value = datetime.strptime(value, fmt)
                            break
                        except ValueError:
                            continue
                if not isinstance(value, datetime):
                    return ValidationResult(False, None, f"Could not parse datetime: {value}")
                return ValidationResult(True, value)
                
            elif self.spec.field_type == FieldType.ARRAY:
                if isinstance(value, str):
                    # Try to parse as JSON array
                    try:
                        value = json.loads(value)
                    except json.JSONDecodeError:
                        # Split by comma
                        value = [item.strip() for item in value.split(',')]
                if not isinstance(value, list):
                    return ValidationResult(False, None, f"Expected array, got {type(value).__name__}")
                return ValidationResult(True, value)
                
            elif self.spec.field_type == FieldType.OBJECT:
                if isinstance(value, str):
                    try:
                        value = json.loads(value)
                    except json.JSONDecodeError:
                        return ValidationResult(False, None, f"Could not parse JSON object: {value}")
                if not isinstance(value, dict):
                    return ValidationResult(False, None, f"Expected object, got {type(value).__name__}")
                return ValidationResult(True, value)
                
            elif self.spec.field_type == FieldType.ENUM:
                if not self.spec.options:
                    return ValidationResult(False, None, "Enum field has no options defined")
                if value not in self.spec.options:
                    return ValidationResult(False, None, f"Value '{value}' not in allowed options: {self.spec.options}")
                return ValidationResult(True, value)
                
            elif self.spec.field_type == FieldType.TEXT:
                if not isinstance(value, str):
                    return ValidationResult(False, None, f"Expected text, got {type(value).__name__}")
                return ValidationResult(True, value)
                
            else:
                return ValidationResult(False, None, f"Unknown field type: {self.spec.field_type}")
                
        except Exception as e:
            return ValidationResult(False, None, f"Validation error: {str(e)}")
    
    def check_required(self, value: Any) -> ValidationResult:
        """Check if required field has value."""
        if self.spec.required and (value is None or value == ""):
            return ValidationResult(False, None, f"Required field {self.spec.name} is missing")
        return ValidationResult(True, value)
    
    def check_dependencies(self, input_data: Dict[str, Any]) -> ValidationResult:
        """Check if field dependencies are satisfied."""
        if not self.spec.depends_on:
            return ValidationResult(True, None)
        
        missing_deps = []
        for dep_field in self.spec.depends_on:
            if dep_field not in input_data or input_data[dep_field] is None:
                missing_deps.append(dep_field)
        
        if missing_deps:
            return ValidationResult(
                False, 
                None, 
                f"Missing dependencies: {', '.join(missing_deps)}"
            )
        
        return ValidationResult(True, None)
    
    def safe_automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        """
        Safe automation wrapper with error handling.
        """
        try:
            # Check dependencies first
            dep_result = self.check_dependencies(input_data)
            if not dep_result.is_valid:
                return dep_result
            
            # Run automation
            result = self.automate(input_data, context)
            
            # Validate type if automation succeeded
            if result.is_valid:
                type_result = self.validate_type(result.value)
                if not type_result.is_valid:
                    return type_result
                
                # Check required
                required_result = self.check_required(type_result.value)
                if not required_result.is_valid:
                    return required_result
                
                return ValidationResult(True, type_result.value, None, result.warnings)
            
            return result
            
        except Exception as e:
            self.logger.error(f"Automation error for {self.spec.field_id}: {str(e)}")
            return ValidationResult(False, None, f"Automation error: {str(e)}")


class FieldAutomatorRegistry:
    """Registry for field automators."""
    
    def __init__(self):
        self._automators: Dict[str, BaseFieldAutomator] = {}
    
    def register(self, field_id: str, automator: Any) -> None:
        """Register an automator for a field."""
        self._automators[field_id] = automator
        logger.info(f"Registered automator for field: {field_id}")
    
    def get(self, field_id: str) -> Optional[Any]:
        """Get automator for a field."""
        return self._automators.get(field_id)
    
    def automate_field(
        self, 
        field_id: str, 
        input_data: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None
    ) -> ValidationResult:
        """Automate a specific field."""
        automator = self.get(field_id)
        if not automator:
            return ValidationResult(False, None, f"No automator registered for field: {field_id}")
        
        if hasattr(automator, "safe_automate"):
            return automator.safe_automate(input_data, context)

        try:
            merged_context = dict(input_data or {})
            if context:
                merged_context.update(context)

            value = automator.automate(merged_context)
            val_func = getattr(automator, "validate", None)
            is_valid, err = (True, "")
            if callable(val_func):
                res = val_func(value)
                if isinstance(res, tuple):
                    is_valid, err = res
                else:
                    is_valid = bool(res)

            warnings = []
            score_func = getattr(automator, "score", None)
            if callable(score_func):
                score = score_func(value)
                if score < 0.5:
                    warnings.append(f"Low quality score: {score}")

            return ValidationResult(
                is_valid=is_valid,
                value=value,
                error_message=err if not is_valid else None,
                warnings=warnings
            )
        except Exception as e:
            logger.error(f"Automation error for {field_id}: {str(e)}")
            return ValidationResult(False, None, f"Automation error: {str(e)}")
    
    def automate_all(
        self, 
        input_data: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None
    ) -> Dict[str, ValidationResult]:
        """Automate all registered fields."""
        results = {}
        for field_id in self._automators:
            results[field_id] = self.automate_field(field_id, input_data, context)
        return results


# Global registry instance
registry = FieldAutomatorRegistry()


def register_automator(field_id: str, automator: Any) -> None:
    """Helper to register an automator in the global registry."""
    registry.register(field_id, automator)
