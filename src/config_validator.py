"""Validates environment variables for SEO/GEO Framework."""

import os
import re
import logging
from typing import Dict, List, Any
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class ConfigField:
    name: str
    required: bool = True
    env_var: str = None
    default: str = None
    pattern: str = None
    min_length: int = 0
    description: str = ""


REQUIRED_CONFIG = [
    ConfigField(
        "openai_api_key",
        env_var="OPENAI_API_KEY",
        min_length=20,
        pattern=r"^sk-",
        description="OpenAI API key",
    ),
    ConfigField(
        "anthropic_api_key",
        env_var="ANTHROPIC_API_KEY",
        min_length=20,
        description="Anthropic API key",
    ),
    ConfigField(
        "serper_api_key", env_var="SERPER_API_KEY", min_length=10, description="Serper.dev API key"
    ),
    ConfigField(
        "google_search_api_key",
        env_var="GOOGLE_SEARCH_API_KEY",
        required=False,
        description="Google Custom Search API key",
    ),
    ConfigField(
        "google_search_cx",
        env_var="GOOGLE_SEARCH_CX",
        required=False,
        description="Google Custom Search CX",
    ),
    ConfigField(
        "leonardo_api_key",
        env_var="LEONARDO_API_KEY",
        required=False,
        description="Leonardo AI API key",
    ),
    ConfigField(
        "tavily_api_key",
        env_var="TAVILY_API_KEY",
        required=False,
        description="Tavily search API key",
    ),
    ConfigField(
        "ahrefs_api_key", env_var="AHREFS_API_KEY", required=False, description="Ahrefs API key"
    ),
    ConfigField(
        "semrush_api_key", env_var="SEMRUSH_API_KEY", required=False, description="SEMrush API key"
    ),
    ConfigField(
        "app_env",
        env_var="APP_ENV",
        default="development",
        pattern=r"^(development|staging|production)$",
        description="Application environment",
    ),
    ConfigField(
        "log_level",
        env_var="LOG_LEVEL",
        default="INFO",
        pattern=r"^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$",
        description="Logging level",
    ),
]


class ConfigValidator:
    """Validates environment configuration for the SEO/GEO Framework."""

    def __init__(self, fields: List[ConfigField] = None):
        self.fields = fields or REQUIRED_CONFIG
        self._config: Dict[str, Any] = {}
        self._errors: List[str] = []
        self._warnings: List[str] = []

    def validate(self) -> Dict[str, Any]:
        self._errors = []
        self._warnings = []
        self._config = {}

        for f in self.fields:
            value = os.environ.get(f.env_var or f.name.upper(), f.default)

            if value is None:
                if f.required:
                    self._errors.append(
                        f"Missing required config: {f.name} ({f.env_var or f.name.upper()})"
                    )
                else:
                    self._warnings.append(f"Optional config not set: {f.name} ({f.env_var})")
                continue

            if f.min_length and len(value) < f.min_length:
                self._errors.append(
                    f"{f.name} too short (min {f.min_length} chars, got {len(value)})"
                )
                continue

            if f.pattern and not re.match(f.pattern, value):
                self._errors.append(f"{f.name} does not match pattern {f.pattern}")
                continue

            self._config[f.name] = value

        if self._errors:
            logger.error(f"Config validation failed: {len(self._errors)} errors")
            for err in self._errors:
                logger.error(f"  - {err}")

        for warn in self._warnings:
            logger.warning(f"  - {warn}")

        return self._config

    def get_missing(self) -> List[str]:
        missing = []
        for f in self.fields:
            if f.required and not os.environ.get(f.env_var or f.name.upper(), f.default):
                missing.append(f.name)
        return missing

    def is_production(self) -> bool:
        return self._config.get("app_env") == "production"

    @property
    def errors(self) -> List[str]:
        return self._errors

    @property
    def warnings(self) -> List[str]:
        return self._warnings


def validate_config() -> Dict[str, Any]:
    """Convenience function to validate configuration."""
    validator = ConfigValidator()
    return validator.validate()
