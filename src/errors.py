from typing import Any, Dict, Optional

class LeonardoError(Exception):
    """Base error class for all Leonardo-related errors."""
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        self.message = message
        self.details = details or {}
        super().__init__(message)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "message": self.message,
            "details": self.details,
            "error_type": "leonardo_error"
        }

class ValidationError(LeonardoError):
    """Raised when input validation fails."""
    def __init__(self, message: str, field: Optional[str] = None, value: Any = None):
        super().__init__(message)
        self.field = field
        self.value = value
        self.error_type = "validation_error"
        
    def to_dict(self) -> Dict[str, Any]:
        """Convert error to dictionary for API responses."""
        result = super().to_dict()
        result.update({
            "field": self.field,
            "value": str(self.value) if self.value is not None else None,
        })
        return result

class SecurityError(LeonardoError):
    """Raised when security checks fail."""
    def __init__(self, message: str, severity: str = "medium"):
        super().__init__(message)
        self.severity = severity
        self.error_type = "security_error"
        
    def to_dict(self) -> Dict[str, Any]:
        """Convert error to dictionary for API responses."""
        result = super().to_dict()
        result["severity"] = self.severity
        return result

class RateLimitError(LeonardoError):
    """Raised when rate limits are exceeded."""
    def __init__(self, message: str, retry_after: Optional[int] = None):
        super().__init__(message)
        self.retry_after = retry_after
        self.error_type = "rate_limit_error"
        
    def to_dict(self) -> Dict[str, Any]:
        """Convert error to dictionary for API responses."""
        result = super().to_dict()
        if self.retry_after:
            result["retry_after"] = self.retry_after
        return result
