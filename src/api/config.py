import os
from typing import List

class Settings:
    def __init__(self):
        self.log_level = os.getenv("SEO_LOG_LEVEL", "INFO")
        self.api_title = os.getenv("SEO_API_TITLE", "SEO/GEO Orchestrator API")
        self.api_version = os.getenv("SEO_API_VERSION", "1.0.0")
        self.api_description = os.getenv("SEO_API_DESCRIPTION", "API for SEO/GEO optimization")
        self.cors_origins = [orig.strip() for orig in os.getenv("SEO_CORS_ORIGINS", "*").split(",") if orig.strip()]

settings = Settings()
