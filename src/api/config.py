import os
from typing import List, Optional

DEFAULT_CORS_ORIGINS = (
    "http://localhost:8080,"
    "http://127.0.0.1:8080,"
    "http://localhost:8081,"
    "http://127.0.0.1:8081,"
    "http://localhost:8082,"
    "http://127.0.0.1:8082,"
    "http://localhost:8088,"
    "http://127.0.0.1:8088"
)


def parse_cors_origins(raw: Optional[str] = None) -> List[str]:
    source = DEFAULT_CORS_ORIGINS if raw is None else raw
    origins = [orig.strip() for orig in source.split(",") if orig.strip()]
    return origins or [orig.strip() for orig in DEFAULT_CORS_ORIGINS.split(",")]


def cors_allow_credentials(origins: List[str]) -> bool:
    """CORS specification forbids allow_credentials=True when wildcard '*' is present."""
    return "*" not in origins


class Settings:
    def __init__(self):
        self.log_level = os.getenv("SEO_LOG_LEVEL", "INFO")
        self.api_title = os.getenv("SEO_API_TITLE", "SEO/GEO Orchestrator API")
        self.api_version = os.getenv("SEO_API_VERSION", "1.0.0")
        self.api_description = os.getenv("SEO_API_DESCRIPTION", "API for SEO/GEO optimization")
        self.cors_origins: List[str] = parse_cors_origins(os.getenv("SEO_CORS_ORIGINS"))
        self.cors_allow_credentials: bool = cors_allow_credentials(self.cors_origins)


settings = Settings()
