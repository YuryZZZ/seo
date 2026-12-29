"""Leonardo AI SDK Errors."""

class LeonardoError(Exception):
    """Base exception for Leonardo SDK."""
    pass

class APIError(LeonardoError):
    """API-related error."""
    pass

class AuthenticationError(LeonardoError):
    """Authentication failure."""
    pass

class RateLimitError(LeonardoError):
    """Rate limit exceeded."""
    def __init__(self, message: str, retry_after: int = 0):
        super().__init__(message)
        self.retry_after = retry_after

class ValidationError(LeonardoError):
    """Input validation failure."""
    pass
