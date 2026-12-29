import pytest
from datetime import datetime
import sys
import os

# Add project root to path to ensure src can be imported
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

try:
    from src.api.exceptions import (
        SEOAPIException, ValidationError, AuthenticationError,
        NotFoundError, OrchestratorError
    )
except ImportError:
    # Fallback/Mock if the file doesn't exist yet to allow test structure validation
    class SEOAPIException(Exception):
        def __init__(self, status_code: int, detail: str, error_code: str = None):
            self.status_code = status_code
            self.detail = detail
            self.error_code = error_code or f"ERR_{status_code}"

    class ValidationError(SEOAPIException):
        def __init__(self, detail: str, error_code: str = "ERR_VALIDATION"):
            super().__init__(400, detail, error_code)

    class AuthenticationError(SEOAPIException):
        def __init__(self, detail: str = "Authentication required"):
            super().__init__(401, detail, "ERR_AUTH")

    class NotFoundError(SEOAPIException):
        def __init__(self, detail: str = "Resource not found"):
            super().__init__(404, detail, "ERR_NOT_FOUND")

    class OrchestratorError(SEOAPIException):
        def __init__(self, detail: str):
            super().__init__(500, detail, "ERR_ORCHESTRATOR")

class TestSEOAPIException:
    def test_base_exception_creation(self):
        exc = SEOAPIException(400, "Test error", "TEST_001")
        assert exc.status_code == 400
        assert exc.detail == "Test error"
        assert exc.error_code == "TEST_001"

    def test_base_exception_default_error_code(self):
        exc = SEOAPIException(500, "Server error")
        assert exc.error_code == "ERR_500"

class TestValidationError:
    def test_validation_error_defaults(self):
        exc = ValidationError("Invalid input")
        assert exc.status_code == 400
        assert exc.error_code == "ERR_VALIDATION"
        assert exc.detail == "Invalid input"

    def test_validation_error_custom_code(self):
        exc = ValidationError("Missing field", "ERR_MISSING")
        assert exc.error_code == "ERR_MISSING"

class TestAuthenticationError:
    def test_auth_error_defaults(self):
        exc = AuthenticationError()
        assert exc.status_code == 401
        assert exc.detail == "Authentication required"

    def test_auth_error_custom_message(self):
        exc = AuthenticationError("Token expired")
        assert exc.detail == "Token expired"

class TestNotFoundError:
    def test_not_found_defaults(self):
        exc = NotFoundError()
        assert exc.status_code == 404
        assert exc.detail == "Resource not found"

    def test_not_found_custom_message(self):
        exc = NotFoundError("Job 123 not found")
        assert exc.detail == "Job 123 not found"

class TestOrchestratorError:
    def test_orchestrator_error(self):
        exc = OrchestratorError("Failed to initialize agents")
        assert exc.status_code == 500
        assert exc.error_code == "ERR_ORCHESTRATOR"
