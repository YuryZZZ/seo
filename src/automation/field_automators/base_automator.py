"""
Base Automator for SEO/GEO Field Automation
All field automators inherit from this base class.
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, Optional, List, Tuple
from dataclasses import dataclass
from enum import Enum
import logging
import json
import inspect

class AutomationStatus(Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    VALIDATED = "validated"

@dataclass
class FieldResult:
    field_name: str
    field_value: Any
    status: AutomationStatus
    score: float
    confidence: float
    metadata: Dict[str, Any]
    errors: List[str]
    warnings: List[str]

class BaseAutomator(ABC):
    """Base class for all field automators."""
    
    def __init__(self, field_name: Optional[str] = None, field_config: Optional[Dict] = None):
        self.field_name = field_name or self.__class__.__name__
        self.field_config = field_config or {}
        self.logger = logging.getLogger(f"automator.{self.field_name}")
        self.history: List[FieldResult] = []
        self.required = bool(self.field_config.get("required", False))
        self.min_length = self.field_config.get("min_length")
        self.max_length = self.field_config.get("max_length")
        self.pattern = self.field_config.get("pattern")
        
    @abstractmethod
    def automate(self, context: Dict[str, Any]) -> Any:
        """Main automation logic. Must be implemented by subclasses."""
        pass
    
    @abstractmethod
    def validate(self, value: Any, context: Optional[Dict[str, Any]] = None) -> Tuple[bool, Any]:
        """Validate the field value. Returns (is_valid, errors)."""
        pass
    
    @abstractmethod
    def score(self, value: Any, context: Optional[Dict[str, Any]] = None) -> float:
        """Calculate quality score (0.0 - 1.0)."""
        pass
    
    def execute(self, context: Dict[str, Any]) -> FieldResult:
        """Execute full automation pipeline: automate -> validate -> score."""
        try:
            # Step 1: Automate
            raw_value = self.automate(context)
            value = raw_value.field_value if isinstance(raw_value, FieldResult) else raw_value
            
            # Step 2: Validate
            validate_params = inspect.signature(self.validate).parameters
            if len(validate_params) >= 2:
                validation_result = self.validate(value, context)
            else:
                validation_result = self.validate(value)
            is_valid, errors = self._normalize_validation_result(validation_result)
            
            # Step 3: Score
            score_params = inspect.signature(self.score).parameters
            if len(score_params) >= 2:
                quality_score = self.score(value, context)
            else:
                quality_score = self.score(value)
            
            # Build result
            result = FieldResult(
                field_name=self.field_name,
                field_value=value,
                status=AutomationStatus.VALIDATED if is_valid else AutomationStatus.FAILED,
                score=quality_score,
                confidence=self._calculate_confidence(context),
                metadata=self._build_metadata(context),
                errors=errors,
                warnings=self._check_warnings(value, context)
            )
            
            self.history.append(result)
            return result
            
        except Exception as e:
            self.logger.error(f"Automation failed for {self.field_name}: {str(e)}")
            return FieldResult(
                field_name=self.field_name,
                field_value=None,
                status=AutomationStatus.FAILED,
                score=0.0,
                confidence=0.0,
                metadata={"error": str(e)},
                errors=[str(e)],
                warnings=[]
            )

    @staticmethod
    def _normalize_validation_result(validation_result: Any) -> Tuple[bool, List[str]]:
        """Normalize validate() outputs into (is_valid, [errors...])."""
        if not isinstance(validation_result, tuple) or len(validation_result) != 2:
            return False, ["validate() must return a (bool, error) tuple"]

        is_valid, errors = validation_result
        if isinstance(errors, list):
            normalized_errors = [str(e) for e in errors if str(e).strip()]
        elif isinstance(errors, str):
            normalized_errors = [errors] if errors else []
        elif errors is None:
            normalized_errors = []
        else:
            normalized_errors = [str(errors)]

        return bool(is_valid), normalized_errors
    
    def _calculate_confidence(self, context: Dict[str, Any]) -> float:
        """Calculate confidence score based on available data."""
        data_points = len([v for v in context.values() if v is not None])
        total_points = len(context)
        return min(100.0, (data_points / max(1, total_points)) * 100)
    
    def _build_metadata(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Build metadata about the automation process."""
        return {
            "context_keys": list(context.keys()),
            "field_config": self.field_config,
            "automator_version": "1.0.0"
        }
    
    def _check_warnings(self, value: Any, context: Dict[str, Any]) -> List[str]:
        """Check for warnings about the field value."""
        warnings = []
        if value is None or value == "":
            warnings.append(f"Field {self.field_name} has empty value")
        if isinstance(value, str) and len(value) < 10:
            warnings.append(f"Field {self.field_name} value is very short")
        return warnings
    
    def get_history(self) -> List[FieldResult]:
        """Get automation history."""
        return self.history
    
    def export_result(self, result: FieldResult, format: str = "json") -> str:
        """Export result to specified format."""
        if format == "json":
            return json.dumps({
                "field_name": result.field_name,
                "field_value": result.field_value,
                "status": result.status.value,
                "score": result.score,
                "confidence": result.confidence,
                "metadata": result.metadata,
                "errors": result.errors,
                "warnings": result.warnings
            }, indent=2, default=str)
        return str(result)
