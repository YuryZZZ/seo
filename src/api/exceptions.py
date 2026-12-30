from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from typing import Optional, List, Dict, Any
from datetime import datetime, timezone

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
