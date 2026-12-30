import math
from fastapi import HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from typing import Optional, List, Dict, Any
from datetime import datetime, timezone


def _sanitize_json_value(value: Any) -> Any:
    """Recursively replace non-finite floats and raw bytes so JSONResponse never raises 500."""
    if isinstance(value, float):
        if math.isnan(value):
            return "NaN"
        if math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
        return value
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, dict):
        return {str(k): _sanitize_json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_json_value(item) for item in value]
    return value


class SEOAPIException(Exception):
    def __init__(self, status_code: int, detail: str, error_code: str = None):
        self.status_code = status_code
        self.detail = detail
        self.error_code = error_code or f"ERR_{status_code}"
        super().__init__(self.detail)

class ValidationError(SEOAPIException):
    def __init__(self, detail: str, error_code: str = "ERR_VALIDATION"):
        super().__init__(400, detail, error_code)

class AuthenticationError(SEOAPIException):
    def __init__(self, detail: str = "Authentication required", error_code: str = "ERR_AUTH"):
        super().__init__(401, detail, error_code)

class NotFoundError(SEOAPIException):
    def __init__(self, detail: str = "Resource not found", error_code: str = "ERR_NOT_FOUND"):
        super().__init__(404, detail, error_code)

class OrchestratorError(SEOAPIException):
    def __init__(self, detail: str, error_code: str = "ERR_ORCHESTRATOR"):
        super().__init__(500, detail, error_code)

def register_exception_handlers(app):
    @app.exception_handler(RequestValidationError)
    async def request_validation_exception_handler(request: Request, exc: RequestValidationError):
        encoded = jsonable_encoder(
            exc.errors(),
            custom_encoder={
                bytes: lambda raw: raw.decode("utf-8", errors="replace"),
                Exception: str,
            },
        )
        return JSONResponse(
            status_code=422,
            content={"detail": _sanitize_json_value(encoded)},
        )

    @app.exception_handler(SEOAPIException)
    async def seo_api_exception_handler(request: Request, exc: SEOAPIException):
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error_code": exc.error_code,
                "message": exc.detail,
                "timestamp": datetime.now(timezone.utc).isoformat()
            }
        )
