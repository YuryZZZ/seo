"""Custom exceptions for Leonardo AI client."""


class LeonardoAPIError(Exception):
    """Base exception for Leonardo API errors."""
    def __init__(self, message: str, status_code: int | None = None):
        self.status_code = status_code
        super().__init__(message)

class LeonardoRateLimitError(LeonardoAPIError):
    """Rate limit exceeded (HTTP 429)."""
    pass

class LeonardoTimeoutError(LeonardoAPIError):
    """Generation timed out."""
    pass

class LeonardoGenerationError(LeonardoAPIError):
    """Generation failed on server side."""
    pass
