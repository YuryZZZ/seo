"""
Custom exceptions for Leonardo AI API client.
"""

from typing import Optional, Dict, Any


class LeonardoAPIError(Exception):
    """Base exception for Leonardo API errors."""
    
    def __init__(
        self,
        message: str,
        status_code: Optional[int] = None,
        response_data: Optional[Dict[str, Any]] = None
    ):
        self.message = message
        self.status_code = status_code
        self.response_data = response_data
        super().__init__(self._format_message())
    
    def _format_message(self) -> str:
        if self.status_code:
            return f"Leonardo API Error ({self.status_code}): {self.message}"
        return f"Leonardo API Error: {self.message}"
    
    def __str__(self) -> str:
        return self._format_message()


class LeonardoRateLimitError(LeonardoAPIError):
    """Exception raised when rate limit is exceeded."""
    
    def __init__(
        self,
        message: str = "Rate limit exceeded",
        retry_after: Optional[int] = None,
        response_data: Optional[Dict[str, Any]] = None
    ):
        self.retry_after = retry_after
        super().__init__(message, status_code=429, response_data=response_data)
    
    def _format_message(self) -> str:
        base_msg = super()._format_message()
        if self.retry_after:
            return f"{base_msg} - Retry after {self.retry_after} seconds"
        return base_msg


class LeonardoValidationError(LeonardoAPIError):
    """Exception raised for validation errors."""
    
    def __init__(
        self,
        message: str,
        validation_errors: Optional[Dict[str, Any]] = None,
        response_data: Optional[Dict[str, Any]] = None
    ):
        self.validation_errors = validation_errors or {}
        super().__init__(message, status_code=400, response_data=response_data)
    
    def _format_message(self) -> str:
        base_msg = super()._format_message()
        if self.validation_errors:
            errors_str = ", ".join([f"{k}: {v}" for k, v in self.validation_errors.items()])
            return f"{base_msg} - Validation errors: {errors_str}"
        return base_msg


class LeonardoAuthenticationError(LeonardoAPIError):
    """Exception raised for authentication errors."""
    
    def __init__(
        self,
        message: str = "Authentication failed",
        response_data: Optional[Dict[str, Any]] = None
    ):
        super().__init__(message, status_code=401, response_data=response_data)


class LeonardoNotFoundError(LeonardoAPIError):
    """Exception raised when resource is not found."""
    
    def __init__(
        self,
        message: str = "Resource not found",
        response_data: Optional[Dict[str, Any]] = None
    ):
        super().__init__(message, status_code=404, response_data=response_data)


class LeonardoServerError(LeonardoAPIError):
    """Exception raised for server errors (5xx)."""
    
    def __init__(
        self,
        message: str = "Internal server error",
        status_code: int = 500,
        response_data: Optional[Dict[str, Any]] = None
    ):
        super().__init__(message, status_code=status_code, response_data=response_data)
